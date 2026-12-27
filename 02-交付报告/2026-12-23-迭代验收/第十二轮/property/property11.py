"""Offline property check for revisedWeeks in trusted local application JARs.

python property11.py --old <r10.jar> [--new <r11.jar>] [--out <fresh directory>]
python property11.py --verify <directory>

Python 3.10+ and Node 18+, standard libraries only. No browser, DB or live API.
All times in cases are minutes since midnight. Occupancy is half-open.
"""
import argparse
from collections import Counter
from datetime import date, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import platform
import random
import re
import subprocess
import zipfile


SEED = 2026122311
INPUTS = "8a82a77f478a9152419e50e11cc1ed31fd893a5e8cf4290ee6e2fb2f07a57f6c"
RESOURCE = "BOOT-INF/classes/static/academic.js"
RECORDS = "cases.jsonl.gz"

NODE = r"""
const fs = require('node:fs'), vm = require('node:vm');
const {source, cases} = JSON.parse(fs.readFileSync(0, 'utf8'));
const hook = /return\s*\{\s*render\s*,\s*showChange\s*,\s*dirty\s*,\s*busy\s*\};/g;
if (source.match(hook)?.length !== 1) throw Error('Cannot locate AcademicUI exports');
const revisedWeeks = vm.runInNewContext(
  source.replace(hook, 'return {revisedWeeks};') + '\nAcademicUI.revisedWeeks'
);
const mins = s => 60 * Number(s.slice(0,2)) + Number(s.slice(3,5));
const hhmm = n => [Math.floor(n/60), n%60].map(x=>String(x).padStart(2,'0')).join(':');
const copy = x => JSON.parse(JSON.stringify(x));

async function run(c) {
  const original = c.starts.map((s,i) => ({
    courseId:'C', roomId:'R', date:c.dates[i], start:hhmm(s), end:hhmm(s+c.duration)
  }));
  const clashes = (i,s,e) => c.occupied[i].some(([a,b]) => s<b && e>a);
  const log = {previews:[], requests:[], events:[]};
  const preview = async rows => {
    const hits = [];
    rows.forEach((r,i) => {
      if (clashes(i,mins(r.start),mins(r.end))) hits.push({row:i+1});
    });
    if (c.disorder) hits.push(...hits.reverse().slice(0,3));
    log.previews.push(copy({rows,hits}));
    log.events.push(0);
    return hits;
  };
  // Resolve simultaneous requests in reverse order, after the current turn.
  const pending = [];
  const api = async (method,url,body) => {
    const request = copy({method,url,body});
    const id = log.requests.push(request);
    log.events.push(id);
    await new Promise(resolve => {
      pending.push(resolve);
      if (pending.length===1) setImmediate(() => {
        while (pending.length) pending.pop()();
      });
    });
    log.events.push(-id);
    const center = mins(body.slot.start), roomTimeline = [];
    const duration = mins(body.slot.end) - center;
    for (let start=center-180; start<=center+180; start+=15) {
      const end = start+duration;
      if (start<0 || end>1439) continue;
      const conflictWeeks = [];
      for (let i=0; i<c.starts.length; ++i)
        if (clashes(i,start,end)) conflictWeeks.push(i+1);
      roomTimeline.push({start:hhmm(start)+':00',end:hhmm(end)+':00',conflictWeeks});
    }
    request.minutes = roomTimeline.map(row=>mins(row.start));
    return {roomTooSmall:false, suitableRooms:1, approvalRequired:true, weeks:body.weeks,
            lastDate:c.dates.at(-1), today:c.today, localTime:hhmm(c.now)+':20', roomTimeline};
  };
  try {
    log.rows = await revisedWeeks(original,preview,api);
  } catch (error) {
    log.error = error.message;
    log.blocked = error.blocked;
  }
  return log;
}
(async () => {
  const logs = [];
  for (const c of cases) logs.push(await run(c));
  process.stdout.write(JSON.stringify({node:process.version,logs}));
})().catch(e=>{console.error(e); process.exitCode=2;});
"""


def scenario(name, starts, duration=60, *, overrides=None, now=None, disorder=False):
    starts = list(starts)
    first = date(2030, 1, 10)
    dates = [(first + timedelta(weeks=i)).isoformat() for i in range(len(starts))]
    occupied = [(overrides or {}).get(i, [[s, s + duration]]) for i, s in enumerate(starts)]
    if (not 5 <= len(starts) <= 52 or not all(0 <= s < s+duration <= 1439 for s in starts)
            or not all(0 <= a < b <= 1439 for week in occupied for a, b in week)
            or (now is not None and not 0 <= now < starts[0])):
        raise ValueError(name)
    return dict(name=name, starts=starts, duration=duration, dates=dates, occupied=occupied,
                today=dates[0] if now is not None else "2030-01-01",
                now=now if now is not None else 720, disorder=disorder)


