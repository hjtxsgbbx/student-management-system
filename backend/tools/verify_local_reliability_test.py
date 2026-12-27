"""Offline checks for the Windows enrollment probe. No JAR or MySQL service is used."""
from contextlib import nullcontext
from hashlib import sha256
import json
from math import ceil
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

import verify_local_reliability as probe


def result(text):
    return SimpleNamespace(stdout=text)


@pytest.mark.parametrize("base", ["http://localhost:1234", "http://127.0.0.1:1234/path",
                                  "https://127.0.0.1:1234", "http://example.com:1234"])
def test_only_disposable_loopback_origin(base):
    with pytest.raises(RuntimeError):
        probe.loopback_port(base)


def test_server_must_match_temporary_directory_and_be_empty(tmp_path):
    db = Mock(port=1234, datadir=tmp_path)

    def identity(path):
        return result(f"8.4.11\tWin64\t1234\t{str(path).encode().hex()}\t151\n")

    db.sql.side_effect = [identity(tmp_path / "other")]
    with pytest.raises(RuntimeError):
        probe.check_server(db)
    db.sql.side_effect = [identity(tmp_path), result("course")]
    with pytest.raises(RuntimeError):
        probe.check_server(db)
    db.sql.side_effect = [identity(tmp_path), result("")]
    assert probe.check_server(db) == ("8.4.11 Win64", 151)


def test_production_must_have_only_sql_migrations_and_empty_accounts(monkeypatch):
    monkeypatch.setattr(probe, "check_schema", Mock())
    db = Mock()
    history = "\n".join(f"{i}\tSQL\t1" for i in range(1, 16))
    db.sql.side_effect = [result(history.replace("1\tSQL", "1\tBASELINE", 1))]
    with pytest.raises(RuntimeError):
        probe.verify_empty(db)
    db.sql.side_effect = [result(history.rsplit("\n", 1)[0])]
    with pytest.raises(RuntimeError, match="Invalid migration history"):
        probe.verify_empty(db)
    db.sql.side_effect = [result(history.replace("15\tSQL\t1", "15\tSQL\t0"))]
    with pytest.raises(RuntimeError, match="Invalid migration history"):
        probe.verify_empty(db)
    db.sql.side_effect = [result(history), result("1")]
    with pytest.raises(RuntimeError):
        probe.verify_empty(db)
    db.sql.side_effect = [result(history)] + [result("0")] * 5
    probe.verify_empty(db)


def test_error_attempts_keep_their_denominator_and_latency(monkeypatch):
    send = Mock(side_effect=[(200, {"status": "WAITING"}, "a" * 32),
                            (409, {}, "b" * 32), TimeoutError(), (200, {}, None),
                            (200, {"status": "ENROLLED"}, None)])
    monkeypatch.setattr(probe, "send", send)
    answers = [probe.enroll(1234, "/api/", "token") for _ in range(5)]
    assert [a.status for a in answers] == ["WAITING", "ERROR", "ERROR", "ERROR", "ERROR"]
    assert all(a.ms >= 0 for a in answers)
    assert send.call_count == 5
    assert probe.p95(list(range(120, 0, -1))) == 114


def test_direct_connection_preserves_id_and_does_not_follow_redirects(monkeypatch):
    client = MagicMock()
    factory = Mock(return_value=client)
    monkeypatch.setattr(probe, "HTTPConnection", factory)
    response = client.getresponse.return_value.__enter__.return_value
    response.status, response.read.return_value = 302, b"{}"
    response.getheader.return_value = "f" * 32
    assert probe.send(5555, "POST", "/api/", "test", {}) == (302, {}, "f" * 32)
    factory.assert_called_once_with("127.0.0.1", 5555, timeout=15)
    client.request.assert_called_once()
    response.getheader.assert_called_once_with("X-Request-ID")
    client.close.assert_called_once()


def test_status_sampling_keeps_only_completed_snapshots(monkeypatch):
    db, stop = Mock(), Mock()
    stop.is_set.side_effect = [False, False, False, True]
    db.sql.return_value = result("Threads_connected\t11\nThreads_running\t8\n")
    assert probe.sample_status(db, stop) == [(8, 11)]


