from pathlib import Path
from zipfile import ZipFile
import json
import sys
from hashlib import sha256

from today import run, cases, inputs, expected, clock, INITIAL

ROOT = Path(__file__).resolve().parent


def questions():
    example = next(cases())
    return [dict(example, now=t) for t in range(510, 811, 5)]


def preview(jar):
    with ZipFile(jar) as z:
        source = z.read("BOOT-INF/classes/static/weekly-planner.js")
    rows = run(INITIAL, source=source.decode("utf8"), inputs=list(map(inputs, questions())))
    return dict(jar=sha256(jar.read_bytes()).hexdigest(), planner=sha256(source).hexdigest(), rows=rows)


def audit(samples):
    for folder, sample in zip([ROOT.parent/'第十轮', ROOT], samples, strict=True):
        p = json.loads((folder/'multi/initial.json').read_text('utf8'))
        if sample['jar']!=p['jarSha256'] or sample['planner']!=p['weeklyPlannerSha256']:
            raise ValueError('Package does not match the weekly grid')
    result = []
    for c, old, new in zip(questions(), samples[0]['rows'], samples[1]['rows'], strict=True):
        if new != expected(c):
            raise ValueError(c['now'])
        def times(plan):
            return [s['start'] for s in plan.get('slots',[])]
        result.append([clock(c['now']),times(old),times(new)])
    return result


if __name__=='__main__':
    if len(sys.argv)==4:
        data=[preview(Path(x)) for x in sys.argv[1:3]]
        with Path(sys.argv[3]).open('x',encoding='utf8') as stream:
            json.dump(data,stream,indent=1)
    else:
        out=audit(json.loads((ROOT/'slider.json').read_text('utf8')))
        print('PASS',len(out),out[0],out[12],out[-1])
