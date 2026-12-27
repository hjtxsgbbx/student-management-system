"""Synthetic T32 records in pytest's temporary directory. No JVM, browser or database."""
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

import weekly_trial as trial


# Independent of the generator and solver. Include both directions and an unchanged week.
DRAFTS = {
    "X": "crs_01,2026-11-05,10:30,12:00,明德楼 302\n"
         "crs_01,2026-11-12,07:30,09:00,明德楼 302\n"
         "crs_01,2026-11-19,09:00,10:30,明德楼 302",
    "Y": "crs_01,2026-11-06,13:30,15:00,明德楼 302\n"
         "crs_01,2026-11-13,16:30,18:00,明德楼 302\n"
         "crs_01,2026-11-20,15:00,16:30,明德楼 302",
}
ROUNDS = (("P01-X", 22, 31), ("P01-Y", 12, 21), ("P02-X", 15, 19), ("P02-Y", 10, 15))


@pytest.fixture
def trial_files(tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "test_server", Mock(side_effect=AssertionError("offline only")))
    jar = tmp_path / "synthetic.jar"
    with ZipFile(jar, "x") as archive:
        archive.writestr("BOOT-INF/classes/static/weekly-planner.js", "// fixture")
    sample = tmp_path / "synthetic.sql"
    sample.write_bytes(b"-- fixture")
    monkeypatch.setattr(trial, "FIXTURE", sample)
    return tmp_path / "records", jar


def sessions(rows, prefix):
    return [dict(row, sessionId=f"{prefix}-{i}", kind="CLASS",
                 start=row["start"] + ":00", end=row["end"] + ":00") for i, row in enumerate(rows)]


def events(study, number, task, prep, total):
    sample = task[-1]
    method = trial.TASKS[task]
    _, blocks, answer = trial.scenario(sample)
    assert trial.parse_draft(DRAFTS[sample]) == answer
    before = sessions(blocks, "old")
    start = dict(event="start", study=study, number=number, task=task, method=method, before=before)
    after = dict(event="readback", after=sessions(blocks, "old") + sessions(answer, "new"))
    if study["mode"] == "drill":
        return [start, dict(event="simulated", proposed=answer), after]
    if "timingVersion" in study:
        after["totalNs"] = (total + number) * 10**9
        stop = dict(event="action", status="completed", actionNs=total * 10**9)
    else:
        stop = dict(event="stopped", status="completed", totalNs=total * 10**9)
    return [start,
            dict(event="prepared", prepNs=prep * 10**9, draft=DRAFTS[sample] if method == "manual" else None),
            stop, after,
            dict(event="observed", help="n", followed="y", preview=DRAFTS[sample] if method == "weekly" else "")]


def write_round(folder, rows):
    path = folder / f"{rows[0]['number']:03d}.jsonl"
    with path.open("x", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def full_round(study, number, *args):
    """Match ScheduleStore.Session, with separate snapshots as on disk."""
    rows = events(study, number, *args)
    initial = dict(version=1, rollTaken=False, pending=0, hasLeave=False, hasArchivedLeave=False)
    for row in rows[0]["before"] + rows[3]["after"]:
        row.update(initial, sessionId=sha256(f"{number}-{row['sessionId']}".encode()).hexdigest()[:32])
    exam = dict(initial, sessionId="exam_01", kind="EXAM", courseId="crs_01", roomId="rm_a",
                date="2027-01-08", start="09:00:00", end="11:00:00")
    rows[0]["before"].append(exam)
    rows[3]["after"].append(exam)
    return json.loads(json.dumps(rows))


def review_cli(folder):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", trial.__file__, "--review", "--out", str(folder)],
                          capture_output=True, encoding="utf-8", timeout=30)


