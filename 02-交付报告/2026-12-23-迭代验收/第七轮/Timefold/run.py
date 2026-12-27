"""Run an isolated Timefold solver and verify its raw output by enumerating the finite domain."""
import csv
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import date, timedelta

ROOT = Path(__file__).resolve().parent
FIELDS = ('date', 'weeks', 'start', 'end')
GRID = range(-180, 181, 15)
# Independent specification in wall-clock hours, half-open blocked intervals.
OCCUPANCY = {
    '2026-10-05': ('06:00', '10:30'),
    '2026-10-12': ('09:00', '13:30'),
    '2026-10-26': ('05:00', '15:00'),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def minute(value):
    h, m = map(int, value.split(':'))
    return 60 * h + m


def require(test, msg):
    if not test:
        raise ValueError(msg)


def penalties(shifts):
    absolute = list(map(abs, shifts))
    return (sum(bool(x) for x in shifts), max(absolute), sum(absolute),
            sum(x != y for x, y in itertools.pairwise(shifts)))


def inputs(rows):
    return ''.join('\t'.join(map(str, (i, *(row[k] for k in FIELDS)))) + '\n'
                   for i, row in enumerate(rows, 1)).encode('ascii')


def verify(i, item, records):
    first = date.fromisoformat(item['date'])
    dates = [(first + timedelta(weeks=n)).isoformat() for n in range(item['weeks'])]
    start, end = minute(item['start']), minute(item['end'])
    require(len(records) == len(dates), f'case {i}: wrong number of lessons')
    legal, returned = [], []
    for week, (day, row) in enumerate(zip(dates, records, strict=True), 1):
        require(day in {'2026-10-19', *OCCUPANCY}, 'unknown day')
        a, b = map(minute, OCCUPANCY.get(day, ('00:00', '00:00')))
        allowed = {d for d in GRID if 0 <= start+d < end+d <= 1440
                   and (end+d <= a or start+d >= b)}
        legal.append(allowed)
        delta = int(row['delta'])
        require((row['case'], row['week'], row['date'], row['room'], row['teacher']) ==
                (str(i), str(week), day, 'R', 'T'), f'case {i}: identity mismatch')
        require(delta in GRID and int(row['fromMinute']) == start+delta
                and int(row['toMinute']) == end+delta, f'case {i}: wrong times')
        returned.append(delta)
    blocked = [n for n, valid in enumerate(legal, 1) if not valid]
    violations = [n for n, (x, valid) in enumerate(zip(returned, legal, strict=True), 1)
                  if x not in valid]
    # Enumerate even infeasible assignments. Hard violations rank before all preferences.
    def objective(xs):
        return (sum(d not in ok for d, ok in zip(xs, legal, strict=True)), *penalties(xs))
    best = min(map(objective, itertools.product(GRID, repeat=len(dates))))
    require(best == objective(returned) and violations == blocked, f'case {i}: suboptimal assignment')
    score = f'[{ -best[0]}]hard/[' + '/'.join(str(-n) for n in best[1:]) + ']soft'
    require(all(r['score'] == score and r['feasible'] == str(not blocked).lower() for r in records),
            f'case {i}: invalid score/flag')
    return dict(case=i, **{k: item[k] for k in FIELDS}, blocked=blocked, feasible=not blocked,
                legalCounts=list(map(len, legal)), returned=returned, violations=violations,
                timefoldScore=score, exhaustiveMinimum=best, assignments=25**len(dates),
                plan=None if blocked else returned)


def aggregate(plans):
    return dict(weeks=sum(map(len, plans)), changed=sum(penalties(p)[0] for p in plans),
                maxMinutes=max(penalties(p)[1] for p in plans),
                sumOfCaseMaxMinutes=sum(penalties(p)[1] for p in plans),
                minutes=sum(penalties(p)[2] for p in plans),
                switches=sum(penalties(p)[3] for p in plans))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf8')


def main():
    paired = Path(sys.argv[1]).resolve(strict=True)
    out = Path(sys.argv[2]).resolve()
    out.mkdir(exist_ok=False)
    source = json.loads(paired.read_text(encoding='utf-8-sig'))
    # This TSV is the entire input stream to Trial. No prior solution, metadata or answer.
    sample = [{k: row[k] for k in FIELDS} for row in source['samples']]
    payload = inputs(sample)
    require(len(sample) == 60 and len({tuple(r.values()) for r in sample}) == 60, 'incorrect input count')
    (out/'input.tsv').write_bytes(payload)
    subprocess.run(['javac', '-encoding', 'UTF-8', '-cp', 'lib/*', 'Trial.java'], cwd=ROOT, check=True)
    result = subprocess.run(['java', '-Xmx256m', '-cp', '.' + os.pathsep + 'lib/*', 'Trial'],
                            input=payload, capture_output=True, cwd=ROOT, timeout=90)
    (out/'solver.log').write_bytes(result.stderr)
    result.check_returncode()
    (out/'output.tsv').write_bytes(result.stdout)
    reader = csv.DictReader(io.StringIO(result.stdout.decode('ascii')), delimiter='\t')
    cases = [verify(i, row, list(itertools.islice(reader, row['weeks'])))
             for i, row in enumerate(sample, 1)]
    require(next(reader, None) is None, 'extra solver records')
    # Only the comparison below consumes any reference results.
    plans, other, equal, same_objective, same_blocked = [], [], 0, 0, 0
    for row, ref in zip(cases, source['samples'], strict=True):
        same_blocked += row['blocked'] == ref['blocked']
        if not row['feasible'] or ref['blocked']:
            continue
        require('shifts' in ref or not ref['conflicts'], 'missing conflict repair')
        reference = ref.get('shifts', [0] * row['weeks'])
        require(len(reference) == row['weeks'], 'missing reference entries')
        for n, d in enumerate(reference):
            day = (date.fromisoformat(row['date']) + timedelta(weeks=n)).isoformat()
            a, b = map(minute, OCCUPANCY.get(day, ('00:00', '00:00')))
            require(d in GRID and (minute(row['end'])+d <= a or minute(row['start'])+d >= b),
                    'reference overlaps closure')
        plans.append(row['plan'])
        other.append(reference)
        row['reference'] = reference
        row['sameOffsets'] = row['plan'] == reference
        row['sameObjective'] = penalties(row['plan']) == penalties(reference)
        equal += row['sameOffsets']
        same_objective += row['sameObjective']
    (out/'cases.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in cases), encoding='utf8')
    summary = dict(engine='ai.timefold.solver:timefold-solver-core:1.35.0',
                   phase='BRUTE_FORCE', seed=7001, jar=source['jar'], pairedSHA256=digest(paired),
                   cases=len(cases), lessons=sum(r['weeks'] for r in cases),
                   assignmentsVerified=sum(r['assignments'] for r in cases),
                   verifiedOptima=len(cases), feasible=sum(r['feasible'] for r in cases),
                   infeasible=sum(not r['feasible'] for r in cases), matchingBlockedWeeks=same_blocked,
                   common=len(plans), identicalOffsets=equal, identicalObjectives=same_objective,
                   timefold=aggregate(plans), reference=aggregate(other),
                   files={p.name:digest(p) for p in sorted(out.glob('*')) if p.is_file()},
                   libraries={p.name:digest(p) for p in sorted((ROOT/'lib').glob('*.jar'))})
    write_json(out/'summary.json', summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ('files','libraries')}))


if __name__ == '__main__':
    main()

