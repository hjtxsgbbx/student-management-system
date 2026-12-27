"""Validate a separate instrumented run. Its timings are not acceptance samples."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import median
from zipfile import ZipFile
import json
import re
import runpy
import sys

import instrument

HERE = Path(__file__).resolve().parent
plans = runpy.run_path(str(HERE.parent / "plans/verify.py"))


def read(path):
    return json.loads(path.read_text("utf8"), object_pairs_hook=plans["unique"])


def validate(record):
    release = read(HERE.parent / "rebuild.json")
    assert record["jar"] == release["jarSha256"] == instrument.JAR
    assert record["source"] == release["sourceZipSha256"]
    assert record["mysql"] == "8.4.11 Win64" and record["fixture"] == plans["FIXTURE"]
    assert record["tools"] == {p: sha256((HERE / p).read_bytes()).hexdigest() for p in
                               ("capture.py", "instrument.py", "../matrix/capture.py", "../plans/verify.py")}
    probe = record["diagnostic"]
    assert set(probe) == {"java", "compiled", "jar"} and probe["jar"] != instrument.JAR
    assert all(re.fullmatch("[a-f0-9]{64}", value) for value in probe.values())
    dt = datetime.fromisoformat(record["end"]) - datetime.fromisoformat(record["start"])
    assert len(record["groups"]) == 4
    requests, versions, pages, summary = set(), {}, {}, []
    last_end = 0
    for group, (bad, indexed) in zip(record["groups"], [(0, False), (0, True), (10, True), (10, False)], strict=True):
        assert group["bad"] == bad and group["index"] is indexed and len(group["calls"]) == 8
        hits = 50000 - bad * 500
        ids = [i for i in range(50000) if not bad or i % 10 != 9][::-1]
        metrics = []
        for i, call in enumerate(group["calls"]):
            page = 1 if i % 2 == 0 else hits // 25
            assert call["status"] == 200 and call["page"] == page
            assert call["path"] == f"/api/academic?approvedQuery=20370914&page={page}"
            assert call["result"] == {"page": page, "size": 25, "total": hits}
            assert call["ids"] == ids[25*(page-1):25*page]
            assert all(re.fullmatch("[0-9a-f]{64}", call[k]) for k in ("public", "version", "request"))
            assert call["request"] not in requests
            requests.add(call["request"])
            assert versions.setdefault(bad, call["version"]) == call["version"]
            assert pages.setdefault((bad, page), call["public"]) == call["public"]
            assert last_end < call["start"] < call["end"] <= dt.total_seconds()*1e9
            last_end = call["end"]
            n = call["nanos"]
            assert list(n[:5]) in ([page, flag, 50000, hits, 50000] for flag in (0, 1))
            assert all(type(v) is int and v > 0 for v in n[5:])
            explain, dispatch, fetch, details, parse, version, total = n[5:]
            assert parse <= details and explain + dispatch + fetch + details + version <= total
            assert total <= call["end"] - call["start"] + 1_000_000
            if i >= 2:
                metrics.append([v / 1e6 for v in n[5:]])
        assert len(group["trees"]) == 3
        key = "shortcut" if group["calls"][-1]["nanos"][1] else "plain"
        for tree in group["trees"]:
            assert tree["sql"] == plans["SIGNATURES"][key][4]
            parent, child = tree["nodes"]
            assert parent["op"] == "sort" and parent["keys"] == ["submitted_at", "request_id"]
            assert parent["depth"] < child["depth"] and child["op"] != "sort" and not child["keys"]
            for node, evidence in zip(("sort", "input"), tree["nodes"], strict=True):
                proof = re.fullmatch(r"actual time=([0-9.eE+-]+)\.\.([0-9.eE+-]+) rows=(\d+) loops=(\d+)",
                                     evidence["timing"])
                assert proof is not None
                start, end, rows, loops = tree[node]
                assert [float(proof[1]), float(proof[2]), int(proof[3]), int(proof[4])] == tree[node]
                assert 0 <= start <= end < float("inf") and rows == 50000 and loops == 1
        summary.append([bad, int(indexed), sum(c["nanos"][1] for c in group["calls"][2:]),
                        *(round(median(col), 3) for col in zip(*metrics, strict=True)),
                        *(median(t[key][1] for t in group["trees"]) for key in ("sort", "input"))])
    assert len(requests) == 32 and len(set(versions.values())) == 2
    return summary


def check_source(source, data):
    with ZipFile(source) as z:
        code = z.read(instrument.JAVA)
    assert sha256(code).hexdigest() == instrument.SOURCE
    annotated = instrument.instrument(code.decode("utf8").replace("\r\n", "\n")).encode("utf8")
    assert sha256(annotated).hexdigest() == data["diagnostic"]["java"]


def controls(data):
    group = data["groups"][0]
    call, tree = group["calls"][2], group["trees"][0]
    n = call["nanos"]
    mutations = [(data, "jar", data["diagnostic"]["jar"]), (data["diagnostic"], "jar", data["jar"]),
                 (call, "ids", []), (call, "version", "0"*64), (call, "status", 400), (n, 4, 49999),
                 (n, 9, n[8]+1), (n, 10, 0), (n, 11, 1), (tree, "sql", ""), (tree["sort"], 2, 49999),
                 (tree["input"], 3, 2), (group, "calls", group["calls"][:-1]),
                 (tree["nodes"][0], "keys", []), (tree["nodes"][1], "depth", 0),
                 (tree["nodes"][1], "timing", "")]
    for target, key, replacement in mutations:
        old = target[key]
        try:
            target[key] = replacement
            validate(data)
        except AssertionError:
            continue
        finally:
            target[key] = old
        raise ValueError(f"Modified diagnostic field accepted {key}")
    return len(mutations)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        sys.exit("Run without -O. Optional argument is a source ZIP.")
    data = read(HERE / "observed.json")
    if len(sys.argv) == 2:
        check_source(Path(sys.argv[1]), data)
    for row in validate(data):
        print(*row)
    print("PASS diagnostic only, 32 reads, 12 independently replayed trees,", controls(data), "controls")
