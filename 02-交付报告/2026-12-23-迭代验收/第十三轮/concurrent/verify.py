"""Offline verification. Supply a run directory to verify another run on this same build."""
import hashlib
import json
from pathlib import Path
import sys


def row(index, value):
    return {"studentId":f"stu_010{index}","score":value}


def request(version,*items):
    return dict(version=version,scores=[row(i,value) for i,value in items])


def state(version, first, second, stats, group):
    return {"scores":{f"stu_010{i}":v for i,v in enumerate([first,second,59.9,60],1)},
            "version":version, "locked":False, "status":"DRAFT", "stats":stats, "group":group}


def check(root):
    if not __debug__:
        raise RuntimeError("Assertions required")
    data=json.loads((root/"results.json").read_text("utf8"))
    assert data["jar"]=="5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c"
    assert data["fixture"]=="077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
    if (root.parent/"rebuild.json").exists():
        assert json.loads((root.parent/"rebuild.json").read_text("utf8"))["jarSha256"]==data["jar"]
    v6=state(6,None,0,[8,2,3],[4,3,2,119.9])
    v7=state(7,80.5,60,[8,1,2],[4,4,1,260.4])
    v8=state(8,59,60,[8,1,3],[4,4,2,238.9])
    assert data["initial"]==v6
    invalid=data["invalid"]
    assert invalid["payload"]==request(6,(1,84),(2,101))
    assert invalid["http"]==400 and invalid["error"]=="INVALID_SCORE"
    assert invalid["after"]==v6
    field,=invalid["fields"]
    assert field["row"]==2 and field["studentId"]=="stu_0102"
    first=data["first"]
    assert first["http"]==200 and first["savedVersion"]==7
    assert first["payload"]==request(6,(1,80.5),(2,60))
    assert first["after"]==v7
    assert invalid["partialSave"] is False and field["name"]=="李静" and field["sno"]=="2026010102"
    assert first["summary"]=="本页已录 4 / 4 · 未录入 0 · 低于 60 分 1"
    for name,version,changed,after in [("stale",6,(1,59),v7),("staleAgain",7,(3,90),v8)]:
        collision=data[name]
        assert collision["http"]==409 and collision["error"]=="STALE_VERSION"
        assert collision["yourVersion"]==version and collision["currentVersion"]==version+1
        assert collision["payload"]==request(version,changed)
        assert collision["draft"][changed[0]-1]==str(changed[1])
        assert collision["buttons"]==["放弃修改，加载最新成绩","仅暂存我的 1 项修改"]
        assert collision["after"]==after
        assert f"v{version} → v{version+1}" in collision["messages"]
    assert field["value"]==101 and field["reason"]=="分数超过 100"
    assert data["stale"]["draft"]==["59","0","59.9","60"]
    assert data["staleAgain"]["draft"]==["80.5","60","90","60"]
    assert "未录入\t80.5\t59" in data["stale"]["messages"]
    assert "0\t60\t无修改" in data["stale"]["messages"]
    assert "59.9\t59.9\t90" in data["staleAgain"]["messages"]
    merge=data["merge"]
    assert merge["payload"]==request(7,(1,59))
    assert merge["http"]==200 and merge["savedVersion"]==8 and merge["after"]==v8
    assert merge["summary"]=="本页已录 4 / 4 · 未录入 0 · 低于 60 分 2"
    assert data["mergedInputs"]==["59","60","59.9","60"]
    assert data["afterCancel"]=="90"
    assert data["discard"]==dict(after=v8,inputs=data["mergedInputs"],uiPut=4)
    assert set(data["captures"])=={"stale.png","staleAgain.png","discard.png"}
    for name,sha in data["captures"].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==sha
    print("PASS S16 / S18 invalid pair, stale readback, merge, second conflict and explicit discard")


if __name__=="__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
