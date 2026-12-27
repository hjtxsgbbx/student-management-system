"""Reproduce a constrained timetable with FET in its ordinary mode. Only synthetic dates."""
from pathlib import Path
import argparse
from datetime import date, timedelta
import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET

CLI_DIGEST = "c9321243e0dea9819eb9735e126a29d074d1069cebb4e27e06f8a492edd0d446"
BLOCK = {5: (360, 630), 12: (540, 810), 26: (300, 900)}
DAYS = [date(2026, 10, i).isoformat() for i in (5, 12, 19, 26)]
HOURS = list(range(300, 900, 15))


def clock(value):
    return f"{value//60:02d}:{value%60:02d}"


def mins(value):
    h, m = map(int, value.split(":"))
    return h*60+m


def add(parent, name, **attrs):
    el = ET.SubElement(parent, name)
    for key, val in attrs.items():
        ET.SubElement(el, key).text = str(val)
    return el


def simulate(item, path, prefer):
    doc = ET.Element("fet", version="7.14.1")
    add(doc, "Mode").text = "Official"
    add(doc, "Institution_Name").text = "Folio paired test"
    days = add(doc, "Days_List", Number_of_Days=len(DAYS))
    hours = add(doc, "Hours_List", Number_of_Hours=len(HOURS))
    for day in DAYS:
        add(days, "Day", Name=day)
    for value in HOURS:
        add(hours, "Hour", Name=clock(value))
    add(add(doc, "Subjects_List"), "Subject", Name="Course")
    add(doc, "Activity_Tags_List")
    add(add(doc, "Teachers_List"), "Teacher", Name="T", Target_Number_of_Hours=0)
    add(doc, "Students_List")
    acts = add(doc, "Activities_List")
    add(doc, "Buildings_List")
    add(add(doc, "Rooms_List"), "Room", Name="R", Capacity=40, Virtual="false")
    times = add(doc, "Time_Constraints_List")
    add(times, "ConstraintBasicCompulsoryTime", Weight_Percentage=100, Active="true")
    space = add(doc, "Space_Constraints_List")
    add(space, "ConstraintBasicCompulsorySpace", Weight_Percentage=100, Active="true")
    slots = [(date(2026,10,d).isoformat(),clock(t)) for d,(start,end) in BLOCK.items()
             for t in HOURS if start <= t < end]
    busy = add(space, "ConstraintRoomNotAvailableTimes", Weight_Percentage=100,
               Room="R", Number_of_Not_Available_Times=len(slots))
    for day, hour in slots:
        add(busy, "Not_Available_Time", Day=day, Hour=hour)
    start = mins(item["start"])
    duration = (mins(item["end"]) - start)//15
    for n in range(item["weeks"]):
        day = (date.fromisoformat(item["date"]) + timedelta(weeks=n)).isoformat()
        add(acts, "Activity", Teacher="T", Subject="Course", Duration=duration,
            Total_Duration=duration, Id=n+1, Activity_Group_Id=0, Active="true")
        add(space, "ConstraintActivityPreferredRoom", Weight_Percentage=100, Activity_Id=n+1,
            Room="R", Permanently_Locked="false")
        legal = add(times, "ConstraintActivityPreferredStartingTimes", Weight_Percentage=100,
                    Activity_Id=n+1, Number_of_Preferred_Starting_Times=25)
        for value in range(start-180, start+181, 15):
            add(legal, "Preferred_Starting_Time", Day=day, Hour=clock(value))
        if prefer:
            add(times, "ConstraintActivityPreferredStartingTime", Weight_Percentage=95,
                Activity_Id=n+1, Preferred_Day=day, Preferred_Hour=item["start"],
                Permanently_Locked="false")
    ET.indent(doc)
    ET.ElementTree(doc).write(path, encoding="utf-8", xml_declaration=True)