@pytest.mark.parametrize("fault", ["none", "overbooked", "fifo", "request", "actor", "withdrawal"])
def test_compare_seats_tickets_and_request_ids(monkeypatch, fault):
    db = Mock()
    students = [f"bench{i}" for i in range(probe.SIZE)]
    members, queue = set(students[:probe.SEATS]), students[probe.SEATS:]
    leaver = min(members)
    answers = {s: probe.Answer("ENROLLED" if s in members else "WAITING", f"{i:032x}", 10)
               for i, s in enumerate(students)}
    before = members | {queue[0]} if fault == "overbooked" else members
    after = (members - {leaver}) | {queue[int(fault == "fifo")]}
    monkeypatch.setattr(probe, "roster", Mock(side_effect=[(before, queue), (after, queue[1:])]))
    monkeypatch.setattr(probe, "send", Mock(side_effect=[
        (200, {"courses": [{"courseId": "bench", "rosterVersion": "1"}]}, None),
        (200, {"status": "WITHDRAWN"}, "e" * 32)]))
    events = [(s, "JOINED" if s in members else "QUEUED", answers[s].request_id, "STUDENT", s)
              for s in students]
    if fault == "actor":
        events[0] = (*events[0][:4], "another")
    if fault == "request":
        events[0] = (*events[0][:2], "d" * 32, *events[0][3:])
    removal = "f" * 32 if fault == "withdrawal" else "e" * 32
    events += [(leaver, "LEFT", removal, "STUDENT", leaver),
               (queue[0], "PROMOTED", removal, "STUDENT", leaver)]
    db.sql.side_effect = [result("\n".join("\t".join(row) for row in events)),
                          result("\n".join(f"{row[0]}\t{row[2]}" for row in events))]
    with nullcontext() if fault == "none" else pytest.raises(RuntimeError):
        probe.verify_roster(db, 1234, "bench", dict.fromkeys(students, "token"), answers)


def test_failure_does_not_print_sql_or_leave_a_passing_report(tmp_path, monkeypatch, capsys):
    output = tmp_path / "run.md"
    monkeypatch.setattr(probe, "run", Mock(side_effect=RuntimeError("SELECT secret")))
    assert probe.main(["--mysql-bin", ".", "--jar", "unused.jar", "--output", str(output)]) == 1
    captured = capsys.readouterr()
    report = output.read_text(encoding="utf-8")
    assert "失败" in report and "PASS" not in report
    assert "secret" not in captured.err + captured.out + report


