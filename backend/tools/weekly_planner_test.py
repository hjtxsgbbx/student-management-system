"""Check the browser's weekly planner against every feasible assignment on small cases."""
from copy import deepcopy
from datetime import date, timedelta
from itertools import product
import json
from pathlib import Path
import random
import subprocess


MODULE = Path(__file__).resolve().parents[1] / "src/main/resources/static/weekly-planner.js"
RUN = """
const fs = require('node:fs'), assert = require('node:assert/strict');
global.window = {};
require(process.argv[1]);
const input = fs.readFileSync(0, 'utf8');
const cases = JSON.parse(input);
const solve = args => {
    const result = window.WeeklyPlanner[process.argv[2]](...args);
    assert.notEqual(result, undefined);
    return result;
};
const results = cases.map(solve);
assert.deepEqual(cases, JSON.parse(input));
assert.deepEqual(cases.map(solve), results);
process.stdout.write(JSON.stringify(results));
"""


def solve(*cases, method="solve"):
    result = subprocess.run(
        ["node", "-e", RUN, str(MODULE), method], input=json.dumps(cases),
        stdout=subprocess.PIPE, encoding="utf-8", timeout=15, check=True,
    )
    return json.loads(result.stdout)


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def sample(free, start=540, duration=90):
    """Construct the full same-day grid from legal offsets supplied for each week."""
    first = date(2028, 2, 22)
    original = dict(courseId="crs_01", roomId="rm_a", date=first.isoformat(),
                    start=clock(start), end=clock(start + duration))

    def conflicts(shift):
        return [week for week, options in enumerate(free, 1) if shift not in options]

    windows = [
        dict(start=clock(start + shift) + ":00", end=clock(start + shift + duration) + ":00",
             conflictWeeks=conflicts(shift))
        for shift in range(-180, 181, 15)
        if 0 <= start + shift and start + shift + duration < 1440
    ]
    plan = dict(weeks=len(free), lastDate=(first + timedelta(weeks=len(free) - 1)).isoformat(),
                roomTooSmall=False, suitableRooms=1, conflictWeeks=conflicts(0), roomTimeline=windows,
                availableStarts=sum(not w["conflictWeeks"] for w in windows))
    return plan, original


def test_minute_fallback_keeps_regular_weeks_and_breaks_ties_across_weeks():
    plan, original = sample([[], [], [0, 60]])
    early = dict(week=1, start="07:58", end="09:28")
    late = dict(week=1, start="10:02", end="11:32")
    plan["minuteFallback"] = [early, late, dict(early, week=2)]
    result, = solve((plan, original))
    assert [s["start"] for s in result["slots"]] == ["07:58", "07:58", "09:00"]
    assert (result["maxShift"], result["totalShift"], result["switches"]) == (62, 124, 1)
    plan["minuteFallback"] = [early, late]
    assert solve((plan, original)) == [{"blockedWeeks": [2]}]


def test_minute_fallback_rejects_malformed_stale_or_unnecessary_choices():
    plan, original = sample([[], [0]])
    row = dict(week=1, start="10:02", end="11:32")
    invalid = [None, {}, [None], [row, row], [dict(row, week=0)], [dict(row, week=2)],
               [dict(row, week=3)], [dict(row, end="11:31")], [dict(row, start="10:02:01")],
               [dict(row, start="10:00", end="11:30")], [dict(row, start="12:01", end="13:31")],
               [row, dict(row, start="10:03", end="11:33")]]
    cases = [(dict(plan, minuteFallback=bad), original) for bad in invalid]
    cases.append((dict(plan, approvalRequired=True, today=original["date"], localTime="10:02:35",
                       minuteFallback=[row]), original))
    for method in ("solve", "alternative"):
        assert solve(*cases, method=method) == [None] * len(cases)


def exhaustive(free, start=540, duration=90):
    """Only feasible starts enter the product. Include all voluntary moves and longer shifts.

    Minimize changed weeks, then peak absolute shift, total absolute shift, and consecutive
    start changes, in order. Break a tie in favor of later starts at the first difference.
    """
    if all(0 in options for options in free):
        return None
    blocked = [i for i, options in enumerate(free, 1) if not options]
    if blocked:
        return {"blockedWeeks": blocked}

    def score(path):
        return (sum(t != 0 for t in path), max(map(abs, path)), sum(map(abs, path)),
                sum(a != b for a, b in zip(path, path[1:])), tuple(-t for t in path))

    shifts = min(product(*free), key=score)
    _, peak, total, changes, _ = score(shifts)
    slots = [dict(start=clock(start + t), end=clock(start + t + duration), shiftMinutes=t)
             for t in shifts]
    return dict(slots=slots, maxShift=peak, totalShift=total, switches=changes, blockedWeeks=[])


