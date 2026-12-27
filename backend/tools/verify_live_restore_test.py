"""A replay requires a consistent, populated snapshot and a complete local log sequence."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from verify_live_restore import WindowsRecovery, definition_digest, lesson_counts, log_range, snapshot, snapshot_position


def test_snapshot_position_is_taken_from_the_consistent_dump_only():
    statement = "-- CHANGE REPLICATION SOURCE TO SOURCE_LOG_FILE='binlog.000008', SOURCE_LOG_POS=1245;"
    assert snapshot_position(statement) == ("binlog.000008", 1245)
    for value in ("", statement + "\n" + statement, statement.replace("binlog.", "../binlog."),
                  statement.replace("1245", "0"), statement.replace("-- ", "")):
        with pytest.raises(RuntimeError):
            snapshot_position(value)


def test_replay_preserves_rotation_order_and_stops_at_the_selected_event():
    sizes = {"binlog.000008": 3200, "binlog.000009": 278, "binlog.000010": 421,
             "binlog.000011": 129}
    start = "binlog.000008", 1245
    end = "binlog.000010", 392
    assert log_range(start, end, sizes) == ["binlog.000008", "binlog.000009", "binlog.000010"]
    assert log_range(start, ("binlog.000008", 2000), sizes) == ["binlog.000008"]
    for missing in ("binlog.000008", "binlog.000009", "binlog.000010"):
        with pytest.raises(RuntimeError):
            log_range(start, end, {k: v for k, v in sizes.items() if k != missing})
    for bad in (("binlog.000010", 422), ("binlog.000008", 1200), ("binlog.000007", 9),
                ("binlog.000010", 2), ("../binlog.000010", 12)):
        with pytest.raises(RuntimeError):
            log_range(start, bad, sizes)
    with pytest.raises(RuntimeError):
        log_range(("binlog.000008", 3500), end, sizes)


def test_lesson_snapshot_needs_data_in_each_v10_and_v11_table():
    tables = ("lesson_page", "lesson_study", "lesson_work", "lesson_followup",
              "lesson_reflection", "learning_signal")
    inserts = [f"INSERT INTO `{name}` VALUES (1);" for name in tables]
    assert lesson_counts("\n".join(inserts)) == dict.fromkeys(tables, 1)
    for i, name in enumerate(tables):
        partial = inserts[:i] + [f"CREATE TABLE `{name}` (id int);"] + inserts[i+1:]
        with pytest.raises(RuntimeError, match=name):
            lesson_counts("\n".join(partial))


@pytest.mark.parametrize("position", [False, True])
def test_linux_container_and_windows_use_identical_dump_flags(tmp_path, position):
    result = SimpleNamespace(stdout="dump")
    linux = SimpleNamespace(call=Mock(return_value=result), cid="new", docker_env={})
    windows = WindowsRecovery(tmp_path, source=True)
    windows.client = Mock(return_value=result)
    database = "sms_verify_restore"
    for db in (linux, windows):
        assert snapshot(db, database, with_position=position) == "dump"
    flags = ["--single-transaction", "--skip-comments", "--no-tablespaces", "--hex-blob",
             "--set-gtid-purged=OFF", "--order-by-primary", "--skip-extended-insert"]
    if position:
        flags.append("--source-data=2")
    linux.call.assert_called_once_with(["docker", "exec", "-e", "MYSQL_PWD", "new", "mysqldump", "-uroot",
                                        *flags, database], env={})
    windows.client.assert_called_once_with("mysqldump", *flags, database)


@pytest.mark.parametrize("finished", [False, True])
def test_restore_checks_actual_boolean_fold_state(monkeypatch, finished):
    import verify_live_restore as restore

    answer = {"first": "A", "folded": not finished}
    track = {"challenge": {"prompt": "主键能否为空？"}, "first": "B",
             "last": "A" if finished else "B", "tries": 2 if finished else 1}
    if finished:
        track.update(solvedAt="2026-12-23T09:00:00", smoothedAt="2026-12-23T09:01:00")
    page = {"material": {"goal": "识别主键"}, "work": [{"text": "学生表的学号"}],
            "answers": [answer], "reflections": [track]}
    monkeypatch.setattr(restore, "request", lambda *args: page)
    restore.check_lesson("local", "student", finished=finished)
    for bad in (finished, None, 0, 1):
        answer["folded"] = bad
        with pytest.raises(RuntimeError, match="reflection history"):
            restore.check_lesson("local", "student", finished=finished)


def test_schema_check_rejects_missing_or_changed_definitions():
    sql = "CREATE TABLE `sample` (\n  id int NOT NULL\n) ENGINE=InnoDB;\n"
    digest = definition_digest(sql, {"sample"})
    assert digest != definition_digest(sql.replace("int", "bigint"), {"sample"})
    assert digest == definition_digest(sql + "INSERT INTO `sample` VALUES (1);\n", {"sample"})
    for bad in ("", sql + sql, sql.replace("sample", "other")):
        with pytest.raises(RuntimeError):
            definition_digest(bad, {"sample"})
