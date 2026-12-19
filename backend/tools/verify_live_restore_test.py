"""A replay is safe to start only with one coordinate and a complete local sequence."""
import pytest

from verify_live_restore import log_range, snapshot_position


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