def test_no_common_start_lookahead_and_tie_breaks():
    scenarios = [
        [[0, 15], [15], [-15], [0, -15]],  # Neither changed week can follow the other.
        [[15, -15], [15, -15], [-15]],  # Choosing later greedily adds a switch.
        [[-30], [-15, -30], [-30]],  # Fewer switches cannot justify extra minutes.
        [[-15, 15], [0, -15, 15], [-15, 15]],  # Lock the middle week.
        [[-15], [15, -15], [15]],  # Either path switches once. Week 2 prefers +15.
        [[15, -15], [-15, 15], [15, -15]],
        [[-180], [], [0], [], [180]],
        [[], []],
        [[0], [0]],
    ]
    assert solve(*(sample(free) for free in scenarios)) == [exhaustive(free) for free in scenarios]


def test_approval_skips_elapsed_options_only_on_the_affected_day():
    plan, original = sample([[-60, 75], [-75, 60], [0]], start=600, duration=60)
    plan.update(approvalRequired=True, today=original['date'], localTime='09:30:00')
    earlier, current, expired, direct = solve(
        (dict(plan, localTime='08:59:59'), original), (plan, original),
        (dict(plan, localTime='11:15:00'), original), (dict(plan, approvalRequired=False), original))
    assert [s['start'] for s in current['slots']] == ['11:15', '11:00', '10:00']
    assert current['totalShift'] == 135
    assert expired == {'blockedWeeks':[1]}
    assert earlier == direct and earlier['slots'][0]['start'] == '09:00'


def test_first_slot_expires_without_a_room_conflict():
    plan, original = sample([list(range(-180, 181, 15)), list(range(-180, 1, 15))], start=600, duration=60)
    assert plan['conflictWeeks'] == []
    plan.update(approvalRequired=True, today=original['date'], localTime='10:00:00', availableStarts=0)
    result, early, direct = solve((plan, original), (dict(plan, localTime='09:59:59'), original),
                                  (dict(plan, approvalRequired=False), original))
    assert [s['start'] for s in result['slots']] == ['10:15', '10:00']
    assert result['totalShift'] == 15 and result['switches'] == 1
    assert early is direct is None


def test_day_edges_and_minute_precision():
    cases = [
        ([[180]], 0, 1),
        ([[-180], [0]], 1380, 59),
        ([[0], [-15, 15], [15]], 547, 73),
        ([[]], 0, 1439),
    ]
    inputs = [sample(*case) for case in cases]
    for _, original in inputs:
        original["start"] += ":00"
        original["end"] += ":00.000"
    assert solve(*inputs) == [exhaustive(*case) for case in cases]


def test_full_year_keeps_all_feasible_weeks_and_counts_every_transition():
    # 2**51 tied prefixes, with a unique zero-switch path forced by week 52.
    full = sample([[15, -15]] * 51 + [[-15]])
    alternating = sample([[0, 180], [180]] * 26)
    blocked = sample([[]] + [[0]] * 50 + [[]])
    smooth, locked, failure = solve(full, alternating, blocked)
    assert smooth == dict(slots=[dict(start="08:45", end="10:15", shiftMinutes=-15)] * 52,
                          maxShift=15, totalShift=780, switches=0, blockedWeeks=[])
    assert locked == exhaustive([[0], [180]] * 26)
    assert locked["switches"] == 51
    assert failure == {"blockedWeeks": [1, 52]}


def test_random_grids_match_exhaustive_search_regardless_of_order():
    rng = random.Random(278304)
    cases, expected = [], []
    for _ in range(300):
        start = rng.randrange(0, 1439)
        duration = rng.randint(1, min(240, 1439 - start))
        valid = [t for t in range(-180, 181, 15) if 0 <= start + t and start + t + duration < 1440]
        free = [rng.sample(valid, rng.randint(1, 4)) for _ in range(rng.randint(1, 7))]
        plan, original = sample(free, start, duration)
        rng.shuffle(plan["roomTimeline"])
        for window in plan["roomTimeline"]:
            rng.shuffle(window["conflictWeeks"])
        cases.append((plan, original))
        expected.append(exhaustive(free, start, duration))
    for i, actual in enumerate(solve(*cases)):
        assert actual == expected[i], (i, cases[i])


