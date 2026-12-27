"""Recompute every paired observation and nearest-rank p95 from the frozen experiment."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "第十九轮"))
from strict_build import read


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def key(value):
    return sha256(value.encode()).hexdigest()[:32]


def p95(values, scale):
    return f"{sorted(values)[(len(values)*95+99)//100-1]/scale:.3f}"


def check(data):
    old = read(HERE.parents[1]/"第二十八轮/rebuild.json")
    new = read(HERE.parent/"rebuild.json")
    change = read(HERE.parent/"changes.json")
    assert data["old"] == old["jarSha256"] and data["current"] == new["jarSha256"] != data["old"]
    assert data["source"] == old["sourceZipSha256"] and data["collector"] == digest(HERE/"collect.py")
    migration = "backend/src/main/resources/db/migration/V13__schedule_log_refs.sql"
    assert data["migration"] == change["files"][migration]["after"]
    assert datetime.fromisoformat(data["started"]) < datetime.fromisoformat(data["finished"])
    assert data["mysql"] == "8.4.11 Win64" and (data["warm"], data["samples"]) == (3, 24)
    assert [b["size"] for b in data["batches"]] == [1000, 50000]
    summary = ["日志量,字段,命中,旧HTTP_P95_ms,新HTTP_P95_ms,旧SQL_P95_ms,新SQL_P95_ms,旧检查行数,新检查行数"]
    for batch in data["batches"]:
        n = batch["size"]
        assert type(batch["migrationNs"]) is int and batch["migrationNs"] > 0
        assert batch["refs"] == {"A": 2*n//5, "S": 12*n//5}
        for stage in ("before", "after"):
            assert batch[stage]["counts"] == [n, 2*n//5, 2*n//5, n]
            assert len(batch[stage]["groups"]) == 4
        for i, (before, after) in enumerate(zip(batch["before"]["groups"], batch["after"]["groups"], strict=True)):
            kind, code, prefix, idx = (("creationSession","S","s3",n//2+2) if i < 2 else
                                       ("creationApplication","A","app",n//2+3))
            hit = 1-i%2
            q = key(f"{prefix}-{idx if hit else 70000+idx}")
            for indexed, g in enumerate((before, after)):
                path = f"/api/campus/history?kind={kind}&q={q}"
                assert g["path"] == path and g["event"] == (key(f"event-{idx}") if hit else None)
                order = " ORDER BY h.created_at DESC,h.event_id DESC"
                actions = "h.action_name IN ('直接排课','批准补课')"
                if indexed:
                    sql = ("SELECT h.* FROM schedule_log_ref r JOIN campus_log h ON h.event_id=r.event_id"
                           f" WHERE r.ref_kind='{code}' AND r.ref_id='{q}' AND " + actions + order)
                    assert f"index lookup on r using PRIMARY (ref_kind='{code}', ref_id='{q}')" in g["plan"]
                    assert "index lookup on h using PRIMARY (event_id=r.event_id)" in g["plan"]
                    assert not re.search(r"(?:Table|Index) scan", g["plan"], re.I)
                else:
                    sql = "SELECT h.* FROM campus_log h WHERE " + actions + f" AND LOCATE('{q}',h.details)>0" + order
                    assert "Table scan on h" in g["plan"] and f"rows={n} loops=1" in g["plan"]
                assert g["query"] == sql and g["statuses"] == [200]*24
                assert g["sent"] == g["matches"] == [hit]*24
                assert g["examined"] == [3*hit if indexed else n+hit]*24
                for field in ["dbPs", "httpNs"]:
                    assert len(g[field]) == 24 and all(type(t) is int and t>0 for t in g[field])
                timestamp = datetime(2026,9,1,8,tzinfo=timezone(timedelta(hours=8))) + timedelta(minutes=idx)
                row = dict(requestId=key(f"event-{idx}"), sessionType="CLASS", createdAt=timestamp.isoformat(),
                           actor="TEACHER · 测试教师" if code=="S" else "ADMIN · 测试教务",
                           action="直接排课" if code=="S" else "批准补课",
                           sessionIds=[key(f"s{t}-{idx}") for t in (1,2,3)],
                           applicationId=None if code=="S" else key(f"app-{idx}"))
                expected = json.dumps([row] if hit else [], ensure_ascii=False, sort_keys=True)
                assert g["answers"] == [sha256(expected.encode()).hexdigest()]*24
                assert re.fullmatch("[a-f0-9]{64}",g["answers"][0])
                assert (g["answers"][0] == sha256(b"[]").hexdigest()) == (not hit)
            assert before["answers"] == after["answers"]
            row = [str(n), "课次" if code=="S" else "申请", "是" if hit else "否"]
            for metric, scale in (("httpNs",1e6),("dbPs",1e9)):
                row.extend(p95(g[metric],scale) for g in (before,after))
            row.extend(str(g["examined"][0]) for g in (before,after))
            summary.append(",".join(row))
    return "\n".join(summary)+"\n"


def negative(data):
    group = ("batches",1,"after","groups",0)
    cases = [
        (("current",),data["old"]), (("batches",0,"refs","S"),2399),
        (group+("plan",),"Table scan on h"), (group+("examined",3),50001),
        (group+("httpNs",4),0), (group+("statuses",5),403), (group+("matches",6),0),
        (group+("answers",),["0"*64]*24), (group+("query",),"SELECT 1"),
        (group+("path",),"/api/campus/history"), (group+("dbPs",),[1]*23),
        (("batches",0,"before","groups",1,"sent",0),1),
    ]
    for path, value in cases:
        work = deepcopy(data)
        item = work
        for k in path[:-1]:
            item = item[k]
        assert item[path[-1]] != value
        item[path[-1]] = value
        try:
            check(work)
        except AssertionError:
            continue
        raise AssertionError(path)
    work = deepcopy(data)
    for phase in ("before", "after"):
        work["batches"][1][phase]["groups"][0]["answers"] = ["0"*64]*24
    try:
        check(work)
    except AssertionError:
        return len(cases)+1
    raise AssertionError("Matching invented answers")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    raw = read(HERE/"raw.json")
    report = check(raw)
    assert report == (HERE/"comparison.csv").read_text("utf-8-sig")
    print(report, end="")
    print("PASS 192 pairs, 16 plans,", negative(raw), "negative checks")