@pytest.mark.parametrize("stage", ["preview", "reveal"])
def test_unchanged_schedule_checks_reject_type_substitutions_before_timing(trial_files, monkeypatch, stage):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    before = full_round(study, 1, *ROUNDS[0])[0]["before"]
    corrupt = [dict(before[0], rollTaken=0), *before[1:]]
    if stage == "preview":
        plan = dict(weeks=3, lastDate="2026-11-19", conflictWeeks=[1, 2], availableStarts=0,
                    sameRoom=False, roomTimeline=list(range(25)))
        call = Mock(side_effect=[{"sessions": before[-1:]}, {}, {"sessions": before}, plan,
                                 {"saved": False, "conflicts": []}, {"sessions": corrupt}])
        with pytest.raises(ValueError, match="课表"):
            trial.prepare(call, "X")
    else:
        monkeypatch.setattr(trial, "test_server", Mock(return_value=nullcontext("offline")))
        audit = Mock()
        audit.call.return_value = {"sessions": corrupt}
        monkeypatch.setattr(trial, "Audit", Mock(return_value=audit))
        monkeypatch.setattr(trial, "prepare", Mock(return_value=(before, {})))
        monkeypatch.setattr(trial, "ask", Mock(return_value="y"))
        monkeypatch.setattr(trial, "watch", Mock(side_effect=AssertionError("must not start")))
        with pytest.raises(ValueError, match="课表"):
            trial.run_attempt(jar, folder, study, 1, "P01-X")
    assert not list(folder.glob("*.jsonl"))


