'''Compare same-day starts in two trusted packages using exhaustive Python search.
Execute from the extracted evidence folder. The clock and occupancy are synthetic.
'''
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from initial10 import NODE as INITIAL
from multi10 import NODE as RETRY, rows, scenario

ROOT = Path(__file__).resolve().parent


def cases():
    yield scenario("clock-0930", [600]*3, 60, {0:[[600,675]], 1:[[585,660]]}, now=570)
    yield scenario("free-but-elapsed", [600]*2, 60, {1:[[660,840]]}, now=600)
    for start, length in [(16,15), (545,45), (600,60), (790,90), (1321,45), (1379,60)]:
        for delay in [-16,-1,0,14,15,61,180]:
            for mode in range(4):
                blocks = {1:[[start,start+length]]}
                if mode < 2:
                    blocks[0] = [[start,min(1439,start+length+15*mode)]]
                if mode == 2:
                    blocks[0] = [[0,1439]]
                if mode == 3:
                    blocks = {1:[[start+length,1439]]} if start+length < 1439 else {}
                time = min(1439, start+delay)
                if mode == 3 and time < start:
                    continue
                yield scenario(f"{start}-{delay}-{mode}", [start]*3, length, blocks, now=time)


def clock(m):
    return f"{m//60:02d}:{m%60:02d}"


def inputs(c):
    center = c["starts"][0]
    timeline = []
    for m in range(center-180,center+181,15):
        end = m+c["duration"]
        if m < 0 or end >= 1440:
            continue
        conflict = [i+1 for i, busy in enumerate(c["occupied"])
                    if any(a < end and m < b for a,b in busy)]
        timeline.append(dict(start=clock(m), end=clock(end), conflictWeeks=conflict))
    hit = next(t["conflictWeeks"] for t in timeline if t["start"] == clock(center))
    plan = dict(weeks=len(c["starts"]), lastDate=c["dates"][-1], approvalRequired=True, roomTooSmall=False,
                suitableRooms=1, today=c["today"], localTime=clock(c["now"])+":20",
                conflictWeeks=hit, roomTimeline=timeline,
                availableStarts=sum(not t["conflictWeeks"] and t["start"] > clock(c["now"]) for t in timeline))
    return dict(slot=rows(c,c["starts"])[0],plan=plan)


def expected(c):
    groups = []
    for i, busy in enumerate(c["occupied"]):
        origin = c["starts"][i]
        groups.append([m for m in range(1440-c["duration"])
                       if (i or m>c["now"]) and abs(m-origin)<=180 and (m-origin)%15==0
                       and all(m+c["duration"]<=a or m>=b for a,b in busy)])
    blocked = [i+1 for i,g in enumerate(groups) if not g]
    if blocked:
        return dict(blockedWeeks=blocked)
    def costs(v):
        shifts = [abs(a-b) for a,b in zip(v,c["starts"],strict=True)]
        return max(shifts), sum(shifts), sum(a!=b for a,b in zip(v,v[1:])), tuple(-m for m in v)
    winner = min(product(*groups), key=costs)
    peak,total,switches,_ = costs(winner)
    slots = [dict(start=clock(m),end=clock(m+c["duration"]),shiftMinutes=m-o)
             for m,o in zip(winner,c["starts"],strict=True)]
    return dict(slots=slots, maxShift=peak, totalShift=total, switches=switches, blockedWeeks=[])


def run(js, **args):
    p = subprocess.run(["node","-e",js], input=json.dumps(args), encoding="utf8",
                       stdout=subprocess.PIPE,check=True,timeout=60)
    return json.loads(p.stdout)


def measure(jar):
    items = list(cases())
    retry = [c for c in items if c["now"] < c["starts"][0]]
    with ZipFile(jar) as z:
        def code(name):
            return z.read("BOOT-INF/classes/static/"+name+".js").decode("utf8")
        first = run(INITIAL,source=code("weekly-planner"),inputs=list(map(inputs,items)))
        responses = run(RETRY,source=code("academic"),cases=retry)
    return dict(sha256=sha256(jar.read_bytes()).hexdigest(), first=first, retry=responses)


def verify(data):
    items = list(cases())
    solutions = [expected(c) for c in items]
    total = len(items)
    print("Same-day initial",total,"blocked",sum(bool(p["blockedWeeks"]) for p in solutions))
    for edition, part in zip(("第十轮","第十一轮"), data, strict=True):
        recorded = json.loads((ROOT.parent/edition/"rebuild.json").read_text("utf8"))
        if recorded["jarSha256"] != part["sha256"]:
            raise ValueError("Wrong package")
        different, retries = [], iter(part["retry"])
        for c, target, first in zip(items,solutions,part["first"],strict=True):
            if first != target:
                different.append(c["name"])
            if c["now"] >= c["starts"][0]:
                continue
            got = next(retries)
            if target["blockedWeeks"]:
                if any(f"第 {w} 周" not in got.get("error","") for w in target["blockedWeeks"]):
                    raise ValueError(c["name"])
            else:
                slots = [o+s["shiftMinutes"] for o,s in zip(c["starts"],target["slots"],strict=True)]
                if got.get("rows") != rows(c,slots):
                    raise ValueError(c["name"])
        if next(retries,None) is not None:
            raise ValueError("Extra responses")
        if edition == "第十轮" and not {"clock-0930","free-but-elapsed"}.issubset(different):
            raise ValueError("Counterexamples missing")
        if edition == "第十一轮" and different:
            raise ValueError(different)
        print(edition,"initial discrepancies",len(different),"retry pass",len(part["retry"]))


if __name__ == "__main__":
    if len(sys.argv) == 4:
        data = [measure(Path(f)) for f in sys.argv[1:3]]
        with Path(sys.argv[3]).open("x",encoding="utf8") as stream:
            json.dump(data,stream,ensure_ascii=False,indent=1)
    else:
        verify(json.loads((ROOT/"today.json").read_text("utf8")))
