"""Offline integrity, per-observation checks, and CSV recomputation (stdlib only)."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
RAW = "db97bdcc053cad82a1c007adb56ab52160900a4804ad689fa411b15315363835"
JAR = "da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380"
SQL = ("SELECT h.* FROM campus_log h WHERE h.action_name IN ('直接排课','批准补课') "
       "AND LOCATE('{q}',h.details)>0 ORDER BY h.created_at DESC,h.event_id DESC")


def fingerprint(value):
    return sha256(value.encode()).hexdigest()[:32]


def file_digests(path):
    # Allow only line-ending differences between LF and CRLF checkouts.
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return {sha256(data).hexdigest(), sha256(data.replace(b"\n", b"\r\n")).hexdigest()}


def summary(values, scale):
    assert len(values) == 24 and all(type(v) is int and v > 0 for v in values)
    p95 = sorted(values)[ceil(.95*len(values))-1]
    return f"{median(values)/scale:.3f},{p95/scale:.3f}"


def check(path):
    data = json.loads(path.read_text("utf8"))
    assert data["jarSha256"] == JAR and data["mysql"] == "8.4.11 Win64"
    source = HERE/"collect.py"
    assert data["collectorSha256"] in file_digests(source)
    assert datetime.fromisoformat(data["finished"]) > datetime.fromisoformat(data["started"])
    assert (data["warm"],data["samples"]) == (3,24)
    assert len(data["sets"]) == 2
    rows = ["logs,kind,hit,n,http_median_ms,http_p95_ms,db_median_ms,db_p95_ms,examined_min,examined_max"]
    for item,n in zip(data["sets"], (1000,50000)):
        assert item["counts"] == [n,2*n//5,2*n//5,n] and len(item["groups"]) == 4
        for index,group in enumerate(item["groups"]):
            session = index < 2
            kind = "creationSession" if session else "creationApplication"
            target = n//2+(2 if session else 3)
            hit = int(index % 2 == 0)
            q = fingerprint(("s3-" if session else "app-")+str(target+(1-hit)*70000))
            assert group["path"] == f"/api/campus/history?kind={kind}&q={q}"
            assert group["query"] == SQL.format(q=q)
            assert group["event"] == (fingerprint(f"event-{target}") if hit else None)
            assert group["statuses"] == [200]*24 and group["matches"] == group["sent"] == [hit]*24
            plan = group["plan"]
            assert q in plan and "locate(" in plan.lower() and "Table scan on h" in plan
            assert f"rows={n} loops=1" in plan.split("Table scan on h")[1]
            examined = group["examined"]
            assert examined == [n+hit]*24
            http = summary(group["httpNs"],10**6)
            db = summary(group["dbPs"],10**9)
            rows.append(f"{n},{kind},{hit},24,{http},{db},{min(examined)},{max(examined)}")
    return "\n".join(rows)+"\n"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Remove -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw",type=Path,nargs="?")
    args = parser.parse_args()
    if not args.raw:
        assert RAW in file_digests(HERE/"raw.json")
    csv = check(args.raw or HERE/"raw.json")
    if not args.raw:
        assert csv == (HERE/"summary.csv").read_text("utf8")
    print(csv,end="")
