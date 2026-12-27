"""Compare the actual revisedWeeks JS with exhaustive Python enumeration.

python multi10.py --jar <application.jar> --out <new directory> [--js <local academic.js>]

Run only trusted local application code. Node instruments the module's return statement
in memory. Preview and roomTimeline are synthetic. No browser, server or DB is used.
All times in fixtures are minutes from midnight and all intervals are half-open.
An old release may fail the comparison. Its discrepancies are written before exit 1.
"""
import argparse
from collections import Counter
from datetime import date, timedelta
import hashlib
from itertools import product
import json
from pathlib import Path
import subprocess
import zipfile


INPUTS = "4dfb91e5f35490299c35717e69b171f6f1233fe1585f6e5dd588289716d9e3e2"


NODE = r"""
const fs = require('node:fs'), vm = require('node:vm');
const {source, cases} = JSON.parse(fs.readFileSync(0, 'utf8'));
const hook = /return\s*\{\s*render\s*,\s*showChange\s*,\s*dirty\s*,\s*busy\s*\};/g;
if (source.match(hook)?.length !== 1) throw Error('Cannot locate AcademicUI exports');
const revisedWeeks = vm.runInNewContext(
  source.replace(hook, 'return {revisedWeeks};') + '\nAcademicUI.revisedWeeks'
);
const mins = v => 60*Number(v.slice(0,2))+Number(v.slice(3,5));
const hhmm = n => [Math.floor(n/60), n%60].map(x=>String(x).padStart(2,'0')).join(':');

async function solve(c) {
  const original = c.starts.map((s,i) => ({
    courseId:'C', roomId:'R', date:c.dates[i], start:hhmm(s), end:hhmm(s+c.duration)
  }));
  const clashes = (i,s,e) => c.occupied[i].some(([a,b])=>s<b && e>a);
  const calls = {previews:[], queries:[]};
  const preview = async rows => {
    calls.previews.push(JSON.parse(JSON.stringify(rows)));
    const hits = [];
    rows.forEach((slot,i) => {
      if (clashes(i,mins(slot.start),mins(slot.end))) hits.push({row:i+1});
    });
    if (c.reverse) hits.reverse();
    if (c.duplicates) hits.push(...hits);
    return hits;
  };
  const api = async (method,url,body) => {
    const {slot,kind,weeks} = body;
    if (method!=='POST' || url!=='/api/schedule/suggestions' || kind!=='CLASS' ||
        weeks!==c.starts.length || slot.date!==c.dates[0] || slot.courseId!=='C' ||
        slot.roomId!=='R' || mins(slot.end)-mins(slot.start)!==c.duration)
      throw Error('Unexpected suggestions request');
    const center = mins(slot.start), roomTimeline = [];
    calls.queries.push(center);
    for (let s=center-180; s<=center+180; s+=15) {
      const e = s+c.duration;
      if (s<0 || e>1439) continue;
      const conflictWeeks = [];
      for (let i=0; i<weeks; ++i) if (clashes(i,s,e)) conflictWeeks.push(i+1);
      roomTimeline.push({start:hhmm(s)+':00', end:hhmm(e)+':00', conflictWeeks});
    }
    return {roomTooSmall:false, suitableRooms:1, roomTimeline, today:c.today, localTime:hhmm(c.now)+':20'};
  };
  try {
    const rows = await revisedWeeks(original,preview,api);
    return {...calls, rows};
  } catch (e) {
    return {...calls, error:e.message};
  }
}
(async () => {
  const results = [];
  for (const c of cases) results.push(await solve(c));
  process.stdout.write(JSON.stringify(results));
})().catch(e=>{ console.error(e); process.exitCode=2; });
"""


def scenario(name, starts, duration, blocks, *, now=None, reverse=False, duplicates=False):
    first = date(2030, 1, 10)
    dates = [(first + timedelta(weeks=i)).isoformat() for i in range(len(starts))]
    return dict(name=name, starts=list(starts), duration=duration, dates=dates,
                occupied=[blocks.get(i, []) for i in range(len(starts))],
                today=dates[0] if now is not None else "2030-01-01",
                now=now if now is not None else 720, reverse=reverse, duplicates=duplicates)


