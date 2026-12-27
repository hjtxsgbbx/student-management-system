"""Check telemetry and first/last page IDs against deterministic synthetic data."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]/"第二十九轮"
SQL_NEW = "e0c7a51fb00180315dd74278b979b2ce0e1a1d384915c1a7cfc9ee603711c1fb"
SQL_OLD = "b2f8172eea683bb4bd42df1fc9f88f53d41cde6aadc4ee6c94469f7860bfd941"


def read(path):
    return json.loads(path.read_text("utf8"))


def check_both(data):
    lines=["申请数,版本,正式次数,主查询次数每请求,检查行数每请求,排序行数每请求,HTTP_P50_ms,HTTP_P95_ms,主查询累计_P95_ms"]
    scripts=read(HERE.parent/"sql.json")
    assert scripts==read(BASE/"sql.json")
    for stage, root in [("before",BASE),("after",HERE.parent)]:
        current=stage=="after"
        run=data[stage]
        assert run["jar"]==read(root/"rebuild.json")["jarSha256"]
        assert run["collector"]==sha256((HERE/"collect.py").read_bytes()).hexdigest()
        assert run["mysql"]=="8.4.11 Win64" and run["samples"]==20 and run["warm"]==2
        assert datetime.fromisoformat(run["started"])<datetime.fromisoformat(run["finished"])
        assert run["sql"]=={"01-schema.sql":scripts["01-schema.sql"],"03-indexes-mysql.sql":scripts["03-indexes-mysql.sql"],
                            "shifted.sql":"b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"}
        assert [g["size"] for g in run["groups"]]==[1000,50000]
        versions=set()
        for group in run["groups"]:
            size=group["size"]
            assert len(group["attempts"])==20 and len(group["warmups"])==2
            http,sql=[],[]
            controls=group["warmups"]+group["attempts"]
            signatures=[row[0] for row in controls[0]["select"]]
            assert len(set(signatures))==len(signatures)==(1 if current else size//500+1)
            assert signatures[0]==(SQL_NEW if current else SQL_OLD)
            version=controls[0]["version"]
            if current:
                assert re.fullmatch("[0-9a-f]{64}",version) and version not in versions
                versions.add(version)
            else:
                assert version is None
            for i,item in enumerate(controls):
                page=1 if i%2==0 else size//25
                assert item["path"]==f"/api/academic?approvedQuery=java2026a&page={page}"
                high=size-1-(page-1)*25
                assert item["ids"]==list(range(high,high-25,-1))
                assert item["status"]==200 and item["version"]==version
                assert type(item["ns"]) is int and item["ns"]>0
                observations=item["select"]
                assert [r[0] for r in observations]==signatures
                for batch,(signature,ps,examined,sent,ordered) in enumerate(observations):
                    assert re.fullmatch("[a-f0-9]{64}",signature)
                    assert all(type(x) is int and x>=0 for x in [ps,examined,sent,ordered]) and ps>0
                    if current:
                        assert (examined,sent,ordered)==(4*size,size,size)
                    else:
                        remaining=size-batch*500
                        assert sent==min(remaining,500) and examined==size+3*sent and ordered==remaining
                if i>=2:
                    http.append(item["ns"])
                    sql.append(sum(r[1] for r in observations))
            reads=sum(r[2] for r in observations)
            sorted_rows=sum(r[4] for r in observations)
            name="R30" if current else "R29"
            lines.append(f"{size},{name},20,{len(observations)},{reads},{sorted_rows},"+
                         f"{sorted(http)[9]/1e6:.3f},{sorted(http)[18]/1e6:.3f},{sorted(sql)[18]/1e9:.3f}")
    return "\n".join([lines[0],lines[1],lines[3],lines[2],lines[4]])+"\n"


def negatives(raw):
    tests=[
        (("before","groups",1,"attempts",0,"select",0,2),0),
        (("after","groups",1,"attempts",1,"select",0,3),49999),
        (("after","groups",1,"attempts",2,"select",0,4),0),
        (("after","groups",0,"attempts",1,"ns"),0),
        (("before","groups",0,"attempts",1,"ids",24),1),
        (("after","groups",1,"attempts",0,"version"),"a"*64),
        (("before","groups",1,"attempts",0,"status"),500),
        (("after","groups",0,"warmups"),[]),
        (("after","groups",1,"attempts",2,"select"),[]),
        (("after","groups",0,"attempts",2,"select",0,1),0),
        (("after","jar"),raw["before"]["jar"]),
    ]
    for path,value in tests:
        sample=deepcopy(raw)
        node=sample
        for part in path[:-1]:
            node=node[part]
        assert node[path[-1]]!=value
        node[path[-1]]=value
        try:
            check_both(sample)
        except AssertionError:
            continue
        raise AssertionError(path)
    return len(tests)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    data={name:read(HERE/(name+".json")) for name in ("before","after")}
    result=check_both(data)
    assert result==(HERE/"comparison.csv").read_text("utf-8-sig")
    print(result,end="")
    print("PASS 80 searches plus 8 warmups,",negatives(data),"altered inputs rejected")