def fixtures():
    # Same grid, selected centers 360/375/390 minutes apart. The middle
    # week has only one solution, exactly 180 minutes later than requested.
    for delta in (360, 375, 390):
        yield scenario(f"gap-{delta}", [303, 318, 498, 633, 303+delta],
                       overrides={2: [[0, 678]]}, disorder=True)
    yield scenario("disjoint", [0, 15, 30, 420, 435, 990, 1005, 1320])
    yield scenario("dense52", range(243, 1023, 15), disorder=True)
    yield scenario("residues15", range(480, 495), 1, disorder=True)
    yield scenario("interleaved", [481, 482, 496, 497, 511, 512, 526, 527, 541, 542], 1)
    yield scenario("left-edge", range(0, 181, 15), 41)
    yield scenario("right-edge", range(1199, 1380, 15))
    yield scenario("both-edges", [0, 15, 30, 60, 75, 90, 105, 120], 1319,
                   overrides={i: [[85, 86]] for i in range(5)})
    yield scenario("end-at-2359", [1319, 1349, 1364, 1379, 1304], 60,
                   overrides={0: [[0, 1379]]})
    yield scenario("start-at-0000", [180, 195, 210, 225, 240], 45,
                   overrides={0: [[45, 1439]]})
    yield scenario("outside-radius", [435, 450, 465, 480, 495], 45,
                   overrides={1: [[0, 631]], 3: [[344, 1439]]})
    yield scenario("multiple-missing", [723, 603, 588, 663, 558, 708, 693, 603],
                   overrides={i: [[0, 1439]] for i in (0, 2, 5, 7)}, disorder=True)
    for now in (479, 480, 539):
        yield scenario(f"today-{now}", [540, 450, 480, 510, 555, 585],
                       overrides={0: [[540, 1439]]}, now=now, disorder=True)
    yield scenario("today-next-week", [540, 480, 495, 510, 525, 555],
                   overrides={1: [[480, 1439]]}, now=539)
    yield scenario("tie-chain", [540, 540, 450, 615, 645, 675, 705, 735], 90,
                   overrides={2: [[360, 450], [540, 600]]}, disorder=True)
    for k in range(5):
        # 52 rows, many distinct original starts, at most four blocked starts.
        starts = [453 + i*15 for i in range(52)]
        if k:
            starts[:26] = [453 + (i % k)*15 for i in range(26)]
        yield scenario(f"direct-{k}", starts, 83, disorder=True,
                       overrides={i: [] for i in range(26 if k else 0, 52)})

    rng = random.Random(SEED)
    for n in range(5, 53):
        for family in ("dense", "mixed", "separate"):
            d = rng.choice((1, 37, 45, 60, 83, 90, 137))
            if family == "dense":
                base = rng.randrange(1440-d-(n-1)*15)
                starts = [base+i*15 for i in range(n)]
            elif family == "mixed":
                residues = rng.sample(range(15), rng.randint(2, 7))
                starts = [rng.randrange((1440-d)//15)*15 + rng.choice(residues) for _ in range(n)]
                starts[-1] = starts[0]
            else:
                starts = [491 + (i % 15) for i in range(n)]
            rng.shuffle(starts)
            blocks = {}
            for i, s in enumerate(starts):
                if family == "mixed" and i % 7 == 3:
                    blocks[i] = [[s+d, s+d+1]] if s+d < 1439 else []
                elif family == "mixed" and n % 4 == 0 and i in (0, n//2, n-1):
                    blocks[i] = [[0, 1439]]
                else:
                    t = s+rng.randrange(d)
                    blocks[i] = [[max(0, t-rng.randrange(21)), min(1439, t+rng.randint(1, 23))]]
            now = starts[0]-1 if starts[0] and n % 3 == 0 else None
            yield scenario(f"{family}-{n}", starts, d, overrides=blocks,
                           now=now, disorder=n % 2 == 0)


def window(center, d):
    # Scan every legal minute, independently of the JS offset loop.
    return [s for s in range(1440-d) if abs(s-center) <= 180 and (s-center) % 15 == 0]


def minimum_cover(windows):
    """Prefix DP over required grid points. Try every interval containing each point."""
    total = 0
    for residue in {s % 15 for s in windows}:
        group = [w for s, w in windows.items() if s % 15 == residue]
        points = sorted({t for w in group for t in w})
        dp = [0] + [len(group)+1]*len(points)
        for i, end in enumerate(points, 1):
            dp[i] = min(1+dp[points.index(w[0])] for w in group if end in w)
        total += dp[-1]
    return total


def optimum(starts, domains):
    # Forward DP over ALL feasible starts. Each state stores the full prefix
    # objective. Negating starts turns the last tie-break into minimization.
    states = {None: (0, 0, ())}
    for s, choices in zip(starts, domains, strict=True):
        states = {
            t: min((cost+abs(t-s), switches+int(prev is not None and prev != t), seq+(-t,))
                   for prev, (cost, switches, seq) in states.items())
            for t in choices
        }
    shift, switches, path = min(states.values())
    return dict(shift=shift, switches=switches, starts=[-t for t in path])


def oracle(c):
    changed, missing, domains, windows = [], [], [], {}
    d = c["duration"]
    for i, s in enumerate(c["starts"]):
        def free(t):
            return all(t >= b or t+d <= a for a, b in c["occupied"][i])

        if free(s):
            domains.append([s])
            continue
        changed.append(i)
        if s not in windows:
            windows[s] = window(s, d)
        day = c["dates"][i]
        choices = [t for t in windows[s] if free(t) and
                   (day > c["today"] or (day == c["today"] and t > c["now"]))]
        if not choices:
            missing.append(i)
        domains.append(choices)
    result = None if missing else optimum(c["starts"], domains)
    return dict(affected=changed, missing=missing, optimum=result, minQueries=minimum_cover(windows),
                requiredMinutes=len({t for grid in windows.values() for t in grid})), windows


def slot(c, i, t):
    def fmt(m):
        return f"{m // 60:02d}:{m % 60:02d}"
    return dict(courseId="C", roomId="R", date=c["dates"][i], start=fmt(t), end=fmt(t+c["duration"]))


def check(c, answer, windows, log, version):
    issues = []
    # Compare entire request bodies. Every center must come from a conflict.
    allowed = {slot(c, 0, s)["start"]: s for s in windows}
    queries, seen = [], set()
    for r in log["requests"]:
        body = r.get("body") or {}
        s = allowed.get((body.get("slot") or {}).get("start"))
        if s is None:
            issues.append("invalid-center")
            continue
        if (r.get("method") != "POST" or r.get("url") != "/api/schedule/suggestions"
                or body != dict(kind="CLASS", slot=slot(c, 0, s), weeks=len(c["starts"]))
                or r.get("minutes") != windows[s]):
            issues.append("invalid-request-or-window")
        queries.append(s)
        seen.update(r.get("minutes", []))
    if len(queries) != len(set(queries)):
        issues.append("duplicate-request")
    required = {t for w in windows.values() for t in w}
    if seen != required:
        issues.append("incomplete-or-extra-coverage")
    target = len(windows) if version == "old" or len(windows) <= 4 else answer["minQueries"]
    if len(queries) != target:
        issues.append("wrong-request-count")

    # 0 = preview, +k = start request k, -k = resolve request k.
    live, opened, peak = set(), 0, 0
    for event in log["events"]:
        if event > 0:
            opened += 1
            if event != opened:
                issues.append("request-order")
            live.add(event)
            peak = max(peak, len(live))
        elif event < 0 and -event in live:
            live.remove(-event)
        elif event < 0 or live:
            issues.append("invalid-completion")
    events = log["events"]
    if (peak != min(len(queries), 4) or live or opened != len(queries)
            or events.count(0) != len(log["previews"]) or events[:1] != [0]
            or (len(log["previews"]) == 2 and events[-1] != 0)):
        issues.append("concurrency-or-preview-order")

    first = [slot(c, i, s) for i, s in enumerate(c["starts"])]
    hits = [{"row": i+1} for i in answer["affected"]]
    if c["disorder"]:
        hits.reverse()
        hits.extend(hits[:3])
    expected = [dict(rows=first, hits=hits)]
    if answer["missing"]:
        message = log.get("error", "")
        labels = re.findall(r"第 (\d+) 周（(\d{4}-\d{2}-\d{2})）", message)
        wanted = [(str(i+1), c["dates"][i]) for i in answer["missing"]]
        if (labels != wanted or log.get("blocked") != answer["missing"]
                or "没有合适空档" not in message or "rows" in log):
            issues.append("wrong-missing-dates")
    else:
        expected_rows = [slot(c, i, s) for i, s in enumerate(answer["optimum"]["starts"])]
        if log.get("rows") != expected_rows or "error" in log:
            issues.append("wrong-optimum-or-row")
        if hits:
            expected.append(dict(rows=expected_rows, hits=[]))
    if log["previews"] != expected:
        issues.append("wrong-preview")
    return dict(queries=queries, peak=peak, coverage=len(seen), problems=sorted(set(issues)))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))+"\n").encode()


