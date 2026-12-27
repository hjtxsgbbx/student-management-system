"""Offline checks for two independent score-editor recordings. Standard library only."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
JAR = "6a929f1edda173882f1e6c8337b3ddaa9f79a53058c124e8c304ac273839d9ae"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def label(value):
    return "未录入" if value is None else str(value)


def refresh(result, before, after, v, draft, folder, width, tag):
    rows = [[label(old), label(new)] for old, new in zip(before,after,strict=True)]
    differences = [pair for pair in rows if pair[0]!=pair[1]]
    assert len(rows)==51 and len(differences)==1
    assert result["traffic"]==["GET"]
    assert result["shot"]==digest(folder/f"{width}-{tag}.png")
    title = result["first"]["title"]
    assert re.fullmatch(rf"全班只读 · v{v} · \d{{2}}:\d{{2}}:\d{{2}} 读取",title)
    for section, name, scores, page in [
        ("first",tag,rows[:50],"第 1 / 2 页 · 共 51 人"),
        ("last","last",rows[50:],"第 2 / 2 页 · 共 51 人"),
        ("changed","filtered",differences,"第 1 / 1 页 · 共 1 人"),
    ]:
        assert result[section] == dict(label=name,rows=scores,header=["学生",f"冲突 v{v-1}",f"读取 v{v}"],
                                       title=title,page=page,draft=draft)


def check(data, folder, width):
    assert data["jar"]==JAR and data["fixture"]==FIXTURE
    assert data["script"]==digest(HERE/"collect.py")
    assert data["width"]==width and data["pageErrors"]==0
    assert data["browser"] and datetime.fromisoformat(data["utc"]).tzinfo is not None
    states = {6:[None,0,59.9,60]+[72]*46+[99.5]}
    for version, row, value, tag in [(7,2,97,"a1"),(8,2,76,"a2"),(9,1,79.5,"b2"),
                                    (10,1,63,"peerSame"),(11,51,87.5,"peerLast"),(12,1,83,"confirmed")]:
        values = states[version-1].copy()
        values[row-1] = value
        states[version] = values
        expected = dict(status=200, v=version-1, current=version, row=row, value=value)
        if tag=="confirmed":
            # The optional GET belongs to the automatic readback after an accepted write.
            assert data[tag]["traffic"] in (["PUT"],["PUT","GET"])
            expected["traffic"]=data[tag]["traffic"]
        else:
            expected["changed"]=1
        assert data[tag]==expected
    for key,v in [("start",6),("afterFirstRejection",7),("beforeView",8),("afterRead",8),
                  ("afterRetry",9),("afterConfirm",12),("afterIllegal",12)]:
        assert data[key]==dict(version=v,values=states[v],recorded=50 if v<9 else 51)
    assert data["first"]==data["second"]==dict(version=6,page=1,size=50,total=51,values=states[6][:50])
    for key,v,value in [("b1",7,79.5),("conflictSame",10,83)]:
        assert data[key]==dict(status=409,v=v-1,row=1,value=value,current=v,error="STALE_VERSION",
                               rejected=True,received=v-1,latest=states[v],draft=str(value))
    assert data["view1"]==dict(label="冲突时的服务器快照 v7 · 本页 50 人 · 只读",
                               values=[label(s) for s in states[7][:50]],editable=0,requests=[],draft="79.5")
    refresh(data["refresh8"],states[7],states[8],8,"79.5",folder,width,"fresh")
    refresh(data["refresh11"],states[10],states[11],11,"83",folder,width,"same")
    assert data["cancel"]==dict(traffic=[],draft="83",warned=True,state=dict(version=11,values=states[11],recorded=51))
    assert data["illegal"]==dict(status=400,submitted=[66,101],error="INVALID_SCORE",partial=False,row=2,identified=True)
    assert data["reloaded"]==["83","76"] and data["page2"]=="87.5"


def verify_mixed(data):
    assert data["jar"]==JAR and data["fixture"]==FIXTURE
    assert data["script"]==digest(HERE/"mixed.py") and data["helper"]==digest(HERE/"collect.py")
    assert data["browser"] and datetime.fromisoformat(data["utc"]).tzinfo is not None
    initial=[None,0,59.9,60]+[72]*96+[99.5]
    v7=[None,97]+initial[2:]
    assert data["initial"]==dict(version=6,page=1,size=50,total=101,values=initial[:50])
    assert data["conflict"]==dict(status=409,v=6,row=1,value=79.5,current=7,error="STALE_VERSION",
                                  rejected=True,received=6,latest=v7,draft="79.5")
    assert data["events"]==[["peer",6,7,2,97],["preview",200,1,7,101,100,97],
                            ["peer",7,8,101,87.5],["preview",200,2,8,101,1,87.5],
                            ["preview",200,1,8,101,100,97],["preview",200,2,8,101,1,87.5]]
    assert data["interrupted"]==dict(status="未能读取同一版本的全班成绩。原快照和输入已保留，请重试。",
                                      reads=2,visible=False,draft="79.5")
    assert data["saved1"]==v7[:100] and data["saved2"]==[87.5]
    assert data["reads"]==4 and data["writes"]==[] and data["draft"]=="79.5"
    assert data["pages"]==[50,50,1] and data["last"]==data["changes"]==["99.5","87.5"]


def main(root):
    mixed=json.loads((root/"mixed.json").read_text("utf8"))
    verify_mixed(mixed)
    for key, replacement in [("pages",[50,50]),("writes",["PUT"]),("draft",""),("changes",["99.5","99.5"]),
                             ("events",mixed["events"][:4]),("interrupted",dict(mixed["interrupted"],visible=True))]:
        try:
            verify_mixed({**mixed,key:replacement})
        except AssertionError:
            continue
        raise AssertionError(key)
    print("PASS 101 students, reject mixed v7 and v8, four reads, no automatic writes, 6 negative cases")
    examples = [
        (("cancel","traffic"),["PUT"]), (("cancel","warned"),False), (("cancel","draft"),""),
        (("cancel","state","values",0),83), (("confirmed","v"),10), (("confirmed","traffic"),["PUT","PUT"]),
        (("refresh8","traffic"),["GET","PUT"]), (("refresh8","first","rows",1,1),"97"),
        (("refresh11","last","rows",0,1),"99.5"), (("refresh11","changed","rows"),[]),
        (("conflictSame","status"),200), (("afterIllegal","values",0),66), (("illegal","partial"),True),
        (("afterConfirm","values",50),99.5), (("pageErrors",),1),
    ]
    for width in (320,1280):
        folder = root/f"w{width}"
        data=json.loads((folder/"observed.json").read_text("utf8"))
        check(data,folder,width)
        for path,value in examples:
            broken=deepcopy(data)
            target=broken
            for k in path[:-1]:
                target=target[k]
            assert target[path[-1]]!=value
            target[path[-1]]=value
            try:
                check(broken,folder,width)
            except AssertionError:
                continue
            raise AssertionError(path)
    print("PASS 2 widths, 51 rows, v6-v12, refresh, cancel, confirmed write, invalid batch,",2*len(examples),"negative cases")


if __name__=="__main__":
    if not __debug__ or len(sys.argv)>2:
        raise SystemExit("Use Python 3.12 without -O, optionally pass a recording directory")
    main(Path(sys.argv[1]) if len(sys.argv)==2 else HERE)
