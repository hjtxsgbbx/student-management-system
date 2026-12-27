"""Offline checks for browser captures, requiring only the Python standard library."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
PREVIOUS = "6a929f1edda173882f1e6c8337b3ddaa9f79a53058c124e8c304ac273839d9ae"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
SEED = "1921b8bbd9e888395e09c624916ac58f602a6117b7f580c43dc04305866bc068"
# action label, control, page, input sequence, expected new reads (zero means shared)
STEPS = [
    ("burst","search",1,"ccEE",1), ("shift","nextRow",2,"E",1),
    ("fail","search",1,"EE",1), ("retry","search",1,"E",1),
    ("turn","next",2,"EEE",1), ("slow","next",3,"EE",1), ("reverse","back",1,"E",1),
    ("again","next",2,"E",1), ("left","back",1,"E",1), ("right","next",3,"E",1),
    ("last","previousRow",1,"E",0), ("second","next",2,"E",1),
    ("bound","back",1,"E",1), ("fresh","search",1,"E",1), ("keyboard","input",1,"EE",0),
    ("closed","search",1,"E",1), ("reopen","search",1,"E",1), ("repeat","search",1,"E",0),
    ("editing","search",1,"E",1), ("draft","search",1,"EE",1),
]
# + issue all actions in a step, - deliver its held responses, = render, ! restore local search.
ORDER = """
+burst -burst =initial B:submit B:readback +shift -shift !changed
+fail -fail !failed +retry -retry =retried +turn -turn =second
+slow +reverse -reverse =reverse -slow =settled
+again -again =again +left +right +last -left -last =last -right =afterLate
+second -second =secondAgain +bound +fresh +keyboard -bound -fresh -keyboard =fresh
+closed !dismissed +reopen -closed +repeat -reopen -repeat =reopened
+editing -editing !edited +draft -draft !draft
""".split()


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def digest(value):
    return sha256(value.encode()).hexdigest()


def read(path):
    def unique(pairs):
        result = dict(pairs)
        assert len(result) == len(pairs)
        return result
    return json.loads(path.read_text("utf8"), object_pairs_hook=unique)


def code(value):
    assert isinstance(value,str) and re.fullmatch("[a-f0-9]{64}",value)
    return value


def check_timing(sample,counts):
    sequence = []
    for token in ORDER:
        op,label = token[0],token[1:]
        if op == "+":
            sequence.extend(("act:"+label,"held:"+label))
        elif op == "-":
            sequence.extend(["receive:"+label]*counts[label])
        elif op == "=":
            sequence.append("shown:"+label)
        elif op == "!":
            sequence.append("local:"+label)
        else:
            sequence.append(token)
    actions,stamps = zip(*sample["timeline"],strict=True)
    assert list(actions)==sequence
    assert all(type(t) is int and t>0 for t in stamps)
    assert sorted(set(stamps))==list(stamps)


def segment(order,n):
    return order[(n-1)*25:n*25]


def check_sample(folder,sample,legacy,before,after,request_ids):
    assert sample["actor"]==digest("adm_01")
    assert sample["deskWrites"]==0
    steps=sample["steps"]
    assert list(steps)==[x[0] for x in STEPS]
    prior=code(steps["burst"]["reads"][0]["version"])
    updated=code(steps["shift"]["reads"][0]["version"])
    assert prior!=updated
    counts={}
    observed=[]
    for action,target,n,keys,shared in STEPS:
        step=steps[action]
        assert (step["control"],step["page"])==(target,n)
        assert step["actions"]==["Enter" if key=="E" else "click" for key in keys]
        count=counts[action]=len(keys) if legacy else shared
        assert len(step["reads"])==count
        observed.extend([["GET",n]]*count)
        records=before if action=="burst" else after
        version=prior if action=="burst" else updated
        for row in step["reads"]:
            key=code(row["request"])
            assert key not in request_ids
            request_ids.add(key)
            assert row==dict(http=200,request=key,delivered=503 if action=="fail" else 200,
                             total=len(records),ids=segment(records,n),version=version)
    assert sample["queries"]==observed
    check_timing(sample,counts)

    expected={}
    for name,n in [("initial",1),("retried",1),("second",2),("reverse",1),("settled",1),
                   ("again",2),("last",1),("afterLate",1),("secondAgain",2),("fresh",1),("reopened",1)]:
        records=before if name=="initial" else after
        focus="last" if name in {"last","afterLate"} else "first"
        status=f"全部匹配 {len(records)} 条 · 第 {n} / 21 页 · Esc 返回申请第 1 页"
        expected[name]=dict(page=n,focus=focus,ids=segment(records,n),status=status)
    for name,notice in {
        "changed":"补课结果已变化，已返回本页。请点“查全部”重新查询。",
        "failed":"查全部失败，已返回本页。请重试。",
        "dismissed":"已返回申请第 1 页，回车定位本页",
        "edited":"日期无效，请输入八位数字或 YYYY-MM-DD",
        "draft":"本页匹配 23 条",
    }.items():
        text="草稿已修改，等待核实" if name=="draft" else "先核对其他年级的安排"
        expected[name]=dict(status=notice,draft=digest(text),focus="draft" if name=="draft" else "input",
                            query="20970229" if name=="edited" else "JAVA2026A")
    actual=sample["views"]
    assert actual==expected
    assert actual["initial"]["ids"][-1]==steps["shift"]["reads"][0]["ids"][0]==digest(f"{478:032d}")
    assert actual["retried"]["ids"]+actual["second"]["ids"]==after[:50]
    names={f"{sample['width']}-{kind}.png" for kind in ("pending","changed","failed","second","settled","last")}
    assert set(sample["screens"])==names
    for name in names:
        file=folder/name
        assert file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") and sha(file)==sample["screens"][name]
    return prior,updated


def verify(data,folder,expected,legacy):
    assert data["jar"]==code(expected)
    assert data["script"]==sha(HERE/"collect.py")
    assert data["fixture"]==FIXTURE and data["seed"]==SEED
    assert data["store"]=="H2" and data["engine"]=="msedge" and data["pageErrors"]==0
    assert re.fullmatch(r"\d+(?:\.\d+){3}",data["browser"])
    assert datetime.fromisoformat(data["utc"]).tzinfo
    outcome=data["outcome"]
    assert outcome["by"]==digest("adm_31")!=digest("adm_01")
    assert outcome["after"]=="APPROVED" and outcome["draftStatus"]=="OFFICE"
    assert outcome["http"]==200 and outcome["day"]==["2037-09-15"]
    before=[code(outcome["original"])]+[digest(f"{n:032d}") for n in range(501,0,-1)]
    after=[code(outcome["incoming"])]+before
    assert len(set(after))==503
    ids={code(outcome["request"])}
    assert [s["width"] for s in data["samples"]]==[320,1280]
    versions={check_sample(folder,s,legacy,before,after,ids) for s in data["samples"]}
    assert len(versions)==1
    return len(ids)-1


def reject_changes(data,folder,jar):
    duplicate=data["samples"][0]["steps"]["burst"]["reads"]*2
    changes=[
        (("outcome","by"),digest("adm_01")), (("outcome","draftStatus"),"APPROVED"),
        (("samples",0,"steps","burst","reads"),duplicate),
        (("samples",1,"steps","turn","actions"),["Enter"]),
        (("samples",0,"steps","fail","reads",0,"delivered"),200),
        (("samples",0,"steps","retry","reads"),[]),
        (("samples",0,"steps","last","reads"),duplicate[:1]),
        (("samples",0,"steps","fresh","reads"),[]),
        (("samples",0,"steps","reopen","reads"),[]),
        (("samples",0,"steps","shift","reads",0,"version"),data["samples"][0]["steps"]["burst"]["reads"][0]["version"]),
        (("samples",1,"queries",0,1),2), (("samples",0,"views","settled","page"),3),
        (("samples",1,"views","afterLate","focus"),"first"),
        (("samples",0,"views","changed","status"),""),
        (("samples",0,"views","second","ids",0),digest("wrong")),
        (("samples",1,"views","draft","focus"),"input"),
        (("samples",0,"views","draft","draft"),digest("lost")),
        (("samples",1,"views","edited","query"),"JAVA2026A"),
        (("samples",1,"timeline",-1,1),1), (("samples",0,"timeline",-2,0),"receive:other"),
        (("samples",1,"deskWrites"),1),
        (("samples",0,"screens","320-last.png"),digest("different")),
    ]
    for path,value in changes:
        copy=deepcopy(data)
        item=copy
        for k in path[:-1]:
            item=item[k]
        assert item[path[-1]]!=value
        item[path[-1]]=value
        try:
            verify(copy,folder,jar,False)
        except AssertionError:
            continue
        raise AssertionError(path)
    return len(changes)


if __name__=="__main__":
    if not __debug__ or len(sys.argv) not in (1,4):
        raise SystemExit("Remove -O. Optional arguments: BEFORE_DIR AFTER_DIR CURRENT_JAR")
    if len(sys.argv)==4:
        before,after,current=map(Path,sys.argv[1:])
        expected=sha(current)
    else:
        before,after=HERE/"before",HERE/"after"
        expected=read(HERE.parent/"rebuild.json")["jarSha256"]
    assert expected!=PREVIOUS
    prior,latest=read(before/"evidence.json"),read(after/"evidence.json")
    original=verify(prior,before,PREVIOUS,True)
    revised=verify(latest,after,expected,False)
    assert prior["browser"]==latest["browser"]
    for k in ("original","incoming","request"):
        assert prior["outcome"][k]!=latest["outcome"][k]
    negatives=reject_changes(latest,after,expected)
    print(f"PASS 502 to 503 approvals, 2 builds x 2 widths, {original} to {revised} reads, 24 screenshots, {negatives} negatives")