def execute(jar, cases):
    jar_hash = sha(jar.read_bytes())
    with zipfile.ZipFile(jar) as archive:
        raw = archive.read(RESOURCE)
    proc = subprocess.run(["node", "-e", NODE], input=encode(dict(source=raw.decode("utf-8-sig"), cases=cases)),
                          capture_output=True, timeout=90)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors="replace"))
    if sha(jar.read_bytes()) != jar_hash:
        raise RuntimeError("JAR changed during the experiment")
    payload = json.loads(proc.stdout)
    if len(payload["logs"]) != len(cases):
        raise RuntimeError("Wrong number of observations")
    return dict(jarSha256=jar_hash, academicJsSha256=sha(raw), node=payload["node"]), payload["logs"]


def evaluate(cases, runs):
    results = []
    for i, c in enumerate(cases):
        answer, windows = oracle(c)
        residues = len({s % 15 for s in windows})
        group = ("direct" if len(windows) <= 4 else "singleResidue" if residues == 1 else
                 "allDifferentResidues" if residues == len(windows) else "mixed")
        logs = {v: raw[i] for v, raw in runs.items()}
        checks = {v: check(c, answer, windows, log, v) for v, log in logs.items()}
        if "new" in logs and any(logs["old"].get(k) != logs["new"].get(k)
                                 for k in ("rows", "error", "blocked", "previews")):
            checks["new"]["problems"].append("different-result")
        results.append(dict(case=c, oracle=answer, group=group, logs=logs, checks=checks))
    return results