def test_reject_stale_incomplete_or_malformed_data():
    plan, original = sample([[0, 15], [15]])
    cases = [(None, original), (plan, None), ({}, {}), sample([[0], [0]])]
    for key, values in [
        ("weeks", [None, 0, 53, 1.5, "2"]),
        ("lastDate", [None, "2028-03-01"]),
        ("roomTooSmall", [True, None, "false"]),
        ("suitableRooms", [0]),
        ("roomTimeline", [None, [], {}, plan["roomTimeline"][1:]]),
        ("conflictWeeks", [None, [], [1], [2, 2], [0], [3], [1.5], ["2"]]),
    ]:
        cases.extend((dict(plan, **{key: value}), original) for value in values)
    for key, values in [
        ("start", ["9:00", "09:00:01", "09:00:00.001", "09:60", "10:30", "11:00", None]),
        ("end", ["24:00", 630, "10:31"]),
        ("date", ["2028-02-30", "2028-02-23", None]),
        ("roomId", ["", None]), ("courseId", [" ", None]),
    ]:
        cases.extend((plan, dict(original, **{key: value})) for value in values)
    for bad in [None, {}, plan["roomTimeline"][1], dict(start="06:01", end="07:31", conflictWeeks=[]),
                dict(start="05:45", end="07:15", conflictWeeks=[]),
                *[dict(plan["roomTimeline"][0], conflictWeeks=c)
                  for c in (None, {}, [0], [3], ["2"], [1, 1], [1.5])],
                dict(plan["roomTimeline"][0], end="07:31:00"),
                dict(plan["roomTimeline"][0], start="06:00:01")]:
        broken = deepcopy(plan)
        broken["roomTimeline"][0] = bad
        cases.append((broken, original))
    assert solve(*cases) == [None] * len(cases)
    assert solve(*cases, method="alternative") == [None] * len(cases)


def test_reducing_switches_is_optional_and_strictly_better_on_switch_count():
    cases = [sample(options) for options in (
        [[90], [-90], [0, -90]], [[-15], [0, -15, 15], [15]],
        [[15], [15]], [[0], [0]], [[15]], [[-15], [], [15]],
        [list(range(-180, 181, 15))] * 51 + [[180]],
    )]
    first, tie, identical, free, single, blocked, year = solve(*cases, method="alternative")
    assert [s["shiftMinutes"] for s in first["slots"]] == [90, -90, -90]
    assert (first["switches"], first["totalShift"], first["maxShift"]) == (1, 270, 90)
    assert [s["shiftMinutes"] for s in tie["slots"]] == [-15, 15, 15]
    assert identical is free is single is blocked is None
    assert year["switches"] == 0 and year["totalShift"] == 180 * 52
    assert len(year["slots"]) == 52


def test_switch_preference_respects_approval_cutoff():
    plan, original = sample([[-30, 15], [-30], [0, -30]])
    plan.update(approvalRequired=True, today=original["date"], localTime="08:30:00")
    current, expired = solve((plan, original), (dict(plan, localTime="09:15:00"), original),
                             method="alternative")
    assert [s["shiftMinutes"] for s in current["slots"]] == [15, -30, -30]
    assert expired is None


def test_switch_preference_matches_full_product():
    def key(path):
        return (sum(a != b for a, b in zip(path, path[1:])), sum(t != 0 for t in path),
                sum(map(abs, path)), tuple(-t for t in path))

    rng = random.Random(9821)
    cases, expected = [], []
    for _ in range(240):
        free = [rng.sample(range(-45, 46, 15), rng.randint(1, 4)) for _ in range(rng.randint(2, 6))]
        plan, original = sample(free)
        rng.shuffle(plan["roomTimeline"])
        cases.append((plan, original))
        nearest = exhaustive(free)
        best = min(product(*free), key=key)
        expected.append(best if nearest and key(best)[0] < nearest["switches"] else None)
    for candidate, target in zip(solve(*cases, method="alternative"), expected, strict=True):
        if target is None:
            assert candidate is None
        else:
            assert tuple(s["shiftMinutes"] for s in candidate["slots"]) == target
            assert candidate["switches"] == key(target)[0]
            assert candidate["totalShift"] == key(target)[2]
            assert candidate["maxShift"] == max(map(abs, target))
