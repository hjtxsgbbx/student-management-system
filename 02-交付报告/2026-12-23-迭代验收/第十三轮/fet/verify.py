"""Independently verify the saved XML constraints, CSV cells and source captures."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import xml.etree.ElementTree as ET

DAYS = ["2038-01-" + d for d in ("04", "11", "18", "25")]
ROOM = "明德楼 302"
CASES = {"a-original": "probe", "b-original": "paired-retry",
         "a-split": "common-split", "b-noon": "paired-new",
         "a-manual": "common-retry", "b-manual": "paired-retry",
         "a-wide": "common-retry", "b-wide": "paired-retry"}


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def minutes(t):
    return int(t[:2])*60 + int(t[3:5])


def show(t):
    return f"{t//60:02d}:{t%60:02d}"


def rows(items):
    return sorted((DAYS.index(s["date"]), minutes(s["start"]), minutes(s["end"])) for s in items)


def read(file):
    return json.loads(file.read_text(encoding="utf8"))


def inspect(root, rec, source):
    name = rec["case"]
    folder = root / name
    assert rec["source"] == CASES[name] + ".json" and rec["exitCode"] == 0
    assert set(rec["files"]) == {"input.fet", "stdout.txt", "input_soft_conflicts.txt", "input_timetable.csv"}
    for f, sha in rec["files"].items():
        assert digest(folder / f) == sha
    busy = [(1, 540, 630), (2, 360, 840), (3, 360, 900)]
    if name.startswith("b-"):
        busy += [(0, 630, 990), (1, 720, 990)]
    occupied = {(DAYS[i], t) for i, a, b in busy for t in range(a, b, 15)}
    goal = [540, 630, 840, 900]
    if source is not None:
        path = source / rec["source"]
        assert digest(path) == rec["sha256"] == read(source/"manual.json")["results"][path.stem]["sha256"]
        item = read(path)
        task = item["task"]
        assert item["passed"] and len(set(item["memberIds"])) == 8
        assert task["offering"]["expectedCode"] == "JAVA2026A"
        assert all(t["roomId"]=="rm_a" and t["courseId"]=="crs_01" for t in task["original"])
        assert all(t["roomId"]=="rm_a" for t in task["occupied"])
        searches = [e for e in item["network"] if e["path"] == "/api/schedule/suggestions"]
        submits = [e["payload"] for e in item["network"] if e["path"] == "/api/academic/requests"]
        if name == "a-original":
            assert not submits
        else:
            assert [n for payload in submits for n in payload["weeklyStarts"]] == goal
        if name.endswith("original") or name.endswith("manual"):
            assert all(f"第 {i+1} 周（{DAYS[i]}）" in item["blocked"] for i in (2, 3))
        expected = [(0, 540, 2), (2, 840, 2)] if name == "a-split" else [(0, 720 if name == "b-noon" else 540, 4)]
        if path.stem.endswith("retry"):
            expected *= 2
        assert len(searches) == len(expected)
        for request, (index, start, weeks) in zip(searches, expected):
            raw = request["payload"]
            slot = raw["slot"]
            assert raw["weeks"] == weeks and slot["date"] == DAYS[index]
            assert slot["courseId"] == "crs_01" and slot["roomId"] == "rm_a"
            assert minutes(slot["start"]) == start and minutes(slot["end"]) == start + 90
            assert sorted(minutes(s["start"]) for s in request["result"]["roomTimeline"]) == list(range(start-180, start+181, 15))
        assert rows(task["occupied"]) == sorted(busy)
        assert rows(task["original"]) == [(i, 540, 630) for i in range(4)]
        baseline = [r for r in item["baseline"] if r["date"] in DAYS]
        assert rows(baseline) == sorted(busy) and all(r["roomId"]=="rm_a" for r in baseline)
        if name != "a-original":
            for actor in ("teacher", "student"):
                assert item["readback"][actor]["rows"] == task["goal"]
            assert rows(task["goal"]) == [(i, g, g + 90) for i, g in enumerate(goal)]
            assert all(r["roomId"] == "rm_a" and r["courseId"] == "crs_01" for r in task["goal"])
        if name.endswith("manual"):
            assert ["手动调整" in s for s in item["preview"][0]] == [False, False, True, True]

    doc = ET.parse(folder/"input.fet").getroot()
    assert doc.get("version") == "7.14.1" and doc.findtext("Mode") == "Official"
    assert len(doc.findall("Activities_List/Activity")) == 4
    assert len(doc.findall("Rooms_List/Room")) == 1 and len(doc.findall("Students_List/Year")) == 1
    assert [e.text for e in doc.findall("Days_List/Day/Name")] == DAYS
    assert [e.text for e in doc.findall("Hours_List/Hour/Name")] == [show(t) for t in range(360,1110,15)]
    assert doc.findtext("Rooms_List/Room/Name") == ROOM and doc.findtext("Rooms_List/Room/Capacity") == "90"
    assert doc.findtext("Students_List/Year/Number_of_Students") == "8"
    space, times = doc.find("Space_Constraints_List"), doc.find("Time_Constraints_List")
    assert len(space) == 6 and len(times) == 5
    assert space.find("ConstraintBasicCompulsorySpace") is not None
    assert times.find("ConstraintBasicCompulsoryTime") is not None
    assert all(c.findtext("Weight_Percentage") == "100" and c.findtext("Active", "true")=="true"
               for c in [*space,*times])
    block, = space.findall("ConstraintRoomNotAvailableTimes")
    assert block.findtext("Room") == ROOM and len(occupied) == int(block.findtext("Number_of_Not_Available_Times"))
    assert sorted(occupied) == sorted((s.findtext("Day"), minutes(s.findtext("Hour"))) for s in block.findall("Not_Available_Time"))
    log = (folder/"stdout.txt").read_text(encoding="utf8")
    report = (folder/"input_soft_conflicts.txt").read_text(encoding="utf-8-sig")
    assert "Generated with FET 7.14.1" in report
    with (folder/"input_timetable.csv").open(encoding="utf-8-sig", newline="") as stream:
        result = list(csv.DictReader(stream))
    assert all(s["Room"] == ROOM and s["Subject"] == "JavaWeb 应用开发" and s["Teachers"] == "李明"
               and s["Students Sets"] == "JAVA2026A" and s["Activity Id"] in ("1","2","3","4") for s in result)
    counts, starts = [], []
    for i, day in enumerate(DAYS):
        key = str(i+1)
        act, = doc.findall(f"Activities_List/Activity[Id='{key}']")
        assert [act.findtext(k) for k in ("Teacher","Students","Subject","Duration","Total_Duration","Active")] == [
            "李明","JAVA2026A","JavaWeb 应用开发","6","6","true"]
        room, = space.findall(f"ConstraintActivityPreferredRoom[Activity_Id='{key}']")
        assert room.findtext("Room") == ROOM
        start = 720 if name=="b-noon" else 840 if name=="a-split" and i>=2 else 540
        window = list(range(start-180,start+181,15))
        if name.endswith("wide"):
            window = list(range(360,901,15))
        if name.endswith("manual") and i>=2:
            window = [goal[i]]
        rule, = times.findall(f"ConstraintActivityPreferredStartingTimes[Activity_Id='{key}']")
        assert len(window) == int(rule.findtext("Number_of_Preferred_Starting_Times"))
        assert [(p.findtext("Day"), p.findtext("Hour")) for p in rule.findall("Preferred_Starting_Time")] == [
            (day,show(t)) for t in window]
        free = [t for t in window if not any(j==i and t<b and t+90>a for j,a,b in busy)]
        counts.append(len(free))
        slots = sorted((s["Day"],s["Hour"]) for s in result if s["Activity Id"] == key)
        if free:
            assert goal[i] in free and slots and minutes(slots[0][1]) in free
            t = minutes(slots[0][1])
            assert slots == [(day,show(t+offset)) for offset in range(0,90,15)]
            starts.append(show(t))
        else:
            assert not slots and "unallocated activity with id="+key in report
            starts.append("-")
    expected_counts = {
        "a-original":[25,14,0,0], "b-original":[13,8,0,0],
        "a-manual":[25,14,1,1], "b-manual":[13,8,1,1],
        "a-split":[25,14,13,9], "b-noon":[1,1,5,1],
        "a-wide":[37,26,5,1], "b-wide":[13,8,5,1]}
    assert counts == expected_counts[name]
    if name.endswith("original"):
        assert counts[-2:] == [0,0] and "Time exceeded" in log and "Only 2 out of 4" in report
    else:
        assert all(counts) and "Generation successful" in log and "Total soft conflicts: 0" in report
    print(name, counts, *starts, "CSV cells", len(result))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path)
    parser.add_argument("--data", type=Path, default=Path(__file__).parent/"data")
    args = parser.parse_args()
    if args.source is None:
        sibling = Path(__file__).resolve().parent.parent / "comparison"
        args.source = sibling / "current" if (sibling / "current" / "manual.json").is_file() else sibling
    manifest = read(args.data/"manifest.json")
    src = read(args.source / "manual.json")
    assert src["complete"] and src["passed"]
    assert src["jarSha256"] == manifest["folioSha256"] == "5f8457454ccfb1d54ba63033654f1516725970a8e5bc5ea441a1f37b421a973c"
    assert digest(args.source / "manual.json") == manifest["captureSha256"]
    assert digest(Path(__file__).parent / "run.py") == manifest["scriptSha256"]
    assert manifest["seeds"] == [90123, 57812, 11946, 48752, 31701, 87325] and manifest["seconds"] == 2
    assert manifest["fetSha256"]=="c9321243e0dea9819eb9735e126a29d074d1069cebb4e27e06f8a492edd0d446"
    assert len(manifest["trials"])==8 and {r["case"] for r in manifest["trials"]} == set(CASES)
    for record in manifest["trials"]:
        inspect(args.data, record, args.source)
    print("PASS including source JSON")