@pytest.mark.parametrize("with_samples", [False, True])
@pytest.mark.parametrize("fault", ["none", "timeout", "jar_changed", "missing_samples", "monitor", "roster"])
def test_full_driver_repeats_and_rejects_partial_evidence(tmp_path, monkeypatch, fault, with_samples):
    jar, report = tmp_path / "fake.jar", tmp_path / "report.md"
    jar.write_bytes(b"fixture")
    instances = [Mock(), Mock()]
    for db in instances:
        db.open.return_value = nullcontext(db)
    monkeypatch.setattr(probe, "WindowsRecovery", Mock(side_effect=instances))
    monkeypatch.setattr(probe, "test_server", Mock(side_effect=lambda *a, **k: nullcontext("http://127.0.0.1:1234")))
    monkeypatch.setattr(probe, "check_jar", Mock())
    monkeypatch.setattr(probe, "check_server", Mock(return_value=("8.4.11 Win64", 151)))
    monkeypatch.setattr(probe, "seed", Mock())
    monkeypatch.setattr(probe, "verify_empty", Mock())
    monkeypatch.setattr(probe, "verify_roster", Mock())
    snapshots = [] if fault == "missing_samples" else [(1, 9), (8, 11)]
    monkeypatch.setattr(probe, "sample_status", Mock(return_value=snapshots))
    if fault == "monitor":
        probe.sample_status.side_effect = RuntimeError("secret database response")
    if fault == "roster":
        probe.verify_roster.side_effect = RuntimeError("secret roster")

    def send(port, method, path, token=None, body=None):
        if path == "/api/auth/login":
            i = int(body["loginName"][-4:])
            return 200, {"user": {"userId": f"bench{i}"}, "token": f"secret{i}"}, None
        if fault == "timeout" and token == "secret3":
            raise TimeoutError()
        if fault == "jar_changed" and token == "secret0":
            jar.write_bytes(b"updated")
        i = int(token.removeprefix("secret"))
        return 200, {"status": "ENROLLED" if i < probe.SEATS else "WAITING"}, f"{i:032x}"

    monkeypatch.setattr(probe, "send", send)
    args = ["--mysql-bin", ".", "--jar", str(jar), "--output", str(report)]
    path = tmp_path / "samples.json"
    if with_samples:
        args.extend(["--samples", str(path)])
    exit_code = probe.main(args if fault == "none" else args + ["--repeats", "1"])
    probe.verify_empty.assert_called_once_with(instances[0])
    probe.seed.assert_called_once_with(instances[1], probe.DB)
    text = report.read_text(encoding="utf-8")
    assert "secret" not in text
    assert path.exists() is with_samples
    if with_samples:
        raw = path.read_text(encoding="utf-8")
        assert not any(term in raw for term in ["secret", "bench", "209901", "requestId", "token", "0" * 32])
        data = json.loads(raw)
        assert data["jarSha256"] == sha256(b"fixture").hexdigest()
        assert data["passed"] is (fault == "none")
        assert data["plannedAttempts"] == (1080 if fault == "none" else 360)
        expected_batches = 9 if fault == "none" else 3 if fault in ("timeout", "jar_changed") else 1
        assert len(data["batches"]) == expected_batches
        assert data["attempts"] == 120 * expected_batches
        assert data["errors"] == (3 if fault == "timeout" else 0)
        for i, batch in enumerate(data["batches"]):
            assert (batch["round"], batch["workers"]) == (1 + i // 3, (1, 8, 24)[i % 3])
            rows = batch["samples"]
            assert len(rows) == batch["attempts"] == 120
            assert all(set(row) == {"status", "latencyMs"} for row in rows)
            assert batch["errors"] == sum(row["status"] == "ERROR" for row in rows) == int(fault == "timeout")
            assert batch["rosterVerified"] is (fault in ("none", "jar_changed"))
            assert batch["databaseSamples"] == (0 if fault in ("monitor", "missing_samples") else 2)
            assert batch["databaseThreads"] == ([list(x) for x in snapshots] if batch["databaseSamples"] else [])
            assert batch["requestsPerSecond"] == pytest.approx(len(rows) / batch["elapsedSeconds"])
            values = [row["latencyMs"] for row in rows]
            assert values == sorted(values)
            prefix = f"| {batch['round']} | {batch['workers']} | 120 |"
            report_row, = [line for line in text.splitlines() if line.startswith(prefix)]
            cells = [cell.strip() for cell in report_row.strip("|").split("|")]
            for p in (50, 95, 99, 100):
                key = f"p{p}Ms" if p < 100 else "maxMs"
                assert batch[key] == values[ceil(p * len(rows) / 100) - 1]
            assert cells[8:12] == [f"{batch[key]:.1f}" for key in ("p50Ms", "p95Ms", "p99Ms", "maxMs")]
    if fault == "none":
        assert exit_code == 0 and "PASS" in text and "0/1080" in text
        assert text.count("| 2 | 8 | 11 | 通过 |") == 9
        assert len({call.args[2] for call in probe.verify_roster.call_args_list}) == 9
    else:
        assert exit_code == 1 and "PASS" not in text
        if fault == "timeout":
            assert "3/360" in text
            probe.verify_roster.assert_not_called()


def test_slow_errors_are_in_the_latency_tail():
    answers = [probe.Answer("WAITING", "ignored", i) for i in range(1, 111)]
    answers.extend(probe.Answer("ERROR", None, i) for i in range(111, 121))
    batch = probe.batch_stats(1, 8, list(reversed(answers)), 1.25)
    assert [batch[k] for k in ("p50Ms", "p95Ms", "p99Ms", "maxMs")] == [60, 114, 119, 120]
    assert batch["errors"] == 10 and batch["attempts"] == 120
    assert batch["requestsPerSecond"] == 96


@pytest.mark.parametrize("existing", ["run.md", "samples.json", "bad.txt"])
def test_cli_refuses_overwrites_or_wrong_sample_format_before_running(tmp_path, monkeypatch, existing):
    mock = Mock()
    monkeypatch.setattr(probe, "run", mock)
    if existing != "bad.txt":
        (tmp_path / existing).write_text("preserve", encoding="utf-8")
    sample_path = tmp_path / ("bad.txt" if existing == "bad.txt" else "samples.json")
    with pytest.raises(SystemExit) as err:
        probe.main(["--mysql-bin", ".", "--jar", "unused.jar", "--output", str(tmp_path / "run.md"),
                    "--samples", str(sample_path)])
    assert err.value.code == 2
    mock.assert_not_called()
    expected = {} if existing == "bad.txt" else {existing: "preserve"}
    assert {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()} == expected