def cases():
    # Every three-week pattern on this grid, all masks with two or three blocked weeks.
    for duration in (90, 45, 135):
        for levels in product((0, -1, 1), repeat=3):
            starts = [540 + k * duration for k in levels]
            for mask in (3, 5, 6, 7):
                blocks = {i: [[s, s + duration]] for i, s in enumerate(starts) if mask & (1 << i)}
                name = f"grid-{duration}-{'-'.join(map(str, starts))}-{mask}"
                if starts == [540, 540, 450] and mask == 3:
                    name = "reviewer-example"
                yield scenario(name, starts, duration, blocks)
    # Center and length of the obstruction need not match the original lesson.
    for duration, width, delta, side in product((40, 83, 120), (1, 36, 103), (0, 7, 29), (-1, 1)):
        starts = [483, 507, 599, 690]
        blocks = {i: [[s + delta, s + delta + width]] for i, s in enumerate(starts[:3])}
        starts[-1] += side * 60
        yield scenario(f"offset-{duration}-{width}-{delta}-{side}", starts, duration, blocks)
    both = {0: [[540, 630]], 1: [[540, 630]]}
    yield scenario("reverse-duplicates", [540, 540, 450], 90, both, reverse=True, duplicates=True)
    yield scenario("unchanged-touching", [540, 540], 90, {0: [[450, 540], [630, 720]]})
    yield scenario("today-equal-minute", [540, 450], 90, both, now=450)
    yield scenario("today-next-minute", [540, 450], 90, both, now=449)
    yield scenario("today-expired-options", [540, 450], 90, {0: [[540, 900]]}, now=539)
    yield scenario("one-blocked", [630, 450, 540], 90, {2: [[540, 630]]})
    yield scenario("start-midnight", [0, 60, 75], 60, {0: [[0, 60]], 1: [[50, 120]]})
    yield scenario("end-2359", [1319, 1379], 60, {0: [[1319, 1379]], 1: [[1379, 1439]]})
    yield scenario("only-plus180", [540, 720], 90, {0: [[0, 720]]})
    yield scenario("only-minus180", [540, 360], 90, {0: [[450, 1439]]})
    yield scenario("over-radius", [540, 720], 90, {0: [[0, 721]]})
    yield scenario("blocked-last", [540, 540, 540], 90, {**both, 2: [[0, 1439]]})
    yield scenario("four-consecutive", [540] * 4, 90, {i: [[540, 630]] for i in range(4)})
    yield scenario("long-sparse", [540] * 51 + [450], 90, {i: [[540, 630]] for i in (49, 50)})


def choices(c):
    # Independent of the JS API double. Use integer minutes and explicit disjointness.
    result = []
    for start, day, occupied in zip(c["starts"], c["dates"], c["occupied"], strict=True):
        def free(s):
            return all(s >= b or s + c["duration"] <= a for a, b in occupied)
        if free(start):
            result.append([start])
        else:
            result.append([s for s in range(1440 - c["duration"])
                           if abs(s - start) <= 180 and (s - start) % 15 == 0
                           and (day > c["today"] or (day == c["today"] and s > c["now"]))
                           and free(s)])
    return result


def objective(old, new):
    shift = sum(abs(a - b) for a, b in zip(old, new, strict=True))
    switches = sum(a != b for a, b in zip(new, new[1:]))
    return shift, switches, tuple(new)


def prefer(candidate, best):
    """Minimize the first two costs. On ties take the later first differing week."""
    return (best is None or candidate[:2] < best[:2]
            or (candidate[:2] == best[:2] and candidate[2] > best[2]))


def rows(c, starts):
    def fmt(t):
        return f"{t // 60:02d}:{t % 60:02d}"
    return [dict(courseId="C", roomId="R", date=day, start=fmt(t), end=fmt(t + c["duration"]))
            for day, t in zip(c["dates"], starts, strict=True)]