def summarize(results, meta, record_hash):
    def metrics(rows):
        stats = dict(cases=len(rows))
        for v in meta["versions"]:
            stats[v] = sum(len(r["logs"][v]["requests"]) for r in rows)
        if "new" in meta["versions"]:
            diffs = [len(r["logs"]["old"]["requests"])-len(r["logs"]["new"]["requests"]) for r in rows]
            stats.update(reduced=sum(d > 0 for d in diffs), unchanged=diffs.count(0),
                         increased=sum(d < 0 for d in diffs), saved=sum(diffs))
        return stats

    problems = Counter(f"{v}.{p}" for r in results for v, check_data in r["checks"].items()
                       for p in check_data["problems"])
    return dict(
        **meta, scope="Offline revisedWeeks with synthetic preview and same-room timeline",
        resource=RESOURCE, seed=SEED, inputsSha256=INPUTS, scriptSha256=sha(Path(__file__).read_bytes()),
        recordsSha256=record_hash, totals=metrics(results),
        groups={g: metrics([r for r in results if r["group"] == g]) for g in sorted({r["group"] for r in results})},
        feasible=sum(not r["oracle"]["missing"] for r in results),
        impossible=sum(bool(r["oracle"]["missing"]) for r in results),
        multipleMissing=sum(len(r["oracle"]["missing"]) > 1 for r in results),
        peak={v: max(r["checks"][v]["peak"] for r in results) for v in meta["versions"]},
        requiredMinutes=sum(r["oracle"]["requiredMinutes"] for r in results),
        passed=sum(not any(data["problems"] for data in r["checks"].values()) for r in results),
        problems=problems,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old", "new", "out", "verify"):
        parser.add_argument("--"+key, type=Path)
    args = parser.parse_args()
    cases = list(fixtures())
    if sha(encode(cases)) != INPUTS:
        raise ValueError("Fixture set changed")
    if args.verify:
        if args.old or args.new or args.out:
            parser.error("--verify accepts a saved run alone")
        saved = json.loads((args.verify / "summary.json").read_bytes())
        meta = {key: saved[key] for key in ("python", "versions")}
        compressed = (args.verify / RECORDS).read_bytes()
        records = [json.loads(s) for s in gzip.decompress(compressed).splitlines()]
        runs = {v: [r["logs"][v] for r in records] for v in meta["versions"]}
        results = evaluate(cases, runs)
        summary = summarize(results, meta, sha(compressed))
        if records != results or saved != summary:
            raise ValueError("Recomputed records or summary differ")
    else:
        if not args.old:
            parser.error("--old is required for execution")
        meta, runs = dict(python=platform.python_version(), versions={}), {}
        for v, jar in (("old", args.old), ("new", args.new)):
            if jar:
                meta["versions"][v], runs[v] = execute(jar, cases)
        results = evaluate(cases, runs)
        compressed = gzip.compress(b"".join(map(encode, results)), mtime=0)
        summary = summarize(results, meta, sha(compressed))
        if args.out:
            args.out.mkdir(exist_ok=False, parents=True)
            (args.out / RECORDS).write_bytes(compressed)
            (args.out / "summary.json").write_bytes((json.dumps(summary, indent=2)+"\n").encode())
    print(json.dumps(summary, indent=2))
    return int(bool(summary["problems"]))


if __name__ == "__main__":
    raise SystemExit(main())
