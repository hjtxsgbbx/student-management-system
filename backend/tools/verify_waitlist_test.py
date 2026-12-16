"""Check that a superficially correct head count cannot hide a FIFO regression."""
import pytest

import verify_waitlist as verify


@pytest.mark.parametrize("members,queue", [
    (["S04", "S01"], [(9, "S07"), (10, "S02")]),  # over capacity
    (["S04", "S04"], [(9, "S07"), (10, "S02")]),  # duplicate row
    (["S02"], [(9, "S07"), (10, "S04")]),  # wrong student promoted
    (["S04"], [(9, "S02"), (10, "S07")]),  # reversed queue
    (["S04"], [(9, "S07"), (11, "S02")]),  # old ticket replaced
    (["S04"], [(9, "S07"), (10, "S07")]),  # duplicate applicant
])
def test_database_comparison_preserves_order_tickets_and_multiplicity(members, queue):
    expected = {"fifo1": verify.Roster(["S04"], [(9, "S07"), (10, "S02")])}
    actual = {"fifo1": verify.Roster(members, queue)}
    with pytest.raises(verify.Mismatch, match="fifo1"):
        verify.check_database(expected, actual, [], [])


@pytest.mark.parametrize("notices", [
    [],
    [("S01", "wait-ok-8", "id1"), ("S01", "wait-ok-8", "id2")],
    [("S02", "wait-ok-8", "id1")],
    [("S01", "wait-ok-7", "id1")],
    [("S01", "wait-fail-8", "id1")],
])
def test_notification_must_match_each_recipient_and_ticket_once(notices):
    with pytest.raises(verify.Mismatch, match="通知"):
        verify.check_database({}, {}, [(8, "S01")], notices)


def test_student_readback_catches_stale_positions_and_unrelated_inbox_items():
    roster = {"fifo1": verify.Roster(["S04"], [(9, "S07")])}
    row = dict(courseId="fifo1", capacity=1, joined=False, enrolled=1,
               waiting=1, position=1, blockedReason=None)
    inbox = dict(total=0, unread=0, notices=[])
    verify.check_student("S07", roster, [], [row], inbox)
    with pytest.raises(verify.Mismatch, match="S07"):
        verify.check_student("S07", roster, [], [dict(row, position=2)], inbox)
    with pytest.raises(verify.Mismatch, match="S07"):
        verify.check_student("S07", roster, [("S07", "wait-ok-1", "other")], [row],
                             dict(total=1, unread=1, notices=[dict(notice_id="wrong")]))


def test_reopening_rejects_changed_tail_ticket_and_any_unrelated_notification():
    before = [("opens", 16, "S04", "NULL"), ("opens", 17, "S01", "NULL"),
              ("past", 18, "S04", "NULL"), ("later", 19, "S04", "NULL")]
    previous = [("S01", "wait-ok-1", "earlier")]
    notices = previous + [("S04", "wait-ok-16", "admitted")]
    verify.check_reopening(before, before[1:], previous, notices)
    for tail in [("opens", 20, "S01", "NULL"), ("opens", 17, "S01", "被阻塞")]:
        with pytest.raises(verify.Mismatch, match="票"):
            verify.check_reopening(before, [tail, *before[2:]], previous, notices)
    for extra in [("S01", "wait-ok-17", "tail"), ("S04", "wait-ok-18", "past")]:
        with pytest.raises(verify.Mismatch, match="通知"):
            verify.check_reopening(before, before[1:], previous, notices + [extra])
