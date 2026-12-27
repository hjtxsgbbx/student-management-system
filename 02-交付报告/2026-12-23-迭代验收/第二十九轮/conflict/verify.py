"""Verify the desensitized two-window run with Python's standard library."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def verify(d):
    assert d["jar"] == "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
    assert d["fixture"] == "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
    assert d["script"] == sha256((HERE/"collect.py").read_bytes()).hexdigest()
    assert d["browser"] and datetime.fromisoformat(d["utc"]).tzinfo is not None
    initial = [None,0,59.9,60] + [72]*46 + [99.5]
    assert d["start"] == dict(version=6, recorded=50, values=initial)
    assert d["first"] == d["second"] == dict(version=6,page=1,size=50,total=51,values=initial[:50])
    for i, peer, version, read in [(1,97,7,"afterFirstRejection"), (2,76,8,"beforeView")]:
        values = [None,peer] + initial[2:]
        assert d[f"a{i}"] == dict(status=200,v=version-1,row=2,value=peer,current=version,changed=1)
        assert d[read] == dict(version=version,recorded=50,values=values)
        assert d[f"b{i}"] == dict(status=409,v=version-1,row=1,value=79.5,current=version,
                                  error="STALE_VERSION",rejected=True,received=version-1,
                                  latest=values,draft="79.5")
        assert d[f"view{i}"] == dict(label=f"冲突时的服务器快照 v{version} · 本页 50 人 · 只读",
                                     values=["未录入"]+[str(v) for v in values[1:50]],
                                     editable=0,requests=[],draft="79.5")
    assert d["b3"] == dict(status=200,v=8,row=1,value=79.5,current=9,changed=1)
    assert d["illegal"] == dict(status=400,submitted=[66,101],error="INVALID_SCORE",
                                partial=False,row=2,identified=True)
    assert d["afterRetry"] == d["afterIllegal"] == dict(version=9,recorded=51,values=[79.5,76]+initial[2:])
    assert d["reloaded"] == ["79.5","76"] and d["page2"] == "99.5"


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)>2:
        raise SystemExit("Use python -B -X utf8 verify.py [RESULT_FILE]")
    path = Path(sys.argv[1]) if len(sys.argv)==2 else HERE/"observed.json"
    raw = path.read_text("utf8")
    verify(json.loads(raw))
    for section, key, replacement in [
        ("b1","draft",""), ("view1","label","v8"), ("view2","values",[]),
        ("b3","changed",51), ("afterRetry","recorded",50), ("illegal","partial",True),
        ("afterIllegal","version",10)
    ]:
        bad = json.loads(raw)
        bad[section][key] = replacement
        try:
            verify(bad)
        except AssertionError:
            continue
        raise AssertionError((section,key))
    print("PASS S16/S18 v6-v9, 51 rows, 2 conflicts, 2 read-only previews, invalid batch and 7 negatives")