@pytest.mark.parametrize("index,key,value", [
    (2, "sessionId", None), (2, "sessionId", ""), (2, "sessionId", "   "),
    (0, "version", True), (0, "rollTaken", 0),
])
def test_corrupt_full_readback_stops_cli_without_a_comparison(trial_files, index, key, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    for number, args in enumerate(ROUNDS, 1):
        rows = full_round(study, number, *args)
        if number == 1:
            rows[3]["after"][index][key] = value
        write_round(folder, rows)
    original = {p: p.read_bytes() for p in folder.iterdir()}
    result = review_cli(folder)
    assert result.returncode != 0 and not result.stdout
    assert "课表" in result.stderr and "Traceback" not in result.stderr
    assert original == {p: p.read_bytes() for p in folder.iterdir()}


@pytest.mark.parametrize("value", ["?", "class_03", "a" * 31, "F" * 32, "g" * 32, "１" * 32])
def test_full_new_id_must_match_schedule_store_generator(trial_files, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    rows = full_round(study, 1, *ROUNDS[0])
    rows[3]["after"][2]["sessionId"] = value
    write_round(folder, rows)
    with pytest.raises(ValueError, match="课表新增课次编号格式错误"):
        trial.review(folder)


@pytest.mark.parametrize("number,index,key,value", [
    (1, 0, "task", []), (1, 1, "draft", 123), (2, 4, "preview", {"private": 123}),
])
def test_invalid_event_inputs_fail_cli_without_traceback(trial_files, number, index, key, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    for i, args in enumerate(ROUNDS, 1):
        rows = full_round(study, i, *args)
        if i == number:
            rows[index][key] = value
        write_round(folder, rows)
    result = review_cli(folder)
    assert result.returncode == 1 and not result.stdout
    assert result.stderr.startswith("T32 未完成") and "Traceback" not in result.stderr
    assert "private" not in result.stderr


@pytest.mark.parametrize("index,key,value", [
    (0, "task", {}), (0, "study", []), (0, "method", {}), (0, "before", []),
    (0, "draftFile", 123), (1, "draft", False), (4, "preview", []),
    (4, "help", {}), (4, "followed", 1),
])
def test_invalid_start_or_observation_types_are_rejected(trial_files, index, key, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    rows = full_round(study, 1, *ROUNDS[0])
    rows[index][key] = value
    write_round(folder, rows)
    with pytest.raises(ValueError):
        trial.review(folder)


@pytest.mark.parametrize("index,key,value", [
    (0, "sessionId", 1), (2, "sessionId", False), (2, "sessionId", []), (2, "sessionId", {}),
    (2, "sessionId", " x "), (2, "sessionId", "x" * 33), (2, "version", 1.0),
    (2, "pending", False), (2, "hasLeave", 0), (2, "hasArchivedLeave", None),
    (2, "rollTaken", 0.0), (2, "version", 0), (2, "pending", -1),
    (-1, "date", "2027-02-29"), (-1, "start", []), (-1, "end", "08:00:00"),
    (-1, "courseId", " "), (-1, "roomId", None), (-1, "kind", "OTHER"),
])
def test_session_shape_is_checked_even_when_both_snapshots_agree(trial_files, index, key, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    rows = full_round(study, 1, *ROUNDS[0])
    if index != 2:
        rows[0]["before"][index][key] = value
    rows[3]["after"][index][key] = value
    write_round(folder, rows)
    with pytest.raises(ValueError, match="课表"):
        trial.review(folder)


@pytest.mark.parametrize("problem", [
    "missing_state", "missing_id", "unknown", "downgrade", "no_list", "no_object",
    "reuse_old", "reuse_new", "duplicate_before", "incomplete_before",
])
def test_malformed_or_ambiguous_session_lists_are_rejected(trial_files, problem):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    rows = full_round(study, 1, *ROUNDS[0])
    before, after = rows[0]["before"], rows[3]["after"]
    if problem == "missing_state":
        del after[2]["pending"]
    elif problem == "missing_id":
        del after[2]["sessionId"]
    elif problem == "unknown":
        after[2]["private-name"] = "private-value"
    elif problem == "downgrade":
        after[2] = sessions(trial.scenario("X")[2], "new")[0]
    elif problem == "no_list":
        rows[3]["after"] = {}
    elif problem == "no_object":
        after[2] = None
    elif problem == "reuse_old":
        after[2]["sessionId"] = before[0]["sessionId"]
    elif problem == "reuse_new":
        after[2]["sessionId"] = after[3]["sessionId"]
    elif problem == "duplicate_before":
        before.append(before[-1])
    elif problem == "incomplete_before":
        del before[-1]["start"]
        rows = rows[:1]
    write_round(folder, rows)
    with pytest.raises(ValueError, match="课表") as error:
        trial.review(folder)
    assert "private" not in str(error.value)


@pytest.mark.parametrize("index,key,value", [
    (0, "version", 2), (-1, "rollTaken", True), (2, "version", 2), (2, "pending", 1),
    (2, "rollTaken", True), (2, "hasLeave", True), (2, "hasArchivedLeave", True),
])
def test_session_changes_exclude_first_pair_even_after_clean_retry(trial_files, index, key, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    for number, args in enumerate((*ROUNDS, ROUNDS[0]), 1):
        rows = full_round(study, number, *args)
        if number == 1:
            rows[3]["after"][index][key] = value
        write_round(folder, rows)
    result = trial.review(folder)
    assert not result["attempts"][0]["savedCorrect"] and not result["attempts"][0]["eligible"]
    assert result["attempts"][4]["savedCorrect"] and not result["attempts"][4]["eligible"]
    assert list(result["manualMinusWeeklySeconds"]) == ["Y"]


@pytest.mark.parametrize("legacy", [True, False])
def test_full_four_rounds_cli_supports_both_timing_formats(trial_files, legacy):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    if legacy:
        study.pop("timingVersion")
        (folder / "study.json").write_text(json.dumps(study), encoding="utf-8")
    for number, args in enumerate(ROUNDS, 1):
        rows = full_round(study, number, *args)
        rows[3]["after"].reverse()
        write_round(folder, rows)
    result = review_cli(folder)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    active, other = ("legacyManualMinusWeeklySeconds", "manualMinusWeeklySeconds")
    if not legacy:
        active, other = other, active
    assert set(report[active]) == {"X", "Y"} and not report[other]
    assert all(a["savedCorrect"] and a["eligible"] for a in report["attempts"])


@pytest.mark.parametrize("problem", ["duplicate_addition", "prior_old", "later_old", "mixed_shape"])
def test_review_checks_session_identity_across_full_snapshots(trial_files, problem):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    first = full_round(study, 1, *ROUNDS[0])
    third = full_round(study, 3, *ROUNDS[2])
    if problem == "duplicate_addition":
        third[3]["after"][2]["sessionId"] = first[3]["after"][2]["sessionId"]
    elif problem == "prior_old":
        third[3]["after"][2]["sessionId"] = first[0]["before"][0]["sessionId"]
    elif problem == "later_old":
        first[3]["after"][2]["sessionId"] = third[0]["before"][0]["sessionId"]
    elif problem == "mixed_shape":
        third = events(study, 3, *ROUNDS[2])
    for rows in (first, full_round(study, 2, *ROUNDS[1]), third, full_round(study, 4, *ROUNDS[3])):
        write_round(folder, rows)
    with pytest.raises(ValueError, match="课表"):
        trial.review(folder)


def test_recompute_two_pairs_only_after_all_first_attempts(trial_files, monkeypatch, capsys):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    for number, args in enumerate(ROUNDS, 1):
        assert trial.review(folder)["manualMinusWeeklySeconds"] == {}
        write_round(folder, events(study, number, *args))
    original = {path: path.read_bytes() for path in folder.iterdir()}
    monkeypatch.setattr(trial.sys, "argv", ["trial", "--review", "--out", str(folder)])
    trial.main()
    report = json.loads(capsys.readouterr().out)
    assert report["reviewToolSha256"] == sha256(Path(trial.__file__).read_bytes()).hexdigest()
    assert report["reviewToolMatchesOriginal"] is True
    assert "不同人员" in report["comparisonDesign"]
    assert report["timingVersion"] == study["timingVersion"] == 2
    assert report["manualMinusWeeklySeconds"] == {
        "X": {"prep": 7, "execution": 5, "firstSave": 12, "readback": -2, "total": 10},
        "Y": {"prep": -2, "execution": -4, "firstSave": -6, "readback": 2, "total": -4},
    }
    assert all(a["first"] and a["eligible"] for a in report["attempts"])
    assert original == {path: path.read_bytes() for path in folder.iterdir()}


def test_review_discloses_different_reviewer_without_changing_original(trial_files, monkeypatch):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    write_round(folder, events(study, 1, *ROUNDS[0]))
    reviewer = folder.parent / "different.py"
    reviewer.write_bytes(b"# synthetic reviewer")
    monkeypatch.setattr(trial, "__file__", str(reviewer))
    report = trial.review(folder)
    assert report["study"] == study
    assert report["reviewToolSha256"] == sha256(reviewer.read_bytes()).hexdigest()
    assert report["reviewToolMatchesOriginal"] is False


@pytest.mark.parametrize("failure", [
    "failed", "interrupted", "help", "off_path", "bad_draft", "bad_preview", "changed_original",
    "missing_week", "extra_class", "seconds", "wrong_kind", "no_readback",
])
def test_failed_first_is_preserved_and_never_replaced_by_retry(trial_files, failure):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    affected = 3 if failure == "bad_preview" else 1
    for number, args in enumerate(ROUNDS, 1):
        rows = events(study, number, *args)
        if number == affected:
            start, prep, stop, after, observed = rows
            if failure == "failed":
                stop["status"] = "failed"
            elif failure == "interrupted":
                rows = [start, prep, dict(event="interrupted")]
            elif failure == "help":
                observed["help"] = "y"
            elif failure == "off_path":
                observed["followed"] = "u"
            elif failure == "bad_draft":
                prep["draft"] = DRAFTS["X"].replace("10:30", "10:15")
            elif failure == "bad_preview":
                observed["preview"] = DRAFTS["X"].replace("302", "301")
            elif failure == "changed_original":
                after["after"][0] = dict(after["after"][0], roomId="rm_b")
            elif failure == "missing_week":
                after["after"].pop()
            elif failure == "extra_class":
                after["after"].append(dict(after["after"][-1], sessionId="extra"))
            elif failure == "seconds":
                after["after"][-1]["end"] = "10:30:01"
            elif failure == "wrong_kind":
                after["after"][-1]["kind"] = "EXAM"
            elif failure == "no_readback":
                rows = [start, prep, stop]
        write_round(folder, rows)
    write_round(folder, events(study, 5, ROUNDS[affected - 1][0], 1, 2))
    report = trial.review(folder)
    first, retry = report["attempts"][affected - 1], report["attempts"][4]
    assert first["first"] and not first["eligible"]
    if failure in ("failed", "interrupted"):
        assert first["status"] == failure and first["prepNs"] == 22 * 10**9
    assert not retry["first"] and not retry["eligible"] and retry["savedCorrect"]
    assert list(report["manualMinusWeeklySeconds"]) == ["Y"]


def test_drill_cannot_count_or_be_resumed_as_field(trial_files):
    folder, jar = trial_files
    study = trial.register(folder, "drill", jar)
    for number, args in enumerate(ROUNDS, 1):
        write_round(folder, events(study, number, *args))
    report = trial.review(folder)
    assert report["manualMinusWeeklySeconds"] == {}
    for attempt in report["attempts"]:
        assert attempt["status"] == "drill" and attempt["savedCorrect"]
        assert not attempt["first"] and not attempt["eligible"] and "totalNs" not in attempt
    for mode in ("field", "drill"):
        with pytest.raises(ValueError, match="演练请选择新目录"):
            trial.register(folder, mode, jar)


@pytest.mark.parametrize("problem", ["mixed", "swapped", "duplicate", "missing_file", "time", "identity", "task"])
def test_corrupt_or_inconsistent_records_are_read_only(trial_files, problem):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    if problem == "missing_file":
        rows = events(study, 2, *ROUNDS[1])
    elif problem == "task":
        rows = events(study, 1, *ROUNDS[1])
    else:
        rows = events(study, 1, *ROUNDS[0])
        if problem == "mixed":
            rows.insert(1, dict(event="simulated"))
        elif problem == "swapped":
            rows[1], rows[2] = rows[2], rows[1]
        elif problem == "duplicate":
            rows.append(rows[-1])
        elif problem == "time":
            rows[2]["actionNs"] = 1
        elif problem == "identity":
            rows[0]["study"] = dict(study, id="another")
    path = write_round(folder, rows)
    original = path.read_bytes()
    with pytest.raises(ValueError):
        trial.review(folder)
    assert path.read_bytes() == original


def test_field_cli_advances_then_requires_explicit_retry(trial_files, monkeypatch):
    folder, jar = trial_files
    command = ["trial", "--field", "--jar", str(jar), "--out", str(folder)]
    monkeypatch.setattr(trial.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    run = Mock()
    monkeypatch.setattr(trial, "run_attempt", run)
    monkeypatch.setattr(trial.sys, "argv", command + ["--retry", "P01-X"])
    with pytest.raises(ValueError, match="首试"):
        trial.main()
    run.assert_not_called()
    monkeypatch.setattr(trial.sys, "argv", command)
    for number, args in enumerate(ROUNDS, 1):
        trial.main()
        assert run.call_args.args[-2:] == (number, args[0])
        write_round(folder, events(run.call_args.args[2], number, *args))
    with pytest.raises(ValueError, match="首试"):
        trial.main()
    monkeypatch.setattr(trial.sys, "argv", command + ["--retry", "P01-X"])
    trial.main()
    assert run.call_args.args[-2:] == (5, "P01-X")


def test_run_attempt_failure_and_collision_leave_original_in_place(trial_files, monkeypatch):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    before = events(study, 1, *ROUNDS[0])[0]["before"]
    monkeypatch.setattr(trial, "test_server", Mock(return_value=nullcontext("offline")))
    audit = Mock()
    audit.call.return_value = {"sessions": before}
    monkeypatch.setattr(trial, "Audit", Mock(return_value=audit))
    monkeypatch.setattr(trial, "prepare", Mock(return_value=(before, {})))
    monkeypatch.setattr(trial, "ask", Mock(side_effect=["y", "f", "n", "y", "y"]))
    monkeypatch.setattr(trial, "time", SimpleNamespace(monotonic_ns=Mock(side_effect=[10, 20, 30])))
    trial.run_attempt(jar, folder, study, 1, "P01-X")
    attempt, = trial.review(folder)["attempts"]
    assert attempt["status"] == "failed" and attempt["totalNs"] == 20
    assert attempt["actionNs"] == attempt["readbackNs"] == 10
    assert "firstSaveNs" not in attempt
    assert not attempt["eligible"] and attempt["executionNs"] is None
    path = folder / "001.jsonl"
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        trial.run_attempt(jar, folder, study, 1, "P01-X")
    assert path.read_bytes() == original
    with ZipFile(jar, "a") as archive:
        archive.writestr("changed.txt", "different package")
    with pytest.raises(ValueError, match="相同构建"):
        trial.register(folder, "field", jar)


@pytest.mark.parametrize("task", ["P01-X", "P01-Y"])
def test_task_reveal_to_readback_includes_save_but_excludes_digest_and_interview(
        trial_files, monkeypatch, capsys, task):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    number = list(trial.TASKS).index(task) + 1
    for i in range(1, number):
        write_round(folder, events(study, i, *ROUNDS[i - 1]))
    sample = task[-1]
    rows, blocks, answer = trial.scenario(sample)
    initial = sessions(blocks, "old")
    submitted = initial + sessions(answer, "new")
    monkeypatch.setattr(trial, "test_server", Mock(return_value=nullcontext("offline")))
    monkeypatch.setattr(trial, "prepare", Mock(return_value=(initial, {})))
    audit = Mock()
    monkeypatch.setattr(trial, "Audit", Mock(return_value=audit))
    phase = []

    def schedule(method, path, *_):
        assert (method, path) == ("GET", "/schedule")
        if not phase:
            return {"sessions": initial}
        assert phase[-1] == 130
        phase.append("GET")
        return {"sessions": submitted}

    audit.call.side_effect = schedule
    ticks = iter([100, 110, 130, 170])

    def now():
        tick = next(ticks)
        if tick == 100:
            text = capsys.readouterr().out
            for hidden in ("crs_01", trial.ROOM, rows[0]["date"], rows[0]["start"], "已占用"):
                assert hidden not in text
        if tick == 170:
            assert phase[-1] == "GET"
        phase.append(tick)
        return tick

    monkeypatch.setattr(trial, "time", SimpleNamespace(monotonic_ns=now))
    original = trial.package_digest

    def digest(path):
        assert 170 in phase
        phase.append("digest")
        return original(path)

    monkeypatch.setattr(trial, "package_digest", digest)
    replies = iter(["y", "", "", "n", "y"])

    def ask(*_):
        if phase == [100]:
            text = capsys.readouterr().out
            assert rows[0]["date"] in text and rows[0]["start"] in text and "已占用" in text
            if trial.TASKS[task] == "manual":
                next(folder.glob("first-*.txt")).write_text(DRAFTS[sample], encoding="utf-8")
        if 130 in phase:
            assert "digest" in phase
        return next(replies)

    monkeypatch.setattr(trial, "ask", ask)
    monkeypatch.setattr("builtins.input", Mock(side_effect=DRAFTS[sample].splitlines()))
    trial.run_attempt(jar, folder, study, number, task)
    assert phase[:5] == [100, 110, 130, "GET", 170]
    attempt = trial.review(folder)["attempts"][-1]
    assert attempt["eligible"] and attempt["savedCorrect"]
    assert [attempt[k] for k in ("prepNs", "executionNs", "firstSaveNs", "readbackNs", "totalNs")] == [
        10, 20, 30, 40, 70]


def test_previous_timing_is_read_only_and_separate(trial_files):
    folder, jar = trial_files
    old = trial.register(folder, "field", jar)
    old.pop("timingVersion")
    (folder / "study.json").write_text(json.dumps(old), encoding="utf-8")
    for number, args in enumerate(ROUNDS, 1):
        write_round(folder, events(old, number, *args))
    before = {p: p.read_bytes() for p in folder.iterdir()}
    result = trial.review(folder)
    assert result["timingVersion"] == 1 and result["manualMinusWeeklySeconds"] == {}
    assert result["legacyManualMinusWeeklySeconds"]["X"] == {"prep": 7, "execution": 5, "total": 12}
    assert all("readbackNs" not in a for a in result["attempts"])
    with pytest.raises(ValueError):
        trial.register(folder, "field", jar)
    assert before == {p: p.read_bytes() for p in folder.iterdir()}


@pytest.mark.parametrize("idx,key,invalid", [
    (1, "prepNs", True), (1, "prepNs", 0), (2, "actionNs", 22 * 10**9),
    (2, "actionNs", 31e9), (3, "totalNs", 31 * 10**9), (3, "totalNs", 31e9),
    (3, "totalNs", None), (0, "number", True), (2, "event", "stopped"),
])
def test_invalid_timing_or_version_is_rejected(trial_files, idx, key, invalid):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    rows = events(study, 1, *ROUNDS[0])
    rows[idx][key] = invalid
    write_round(folder, rows)
    with pytest.raises(ValueError):
        trial.review(folder)


def test_declining_consent_does_not_load_or_show_a_task(trial_files, monkeypatch, capsys):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    monkeypatch.setattr(trial, "test_server", Mock(return_value=nullcontext("offline")))
    monkeypatch.setattr(trial, "Audit", Mock())
    monkeypatch.setattr(trial, "ask", Mock(return_value="n"))
    monkeypatch.setattr(trial, "prepare", Mock(side_effect=AssertionError("too early")))
    trial.run_attempt(jar, folder, study, 1, "P01-X")
    assert "已占用" not in capsys.readouterr().out
    assert not list(folder.glob("*.jsonl"))


def test_failed_readback_cannot_count_a_save_or_reuse_the_first_attempt(trial_files, monkeypatch):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    initial = events(study, 1, *ROUNDS[0])[0]["before"]
    monkeypatch.setattr(trial, "test_server", Mock(return_value=nullcontext("offline")))
    audit = Mock()
    audit.call.side_effect = [{"sessions": initial}, RuntimeError("GET failed")]
    monkeypatch.setattr(trial, "Audit", Mock(return_value=audit))
    monkeypatch.setattr(trial, "prepare", Mock(return_value=(initial, {})))
    monkeypatch.setattr(trial, "ask", Mock(side_effect=["y", "", ""]))
    monkeypatch.setattr(trial, "time", SimpleNamespace(monotonic_ns=Mock(side_effect=[10, 20, 30])))
    with pytest.raises(RuntimeError, match="GET failed"):
        trial.run_attempt(jar, folder, study, 1, "P01-X")
    attempt, = trial.review(folder)["attempts"]
    assert attempt["first"] and attempt["firstSaveNs"] == 20 and not attempt["eligible"]
    assert not attempt["readbackRecorded"] and attempt["savedCorrect"] is None
    assert "totalNs" not in attempt and "readbackNs" not in attempt


@pytest.mark.parametrize("value", [True, 2.0, 3])
def test_unrecognized_timing_version_cannot_produce_a_comparison(trial_files, value):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    study["timingVersion"] = value
    (folder / "study.json").write_text(json.dumps(study), encoding="utf-8")
    with pytest.raises(ValueError, match="计时版本"):
        trial.review(folder)


def test_interruption_after_save_preserves_checkpoint_but_excludes_comparison(trial_files):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    rows = events(study, 1, *ROUNDS[0])
    rows.insert(3, dict(event="interrupted"))
    write_round(folder, rows)
    attempt, = trial.review(folder)["attempts"]
    assert attempt["status"] == "completed" and attempt["firstSaveNs"] == 31 * 10**9
    assert attempt["savedCorrect"] and attempt["interrupted"] and not attempt["eligible"]


@pytest.mark.parametrize("key", ["jarSha256", "fixtureSha256", "toolSha256", "id"])
@pytest.mark.parametrize("invalid", [None, 1, "", "g" * 64, "a" * 63, "a" * 65])
def test_invalid_study_identity_even_if_repeated_in_all_events(trial_files, key, invalid):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    if invalid is None:
        del study[key]
    else:
        study[key] = invalid
    (folder / "study.json").write_text(json.dumps(study), encoding="utf-8")
    for number, args in enumerate(ROUNDS, 1):
        write_round(folder, events(study, number, *args))
    with pytest.raises(ValueError, match=key):
        trial.review(folder)


@pytest.mark.parametrize("target", ["help", "mode", "nested"])
def test_duplicate_json_key_never_replaces_an_observation(trial_files, target):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    for number, args in enumerate(ROUNDS, 1):
        rows = events(study, number, *args)
        if number == 1:
            rows[-1]["help"] = "y"
        write_round(folder, rows)
    assert list(trial.review(folder)["manualMinusWeeklySeconds"]) == ["Y"]
    path = folder / ("study.json" if target == "mode" else "001.jsonl")
    raw = path.read_text(encoding="utf-8")
    if target == "help":
        raw = raw.replace('"help": "y"', '"help": "y", "help": "n"')
    else:
        raw = raw.replace('"mode": "field"', '"mode": "drill", "mode": "field"')
    path.write_text(raw, encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="重复字段"):
        trial.review(folder)
    if target == "mode":
        with pytest.raises(ValueError, match="重复字段"):
            trial.register(folder, "field", jar)
    assert path.read_bytes() == before


@pytest.mark.parametrize("raw", ["Infinity", "NaN", "-Infinity", "1e999"])
def test_nonfinite_number_invalidates_record(trial_files, raw):
    folder, jar = trial_files
    study = trial.register(folder, "field", jar)
    path = write_round(folder, events(study, 1, *ROUNDS[0]))
    text = path.read_text(encoding="utf-8").replace('"event": "observed"', '"data": ' + raw + ', "event": "observed"')
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="非有限"):
        trial.review(folder)
