"""Recalculate tradeoffs from a verify_weekly_plans result. Run in backend."""
import json
from pathlib import Path
import sys
from collections import Counter
from itertools import pairwise
sys.path.insert(0,str(Path("tools").resolve()))
from verify_weekly_plans import independent_starts

if not __debug__:
    raise RuntimeError("Run without -O")
data=json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
results = {}
for item in data["samples"]:
    count=item["weeks"]
    allowed=independent_starts(item,count)
    common=set.intersection(*allowed)
    assert len(common)==item["shared"]
    blocked=[i+1 for i,choices in enumerate(allowed) if not choices]
    assert blocked==item["blocked"]
    if blocked:
        key="noSolution"
    elif common:
        key="bothWithConflict" if item["conflicts"] else "unaffected"
    else:
        key="flexibleOnly"
    group=results.setdefault(key,Counter())
    group.update(samples=1,weeks=count)
    if blocked:
        group.update(blockedWeeks=len(blocked))
        continue
    proposal=item.get("shifts",[0]*count)
    assert all(delta in options for delta,options in zip(proposal,allowed,strict=True))
    assert all(abs(delta)==min(map(abs,options)) for delta,options in zip(proposal,allowed,strict=True))
    scores={"weekly":proposal}
    if common:
        step=min(common,key=lambda d:(abs(d),-d))
        scores["shared"]=[step]*count
        scores["conflictsOnly"]=[step if i+1 in item["conflicts"] else 0 for i in range(count)]
    for plan,shifts in scores.items():
        assert all(delta in options for delta,options in zip(shifts,allowed,strict=True))
        group[plan+"Moved"]+=sum(offset!=0 for offset in shifts)
        group[plan+"Minutes"]+=sum(map(abs,shifts))
        group[plan+"Transitions"]+=sum(lhs!=rhs for lhs,rhs in pairwise(shifts))
assert sum(v['samples'] for v in results.values())==data['cases']
print(json.dumps(dict(jar=data["jar"],groups=results),indent=2))