def run_cli(cli, item, folder, prefer):
    folder.mkdir()
    source = folder / "trial.fet"
    simulate(item, source, prefer)
    args = [str(cli), "--inputfile="+str(source), "--outputdir="+str(folder),
            "--timelimitseconds=2", "--htmllevel=0", "--language=en_US"]
    for k, val in zip((10,11,12,20,21,22), SEEDS):
        args.append(f"--randomseeds{k}={val}")
    for flag in ["statistics", "dayshorizontal", "daysvertical", "timehorizontal", "timevertical",
                 "subgroups", "groups", "years", "teachers", "teachersfreeperiods", "buildings",
                 "rooms", "subjects", "activitytags", "activities"]:
        args.append("--writetimetables"+flag+"=false")
    done = subprocess.run(args, cwd=folder, capture_output=True, timeout=15,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = (done.stdout+done.stderr).decode("utf-8", "replace").replace("\r","")
    return done.returncode, text

def check_case(cli, item, path, prefer):
    code, status = run_cli(cli, item, path, prefer)
    if code != 0 or not ("Generation successful" in status or "Time exceeded" in status):
        raise RuntimeError(status[:600])
    first = date.fromisoformat(item["date"])
    dates = [first+timedelta(weeks=i) for i in range(item["weeks"])]
    start, end = map(mins, (item["start"], item["end"]))
    choices = []
    for day in dates:
        left, right = BLOCK.get(day.day, (0, 0))
        choices.append([x for x in range(-180,181,15) if start+x>=right or end+x<=left])
    blocked = [i+1 for i,c in enumerate(choices) if not c]
    if blocked != item["blocked"]:
        raise ValueError("The reference dates or obstacles differ")
    sol = list(path.rglob('trial_data_and_timetable.fet'))
    row = dict(source=path.name, date=item["date"], start=item["start"], end=item["end"],
               weeks=item["weeks"], blocked=blocked, exitCode=code, message=status.strip().splitlines()[-1],
               generated="Generation successful" in status, inputSHA256=sha(path/"trial.fet"))
    if not blocked:
        row["folio"] = item.get("shifts", [0]*len(dates))
        if any(x not in choice for x,choice in zip(row["folio"],choices,strict=True)):
            raise ValueError("invalid Folio plan")
    if row["generated"]:
        if len(sol)!=1 or blocked:
            raise ValueError("invalid FET output")
        t = ET.parse(sol[0]).getroot()
        rooms = t.findall("Space_Constraints_List/ConstraintActivityPreferredRoom")
        fixed = [i for i in t.findall("Time_Constraints_List/ConstraintActivityPreferredStartingTime")
                 if float(i.findtext("Weight_Percentage"))==100]
        actual = sorted(fixed, key=lambda it:int(it.findtext("Activity_Id")))
        shifts = []
        for i,(time,day,allowed) in enumerate(zip(actual,dates,choices,strict=True), 1):
            x = mins(time.findtext("Hour"))-start
            if (time.findtext("Day")!=day.isoformat() or int(time.findtext("Activity_Id"))!=i
                    or x not in allowed or not any(el.findtext("Room")=="R" and
                        el.findtext("Activity_Id")==str(i) and float(el.findtext("Weight_Percentage"))==100
                        for el in rooms)):
                raise ValueError("wrong room, date or start")
            act, = [k for k in t.findall("Activities_List/Activity") if int(k.findtext("Id"))==i]
            if int(act.findtext("Duration"))*15!=end-start or act.findtext("Teacher")!="T":
                raise ValueError("wrong duration or teacher")
            shifts.append(x)
        row["fet"] = shifts
        row["solutionSHA256"] = sha(sol[0])
    return row


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def summary(plans, key):
    rows = [r[key] for r in plans]
    return dict(weeks=sum(len(w) for w in rows), changed=sum(x!=0 for w in rows for x in w),
                minutes=sum(abs(x) for w in rows for x in w),
                changes=sum(a!=b for w in rows for a,b in zip(w,w[1:])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--paired", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hard-only", action="store_true")
    parser.add_argument("--second-seed", action="store_true")
    args=parser.parse_args()
    global SEEDS
    SEEDS = [38021,81161,52361,66553,10007,71263] if args.second_seed else [90123,57812,11946,48752,31701,87325]
    cli=args.cli.resolve(strict=True)
    if sha(cli)!=CLI_DIGEST:
        raise ValueError("requires original FET 7.14.1 64-bit Windows command line")
    inputs=json.loads(args.paired.read_text(encoding="utf8"))
    target=args.out.resolve()
    target.mkdir(parents=True)
    rows=[]
    with (target/"cases.jsonl").open("x",encoding="utf8") as out:
        for i,item in enumerate(inputs["samples"],1):
            row=check_case(cli,item,target/f"case{i:02}", not args.hard_only)
            rows.append(row)
            print(json.dumps(row,ensure_ascii=False),file=out,flush=True)
            if i%10==0:
                print(i,row["message"],flush=True)
    common=[r for r in rows if r["generated"] and not r["blocked"]]
    report=dict(cases=len(rows), independentBlocked=sum(bool(r["blocked"]) for r in rows),
                timeLimitExceeded=sum(not r["generated"] for r in rows),
                feasibleTimeouts=sum(not r["generated"] and not r["blocked"] for r in rows),
                both=len(common), equal=sum(r["folio"]==r["fet"] for r in common),
                folio=summary(common,"folio"), fet=summary(common,"fet"),
                pairedSHA256=sha(args.paired), casesSHA256=sha(target/"cases.jsonl"), jar=inputs["jar"],
                cliSHA256=sha(cli), seed=SEEDS, startWeight=None if args.hard_only else 95)
    print(report,flush=True)
    (target/"summary.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
