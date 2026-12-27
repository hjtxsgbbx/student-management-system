"""Offline checker of full statement signatures, paired pages and DB counters."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from textwrap import dedent

HERE = Path(__file__).resolve().parent
JAR = "b7a113f4f064ee42c18852d8d103df43f36d16818e1cfd8f712c6b717987ca86"
SCHEMA = "b6f0823953e270e9a11dd417dc84bd98872e52633f9fdd89faaa9efb76253dff"
FIXTURE = "b06f13f79cc093cb0a81699c0f7e8a9fd4a133685703db421732bdbfd5f9e9e2"
INPUTS = "5e5facfb26618a1150e88aa530796f504ade33965b180c8253148501cd20af8e"
INDEX = ["idx_approval_day", "BTREE", "YES", "1", "1", "1"]
# Predictions derived from the Java query builder before running MySQL.
# Each signature has the byte length, plain predicate position, shortcut position,
# ORDER BY position, full SHA-256, and SHA-256 after simulated 1024-byte truncation.
TRUNCATED = "b3bb9056eb7b171543808cc4f960b2c12735f4044f8222252f02c28714486c50"
SIGNATURES = {
    "plan": (2703, 1261, 0, 2657, "6727dd23b0a5c58bcd148397b89d8fad77ce60365b4313066feb1bbecd278f2f",
             "7c82e6f39dbbea05167b5079a8197bd7debf29db12b04516dfbcf426bd73f746"),
    "plain": (2676, 1234, 0, 2630, "6f3e499210ef0c7966df47e6e0d899150139bb52f3ecc54c4e846cd1fa318a43", TRUNCATED),
    "shortcut": (2775, 0, 1234, 2729, "9f08717a269b0fd849bd96fabe0209cd82b2e42aafe548a9062a9da5a2920a3b", TRUNCATED),
}
# SQL_TEXT does not include the Java text block's terminal newline.
SERVER_DIGEST = {
    "plan": "0bcde0ad4fede7fc0d53b21732b0fe47f485b5e6caec042e248950d0f3c687de",
    "plain": "2f32f876b48cd022f19ab3712f4f7c21b721c7c09340c186edaef1286679abe7",
    "shortcut": "bcecb52a7f2e7bff2a5ded6d6670ed89a8efffdba3956b101c38d785266c9cd6",
}


def source_check(backend):
    # Derive both candidate signatures from public text blocks and this fixture's
    # date keys. No runtime SQL, credentials or database rows enter the calculation.
    source = (backend / "src/main/java/com/example/sms/schedule/AcademicRequests.java").read_text("utf8")
    section = source.split("private static final String APPROVAL_DAY_KEY")[1].split("// The selected labels")[0]
    key, fields, join, template = [dedent(t) for t in re.findall(r'"""\n(.*?)"""', section, re.S)]
    day = date(2037, 9, 14)
    weeks = int(re.search(r"MAX_WEEKS=(\d+);", source).group(1))
    args = ["?", "D" + str(day)] + ["W" + str(day - timedelta(weeks=i)) for i in range(weeks)]
    params = ",".join("'" + k + "'" for k in args)
    plain = template % (fields, join, "AND " + key + " IN (" + params + ")")
    condition = section.split("if (prefilter) dayFilter=")[1].split(";")[0]
    parts = re.findall('"([^"]*)"', condition)
    assert len(parts) == 4
    shortcut = template % (fields, join, parts[0].replace("?", f"'{day}'") + parts[1] + key + parts[2] + params + parts[3])
    for name, text in (("plain", plain), ("shortcut", shortcut), ("plan", "EXPLAIN FORMAT=TRADITIONAL " + plain)):
        raw = text.encode("ascii")
        signature = (len(raw), raw.find(b"AND CAST(CASE") + 1, raw.find(b"AND CASE WHEN LOCATE(CAST(") + 1,
                     raw.find(b"ORDER BY r.submitted_at DESC,r.request_id DESC") + 1,
                     sha256(raw).hexdigest(), sha256(raw[:1021] + b"...").hexdigest())
        assert signature == SIGNATURES[name], name
        assert raw.endswith(b"\n") and sha256(raw[:-1]).hexdigest() == SERVER_DIGEST[name]
    return {"plain": plain, "shortcut": shortcut}


def valid_hash(value):
    return bool(re.fullmatch("[a-f0-9]{64}", value))


def event(row, branch, seen, candidates, sparse_index):
    assert row["op"] == ("EXPLAIN" if branch == "plan" else "SELECT")
    numeric = ("thread", "id", "error", "sent", "examined", "sort", "scan", "range", "noIndex",
               "bytes", "plainAt", "shortcutAt", "orderAt")
    assert all(type(row[key]) is int and row[key] >= 0 for key in numeric)
    identity = row["thread"], row["id"]
    assert min(identity) > 0 and identity not in seen and row["error"] == 0
    seen.add(identity)
    signature = tuple(row[field] for field in
                      ("bytes", "plainAt", "shortcutAt", "orderAt", "sha256", "truncatedSha256"))
    length, plain_at, shortcut_at, order_at, _, prefix = SIGNATURES[branch]
    assert signature == (length - 1, plain_at, shortcut_at, order_at, SERVER_DIGEST[branch], prefix), branch
    assert row["bytes"] < 8192 and row["orderAt"] + 45 == row["bytes"]
    if branch == "plan":
        assert row["sent"] == 4 and not any(row[k] for k in ("examined", "sort", "scan", "range"))
        assert row["noIndex"] in (0, 1)
        return
    assert row["sort"] == row["sent"] == candidates
    metrics = (row["examined"], row["scan"], row["range"], row["noIndex"])
    if sparse_index:
        assert metrics == (4 * candidates, 0, 1, 0)
    else:
        assert metrics in ((50000 + 3 * candidates, 0, 0, 0), (50005 + 2 * candidates, 0, 0, 1))


def verify(data):
    assert data["mysql"] == "8.4.11 Win64" and data["settings"] == [8192, 128, 0, 0]
    assert data["jar"] == JAR and data["schema"] == SCHEMA and data["fixture"] == FIXTURE
    assert data["script"] == sha256((HERE / "capture.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert sha256(json.dumps(data["inputs"], sort_keys=True).encode()).hexdigest() == INPUTS
    assert datetime.fromisoformat(data["start"]) < datetime.fromisoformat(data["end"])
    seen, requests, fixtures, versions = set(), set(), set(), set()
    outputs = []
    for group, (hits, damaged) in zip(data["groups"], ((31, 0), (50000, 0), (45000, 10)), strict=True):
        assert group["hits"] == hits and group["damagedPct"] == damaged
        broken = damaged * 500
        fixture = group["fixture"]
        assert fixture[:-1] == [50000, 50000, 2, 50000, broken, hits, 50000 - broken, 2, 3200000]
        assert valid_hash(fixture[-1]) and fixture[-1] not in fixtures
        fixtures.add(fixture[-1])
        expected_ids = [n for n in range(50000) if not damaged or n % 10 != 9][:hits][::-1]
        last = (hits + 24) // 25
        states, pages = {}, {}
        for arm, indexed in zip(group["arms"], (True, False), strict=True):
            sparse_index = indexed and hits == 31
            assert arm["index"] == (INDEX if indexed else []) and arm["restored"] == fixture[-1]
            start, end = arm["fetches"]
            for counters in (start, end):
                assert len(counters) == 6 and all(type(n) is int and n >= 0 for n in counters)
                assert sum(counters[:4]) == counters[4]
            delta = [b - a for a, b in zip(start, end)]
            # Observed on this fixture. The alternate join counters include a single
            # extra table fetch. The change probe lies outside the two-call bracket.
            other = 100000 + sum(c["events"][1]["noIndex"] for c in arm["calls"][:2])
            assert delta == ([0, 168, 0, 0, 168, 0] if sparse_index else [0, 0, 0, other, other, 0])
            for call, (page, changed) in zip(arm["calls"], ((1, False), (last, False), (1, True)), strict=True):
                assert call["status"] == 200 and call["page"] == page and call["changed"] is changed
                assert call["path"] == f"/api/academic?approvedQuery=20370914&page={page}"
                assert call["result"] == dict(page=page, size=25, total=hits)
                assert call["ids"] == expected_ids[25 * (page - 1):25 * page]
                assert all(type(n) is int for n in call["ids"])
                assert all(valid_hash(call[k]) for k in ("request", "version", "public"))
                assert call["request"] not in requests
                requests.add(call["request"])
                assert states.setdefault(changed, call["version"]) == call["version"]
                assert pages.setdefault(page, call["public"]) == call["public"]
                plan, select = call["events"]
                assert plan["thread"] == select["thread"] and plan["id"] < select["id"]
                assert plan["noIndex"] == select["noIndex"]
                event(plan, "plan", seen, hits + broken, sparse_index)
                event(select, "plain" if sparse_index else "shortcut", seen, hits + broken, sparse_index)
            outputs.append((hits, indexed, sum(c["events"][1]["shortcutAt"] > 0 for c in arm["calls"])))
        assert len(set(states.values())) == len(set(pages.values())) == 2
        versions.update(states.values())
    assert (len(seen), len(requests), len(versions)) == (36, 18, 6)
    return outputs


def controls(data):
    first, second = data["groups"][0]["arms"]
    call = first["calls"][0]
    checks = [
        (data, "settings", [1024, 128, 0, 0]),
        (call["events"][1], "bytes", 1024),
        (call["events"][1], "sha256", TRUNCATED),
        (call["events"][1], "shortcutAt", 1234),
        (call["events"][1], "orderAt", 0),
        (call["events"][0], "thread", 0),
        (second["calls"][1]["events"][1], "shortcutAt", 0),
        (call, "ids", call["ids"][::-1]),
        (second["calls"][0], "public", "0" * 64),
        (first["calls"][2], "version", call["version"]),
        (first, "fetches", [first["fetches"][0]] * 2),
        (first, "index", []),
        (data["groups"][2]["arms"][0]["calls"][0]["events"][1], "noIndex", 2),
    ]
    for obj, key, wrong in checks:
        old = obj[key]
        try:
            obj[key] = wrong
            verify(data)
        except (AssertionError, ValueError):
            continue
        finally:
            obj[key] = old
        raise ValueError(f"Alteration accepted at {key}")
    return len(checks)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field")
    return obj


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("Use python -B -X utf8 verify.py [observed.json] without -O")
    record = Path(sys.argv[1]) if len(sys.argv) == 2 else HERE / "observed.json"
    data = json.loads(record.read_text("utf8"), object_pairs_hook=unique)
    rebuild = HERE.parent / "rebuild.json"
    if rebuild.exists():
        assert json.loads(rebuild.read_text("utf8"), object_pairs_hook=unique)["jarSha256"] == JAR
    if (Path.cwd() / "src/main/java/com/example/sms/schedule/AcademicRequests.java").exists():
        source_check(Path.cwd())
        print("Matched three source signatures")
    for n, indexed, fast in verify(data):
        print("hits", n, "indexed", indexed, "literal shortcut", fast, "/3")
    print("PASS R34 plans | 18 requests | 36 statements |", controls(data), "rejected mutations")
