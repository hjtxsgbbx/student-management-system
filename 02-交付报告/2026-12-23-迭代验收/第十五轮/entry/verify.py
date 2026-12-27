"""Check evidence integrity and task observations. No score is assigned."""
import hashlib
import json
import sys
from pathlib import Path

root=Path(__file__).resolve().parent
d=json.loads((root/"results.json").read_text("utf8"))
if not __debug__:
    raise RuntimeError("Use Python without -O")
def check(item):
    name=item["file"]
    assert name==Path(name).name and name.endswith(".png")
    raw=(root/name).read_bytes()
    assert raw.startswith(b"\x89PNG") and hashlib.sha256(raw).hexdigest()==item["sha256"]
if len(sys.argv)>1:
    assert hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()==d["jar"]
fixture = Path("src/test/resources/verification/teaching-fixture.sql")
assert d["fixture"] == "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
if fixture.is_file():
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == d["fixture"]
else:
    print("Offline check: comparing fixture fingerprint only")

f=d["recovery"]
check(f["evidence"])
assert [v["focus"] for v in f["empty"]]==["loginName","password"]
assert all(v["submissions"]==0 and v["error"] for v in f["empty"])
assert f["status"]==401 and f["error"]=="BAD_CREDENTIALS" and f["submissions"]==1
assert f["retained"] and f["cleared"] and f["focus"]=="password"
assert len(d["cases"])==4
assert {(r["width"],r["role"]) for r in d["cases"]}=={(w,t) for w in [1440,320] for t in ["TEACHER","STUDENT"]}
for r in d["cases"]:
    assert r["overflow"]==0 and r["busy"] and r["requests"].count("/api/auth/login")==1
    if r["role"]=="TEACHER":
        check(r["rail"])
        assert r["courseCount"]==4 and r["directoryRows"]>0
        targets={"courses":"/teacher/courses","classes":"/teacher/classes"}
    else:
        check(r["table"])
        assert r["classMatched"] and r["classLocation"]["first"]
        assert len(r["rows"])==r["expectedRows"]==4
        assert all(row["matched"] and row["reachable"] for row in r["rows"])
        print(r["width"],"grade statuses in viewport",sum(row["position"]["first"] for row in r["rows"]))
        targets={"grades":"/student/grades"}
    for key,target in targets.items():
        e=r[key]
        assert e["start"]==r["landing"] and e["clicks"]==1 and e["before"]["first"] and e["end"]==target
print("Evidence verified. Attachment III differences must be evaluated separately.")
