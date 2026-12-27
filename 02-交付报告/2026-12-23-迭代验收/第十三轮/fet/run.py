"""Generate and run FET inputs from the round 12 captured timetable requests."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

CLI = "c9321243e0dea9819eb9735e126a29d074d1069cebb4e27e06f8a492edd0d446"
ROOM = "明德楼 302"
COURSE = "JavaWeb 应用开发"
SEED = (90123, 57812, 11946, 48752, 31701, 87325)
CASES = {"a-original": "probe", "b-original": "paired-retry",
         "a-manual": "common-retry", "b-manual": "paired-retry",
         "a-split": "common-split", "b-noon": "paired-new",
         "a-wide": "common-retry", "b-wide": "paired-retry"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def minutes(value):
    return int(value[:2]) * 60 + int(value[3:5])


def clock(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def add(parent, tag, **values):
    element = ET.SubElement(parent, tag)
    for k, v in values.items():
        ET.SubElement(element, k).text = str(v)
    return element


def build(case, data, path):
    dates = [s["date"] for s in data["task"]["original"]]
    windows = {}
    for e in data["network"]:
        if e["path"] == "/api/schedule/suggestions":
            i = dates.index(e["payload"]["slot"]["date"])
            for day in dates[i:i + e["payload"]["weeks"]]:
                windows[day] = sorted({r["start"][:5] for r in e["result"]["roomTimeline"]})
    if case.endswith("-manual"):
        request, = [e["payload"] for e in data["network"] if e["path"] == "/api/academic/requests"]
        for i in (2, 3):
            windows[dates[i]] = [clock(request["weeklyStarts"][i])]
    if case.endswith("-wide"):
        windows = {d: [clock(t) for t in range(360, 901, 15)] for d in dates}

    doc = ET.Element("fet", version="7.14.1")
    add(doc, "Mode").text = "Official"
    add(doc, "Institution_Name").text = "Four-week makeup classes"
    days = add(doc, "Days_List", Number_of_Days=4)
    for day in dates:
        add(days, "Day", Name=day)
    grid = range(360, 1110, 15)
    hours = add(doc, "Hours_List", Number_of_Hours=len(grid))
    for t in grid:
        add(hours, "Hour", Name=clock(t))
    add(add(doc, "Subjects_List"), "Subject", Name=COURSE)
    add(doc, "Activity_Tags_List")
    add(add(doc, "Teachers_List"), "Teacher", Name="李明", Target_Number_of_Hours=0)
    add(add(doc, "Students_List"), "Year", Name="JAVA2026A", Number_of_Students=8)
    acts = add(doc, "Activities_List")
    add(doc, "Buildings_List")
    add(add(doc, "Rooms_List"), "Room", Name=ROOM, Capacity=90, Virtual="false")
    times = add(doc, "Time_Constraints_List")
    add(times, "ConstraintBasicCompulsoryTime", Weight_Percentage=100, Active="true")
    space = add(doc, "Space_Constraints_List")
    add(space, "ConstraintBasicCompulsorySpace", Weight_Percentage=100, Active="true")
    slots = [(s["date"], clock(t)) for s in data["task"]["occupied"]
             for t in range(minutes(s["start"]), minutes(s["end"]), 15)]
    busy = add(space, "ConstraintRoomNotAvailableTimes", Weight_Percentage=100,
               Room=ROOM, Number_of_Not_Available_Times=len(slots))
    for day, hour in slots:
        add(busy, "Not_Available_Time", Day=day, Hour=hour)
    for i, day in enumerate(dates, 1):
        add(acts, "Activity", Teacher="李明", Subject=COURSE, Students="JAVA2026A",
            Duration=6, Total_Duration=6, Id=i, Activity_Group_Id=0, Active="true")
        add(space, "ConstraintActivityPreferredRoom", Weight_Percentage=100, Activity_Id=i,
            Room=ROOM, Permanently_Locked="false")
        legal = add(times, "ConstraintActivityPreferredStartingTimes", Weight_Percentage=100,
                    Activity_Id=i, Number_of_Preferred_Starting_Times=len(windows[day]))
        for h in windows[day]:
            add(legal, "Preferred_Starting_Time", Day=day, Hour=h)
    ET.indent(doc)
    ET.ElementTree(doc).write(path, encoding="utf-8", xml_declaration=True)


def trial(cli, case, folder, source):
    folder.mkdir()
    build(case, load(source), folder / "input.fet")
    args = ["--inputfile=input.fet", "--outputdir=out", "--timelimitseconds=2",
            "--htmllevel=0", "--language=en_US", "--exportcsv=true"]
    args.extend(f"--randomseeds{k}={v}" for k, v in zip((10, 11, 12, 20, 21, 22), SEED))
    for flag in "statistics dayshorizontal daysvertical timehorizontal timevertical subgroups groups years teachers teachersfreeperiods buildings rooms subjects activitytags activities".split():
        args.append("--writetimetables" + flag + "=false")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        run = Path(temp)
        shutil.copyfile(folder / "input.fet", run / "input.fet")

        result = subprocess.run([str(cli), *args], cwd=run, capture_output=True, timeout=30,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        (folder / "stdout.txt").write_bytes(result.stdout)
        if result.stderr:
            (folder / "stderr.txt").write_bytes(result.stderr)
        success = b"Generation successful" in result.stdout
        if result.returncode or not (success or b"Time exceeded" in result.stdout):
            for log in run.rglob("*.txt"):
                print(log.name, log.read_text(encoding="utf8")[-1024:])
            raise RuntimeError((result.stdout + result.stderr)[:500])
        for p in (run / "out").rglob("*"):
            if p.is_file() and p.name in {"input_timetable.csv", "input_soft_conflicts.txt"}:
                if p.parent.name != ("input" if success else "input-highest"):
                    continue
                shutil.copyfile(p, folder / p.name)
        print(case, result.returncode, "complete" if success else "timeout", flush=True)
    return dict(case=case, source=source.name, sha256=digest(source), exitCode=result.returncode,
                files={p.name: digest(p) for p in sorted(folder.iterdir())})


def main():
    parser = argparse.ArgumentParser()
    for key in ("cli", "source", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    cli = args.cli.resolve(strict=True)
    if digest(cli) != CLI:
        raise ValueError("Expected Windows FET 7.14.1 CLI")
    capture = load(args.source / 'manual.json')
    if not capture['complete'] or not capture['passed']:
        raise ValueError('Expected a completed successful capture')
    for name in set(CASES.values()):
        if digest(args.source / (name + '.json')) != capture['results'][name]['sha256']:
            raise ValueError('Mismatched capture ' + name)
    out = args.out.resolve()
    out.mkdir(parents=True)
    records = [trial(cli, case, out / case, args.source / (name + ".json")) for case, name in CASES.items()]
    summary = dict(folioSha256=capture['jarSha256'], platform=platform.platform(),
                   python=platform.python_version(), captureSha256=digest(args.source / 'manual.json'),
                   scriptSha256=digest(Path(__file__)), fetSha256=CLI, seeds=SEED, seconds=2, trials=records)
    (out / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
