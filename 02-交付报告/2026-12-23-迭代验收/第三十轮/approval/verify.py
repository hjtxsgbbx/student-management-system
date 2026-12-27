"""Check two captures without the database, browser, or backend test helpers."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
LEGACY = "bb7ae47cb43280e0ee86238da184101a8df402c298590b8c13a8d607b8bcc14e"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
SEED = "78dff835641832ff90f3eb93e11b52707bc1564be8bd96e77d56ee6ed9ca2eca"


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


def code(s):
    assert isinstance(s, str) and re.fullmatch("[a-f0-9]{64}", s)
    return s


def segment(order, page):
    return order[(page-1)*25:page*25]


def check_sample(sample, old_order, order, legacy, folder):
    width = sample["width"]
    assert sample["actor"] == digest("adm_01")
    assert sample["draftAfterChange"] is True and sample["draftAfterReverse"] is True
    assert sample["deskWrites"] == 0
    assert sample["focus"] == ("previous" if legacy else "firstRecord")
    assert sample["queries"] == ([1, 2, 1, 2, 3] if legacy else [1, 2, 1, 2, 3, 1])
    assert ("reverse" not in sample and "notice" not in sample) if legacy else (
        sample["notice"] == "补课结果已变化，已返回本页。请点“查全部”重新查询。")
    prior = sample["first"]["version"]
    updated = sample["shifted"]["version"]
    if legacy:
        assert prior is None and updated is None
    else:
        assert code(prior) != code(updated)

    expected = [("first", 1), ("shifted", 2), ("restart", 1), ("stable", 2), ("delayed", 3)]
    if not legacy:
        expected.append(("reverse", 1))
    for name, number in expected:
        records = old_order if name == "first" else order
        version = prior if name == "first" else updated
        assert sample[name] == dict(page=number, total=len(records), ids=segment(records, number),
                                    version=version, http=200)
    assert sample["first"]["ids"][-1] == sample["shifted"]["ids"][0] == digest(f"{478:032d}")
    assert sample["restart"]["ids"] + sample["stable"]["ids"] == order[:50]

    views = [("first", 1)]
    if legacy:
        views.append(("repeat", 2))
    views += [("restart", 1), ("stable", 2)]
    if not legacy:
        views.append(("reversed", 1))
    views.append(("settled", 2 if legacy else 1))
    assert len(sample["views"]) == len(views)
    for (name, number), actual in zip(views, sample["views"], strict=True):
        records = old_order if name == "first" else order
        message = f"全部匹配 {len(records)} 条 · 第 {number} / 21 页 · Esc 返回申请第 1 页"
        assert actual == dict(action=name, status=message, page=number, ids=segment(records,number))

    events, stamps = zip(*sample["timeline"], strict=True)
    expected_events = ["send:1", "receive:1", "shown:first", "B:submit", "B:readback", "send:2", "receive:2",
                       "shown:repeat" if legacy else "changed", "send:1", "receive:1", "shown:restart",
                       "send:2", "receive:2", "shown:stable", "send:3", "held:3", "selectPrevious"]
    if not legacy:
        expected_events += ["send:1", "receive:1", "shown:reversed"]
    expected_events += ["release:3", "receive:3", "shown:settled"]
    assert list(events) == expected_events
    assert all(type(t) is int and t > 0 for t in stamps)
    assert sorted(set(stamps)) == list(stamps)
    labels = ["boundary", "stable", "settled", "repeated" if legacy else "changed"]
    names = [f"{width}-{label}.png" for label in labels]
    assert set(sample["screens"]) == set(names)
    for name in names:
        image = folder/name
        assert image.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and sha(image) == sample["screens"][name]
    return prior, updated


def verify(data, folder, jar, legacy):
    assert data["jar"] == code(jar)
    assert data["script"] == sha(HERE/"collect.py")
    assert data["fixture"] == FIXTURE and data["seed"] == SEED
    assert data["store"] == "H2" and data["engine"] == "msedge" and data["pageErrors"] == 0
    assert re.fullmatch(r"\d+(?:\.\d+){3}",data["browser"])
    assert datetime.fromisoformat(data["utc"]).tzinfo
    outcome = data["outcome"]
    assert outcome["by"] == digest("adm_30") != digest("adm_01")
    assert outcome["after"] == "APPROVED" and outcome["draftStatus"] == "OFFICE"
    assert outcome["http"] == 200 and outcome["day"] == ["2037-09-15"]
    order = [code(outcome["original"])] + [digest(f"{n:032d}") for n in range(501,0,-1)]
    after = [code(outcome["incoming"])] + order
    assert len(set(after+[code(outcome["request"])])) == 504
    assert [s["width"] for s in data["samples"]] == [320, 1280]
    versions = {check_sample(s,order,after,legacy,folder) for s in data["samples"]}
    assert len(versions) == 1


def reject_changes(data, folder, jar):
    changes = [
        (("outcome","by"), digest("adm_01")), (("outcome","draftStatus"), "APPROVED"),
        (("samples",0,"stable","ids",0), digest("wrong")), (("samples",1,"first","total"), 503),
        (("samples",1,"shifted","version"), data["samples"][1]["first"]["version"]),
        (("samples",0,"notice"), ""), (("samples",1,"queries"), [1,2,1,2,3]),
        (("samples",0,"views",-1,"page"), 3), (("samples",1,"timeline",-1,1), 1),
        (("samples",0,"timeline",-2,0), "receive:1"), (("samples",1,"focus"), "previous"),
        (("samples",0,"draftAfterReverse"), False), (("samples",0,"deskWrites"), 1),
        (("samples",0,"screens","320-changed.png"), digest("different"))
    ]
    for path, value in changes:
        changed = deepcopy(data)
        item = changed
        for k in path[:-1]:
            item = item[k]
        assert item[path[-1]] != value
        item[path[-1]] = value
        try:
            verify(changed, folder, jar, False)
        except AssertionError:
            continue
        raise AssertionError(path)
    return len(changes)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1,4):
        raise SystemExit("Remove -O. Optional arguments: BEFORE_DIR AFTER_DIR CURRENT_JAR")
    if len(sys.argv) == 4:
        before, after, current = map(Path,sys.argv[1:])
        expected = sha(current)
    else:
        before, after = HERE/"before", HERE/"after"
        expected = read(HERE.parent/"rebuild.json")["jarSha256"]
    assert expected != LEGACY
    prior = read(before/"evidence.json")
    latest = read(after/"evidence.json")
    verify(prior,before,LEGACY,True)
    verify(latest,after,expected,False)
    assert prior["browser"] == latest["browser"]
    for k in ("original","incoming","request"):
        assert prior["outcome"][k] != latest["outcome"][k]
    count = reject_changes(latest,after,expected)
    print("PASS 502 to 503 approvals, two admin identities, 2 builds x 2 widths, 16 screenshots,",count,"negatives")