def evaluate(c, actual):
    old, domain = c["starts"], choices(c)
    changed = [i for i, s in enumerate(old) if s not in domain[i]]
    required = {old[i] for i in changed}
    best, count = None, 0
    for candidate in product(*domain):
        count += 1
        cost = objective(old, candidate)
        if prefer(cost, best):
            best = cost
    answer = None
    problems = []
    previews, queries = actual["previews"], actual["queries"]
    if not previews or previews[0] != rows(c, old):
        problems.append("initial-preview")
    if len(queries) != len(set(queries)) or not set(queries) <= required:
        problems.append("unexpected-query")
    if best is None:
        if "没有合适空档" not in actual.get("error", "") or len(previews) != 1:
            problems.append("expected-no-window")
    elif not isinstance(actual.get("rows"), list):
        problems.append("missing-result")
    else:
        returned = actual["rows"]
        if set(queries) != required or len(previews) != (2 if changed else 1) or previews[-1] != returned:
            problems.append("final-preview")
        try:
            selected = [int(r["start"][:2]) * 60 + int(r["start"][3:]) for r in returned]
            if rows(c, selected) != returned or any(s not in ds for s, ds in zip(selected, domain, strict=True)):
                problems.append("infeasible-or-altered-row")
            else:
                answer = objective(old, selected)
                if answer != best:
                    problems.append("shift" if answer[0] != best[0] else
                                    "switches" if answer[1] != best[1] else "tie-only")
        except (ValueError, KeyError, TypeError):
            problems.append("invalid-result")
    return dict(case=c, blockedWeeks=[i + 1 for i in changed], combinations=count, optimum=best,
                observed=answer, queries=queries, previewCount=len(previews),
                error=actual.get("error"), problems=problems)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--js", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    jar_hash = digest(args.jar.read_bytes())
    with zipfile.ZipFile(args.jar) as bundle:
        raw = bundle.read("BOOT-INF/classes/static/academic.js")
    if args.js and args.js.read_bytes() != raw:
        raise ValueError("JAR and supplied academic.js differ")
    fixtures = list(cases())
    if len(fixtures) != 392 or digest(json.dumps(fixtures, sort_keys=True).encode()) != INPUTS:
        raise ValueError("Original question set changed")
    payload = json.dumps(dict(source=raw.decode("utf-8-sig"), cases=fixtures))
    process = subprocess.run(["node", "-e", NODE], input=payload, capture_output=True,
                             text=True, encoding="utf-8", timeout=60)
    if process.returncode:
        raise RuntimeError(process.stderr)
    report = [evaluate(c, result) for c, result in zip(fixtures, json.loads(process.stdout), strict=True)]
    failures = Counter(reason for r in report for reason in r["problems"])
    valid_pairs = [r for r in report if r["observed"] is not None and r["optimum"] is not None]
    def totals(key):
        return dict(absoluteShiftMinutes=sum(r[key][0] for r in valid_pairs),
                    adjacentStartChanges=sum(r[key][1] for r in valid_pairs))

    summary = dict(
        scope="revisedWeeks with synthetic preview and same-room timeline; no server or user timing",
        order=["absoluteShiftMinutes", "adjacentStartChanges", "descendingStartVector"],
        scriptSha256=digest(Path(__file__).read_bytes()),
        academicJsSha256=digest(raw), jarSha256=jar_hash,
        inputSha256=digest(json.dumps(fixtures, sort_keys=True).encode()),
        total=len(report), multipleBlocked=sum(len(r["blockedWeeks"]) >= 2 for r in report),
        feasible=sum(r["optimum"] is not None for r in report),
        impossible=sum(r["optimum"] is None for r in report),
        combinations=sum(r["combinations"] for r in report),
        validPairs=len(valid_pairs), optimumTotals=totals("optimum"), observedTotals=totals("observed"),
        passed=sum(not r["problems"] for r in report), differences=failures,
        tieExample=report[0],
        example=next(r for r in report if r["case"]["name"] == "reviewer-example"),
    )
    if digest(args.jar.read_bytes()) != jar_hash:
        raise ValueError("JAR changed during the experiment")
    args.out.mkdir(exist_ok=False, parents=True)
    for name, data in (("cases", report), ("summary", summary)):
        (args.out / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2 if name == "summary" else None) + "\n",
            encoding="utf-8", newline="\n")
    print(json.dumps(summary, ensure_ascii=False))
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
