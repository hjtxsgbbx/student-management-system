"""Exercise both schedule editors without supplying either operator with a target time."""
import argparse
from datetime import date, datetime, timedelta, timezone
from itertools import groupby, product
import json
import os
from pathlib import Path
import random
import re
from time import perf_counter_ns

from playwright.sync_api import expect, sync_playwright

from compare_schedule_paths import button, require, sign_in
from local_test_server import assert_runtime_fixture_free, test_server
from page_evidence import package_digest
from verify_weekly_plans import clock, number


def task(seed, index):
    # Two opposed constraints and a free week. Only the environment gets the occupancy data.
    rng = random.Random(seed + 97 * index)
    start = rng.choice([525, 570, 615, 810, 930])
    duration = rng.choice([60, 75, 90])
    first = date(2026,11,3 + index)
    days = [(first+timedelta(weeks=i)).isoformat() for i in range(3)]
    blocks = [(start-180, start+rng.choice([45,75,105,120])),
              (start+duration-rng.choice([45,60,75]), start+duration+180)]
    if index % 2:
        blocks.reverse()
    rows = [dict(courseId="crs_02",roomId="rm_a",date=day,start=clock(a),end=clock(b))
            for day,(a,b) in zip(days,blocks)]
    return dict(start=start,duration=duration,days=days), rows


def oracle(problem, rows):
    # Independent verifier. Do not call from either UI operator.
    start, duration = problem["start"], problem["duration"]
    free = []
    for day in problem["days"]:
        free.append([s for s in range(start-180,start+181,15)
                     if all(row["date"]!=day or s>=number(row["end"]) or s+duration<=number(row["start"])
                            for row in rows)])
    def key(path):
        return (sum(a!=b for a,b in zip(path,path[1:])), sum(s!=start for s in path),
                sum(abs(s-start) for s in path),tuple(-s for s in path))
    return min(product(*free), key=key)


def visible_choices(editor, days, click):
    # The old interface describes multi-week collisions only after a click.
    panel = editor.locator("[data-timeline]")
    click(panel.locator("summary"),"查看原教室所有时段")
    items = panel.locator(".room-grid button")
    expect(items).to_have_count(25)
    free = [set() for _ in days]
    for i in range(items.count()):
        option = items.nth(i)
        start = number(option.locator("b").inner_text())
        label = option.locator("span").inner_text()
        if label.startswith("共"):
            click(option,"展开冲突日期 "+clock(start))
            label = panel.get_by_role("status").inner_text()
        blocked = {int(val) for val in re.findall(r"第\s*(\d+)\s*周",label)}
        require(blocked or label=="可用","无法从时间格判断可用性")
        for week,values in enumerate(free,1):
            if week not in blocked:
                values.add(start)
    return free


def discover(teacher, problem, mode, record):
    # Only the teacher's task and visible controls reach this function.
    start, duration, days = problem["start"],problem["duration"],problem["days"]
    editor = teacher.locator(".sc-editor")
    add = button(teacher,"新增安排")
    expect(add).to_be_visible()
    def click(control,label):
        control.click()
        record["actions"].append(label)

    def fill(day,t,n):
        for key,value in (("courseId","crs_01"),("roomId","rm_a"),("date",day),
                          ("start",clock(t)),("end",clock(t+duration)),("weeks",str(n))):
            field = editor.locator(f"[name={key}]")
            if field.input_value()==value:
                continue
            if key.endswith("Id"):
                field.select_option(value)
            else:
                field.fill(value)
            record["actions"].append(f"{key}={value}")

    def save(n):
        with teacher.expect_response("**/api/schedule/sessions") as result:
            click(button(editor,"保存安排"),"保存安排")
        require(result.value.ok and len(result.value.json()["saved"])==n,"保存未通过")
        expect(editor).to_have_count(0)
        record["saveSizes"].append(n)

    begin = perf_counter_ns()
    click(add,"新增安排")
    fill(days[0],start,len(days))
    click(button(editor,"查找可用时段"),"查找可用时段")
    if mode=="original":
        free = visible_choices(editor,days,click)
        # Give the original path an efficient automated operator. Collapse equal consecutive starts.
        paths = product(*free)
        def rank(times):
            return (sum(a!=b for a,b in zip(times,times[1:])),len(times)-times.count(start),
                    sum(abs(t-start) for t in times),tuple(-t for t in times))
        selected = min(paths,key=rank)
        for pos,(t,group) in enumerate(groupby(range(len(days)),key=selected.__getitem__)):
            indices = list(group)
            if pos:
                click(add,"新增安排")
            fill(days[indices[0]],t,len(indices))
            save(len(indices))
    else:
        offer = editor.locator("[data-flex] details")
        click(offer.locator("summary"),"比较换时与调整周")
        expect(offer).to_contain_text("原本无冲突")
        click(button(offer,"采用少换时方案"),"采用少换时方案")
        summary = editor.locator("[data-week-preview] li")
        expect(summary).to_have_count(len(days))
        selected = []
        for day,line in zip(days,summary.all_inner_texts(),strict=True):
            require(day in line and "明德楼 302" in line,"保存前的日期或教室不符")
            found = re.search(r"(\d\d:\d\d)–(\d\d:\d\d)",line)
            require(found and number(found[2])-number(found[1])==duration,"预览时长不符")
            selected.append(number(found[1]))
        save(len(days))
    record["elapsedMs"] = round((perf_counter_ns()-begin)/1_000_000,2)
    record["steps"] = len(record["actions"])
    return tuple(selected)


def run_attempt(browser,base,problem,blocks,record):
    width = record["width"]
    teacher = sign_in(browser,base,width,"teacher01")
    errors = []
    teacher.on("pageerror",lambda e:errors.append(e.name))
    seeded = teacher.request.post(base+"/api/schedule/sessions",headers=teacher.evaluate("Store.headers()"),
                                  data={"kind":"CLASS","rows":blocks})
    require(seeded.ok and len(seeded.json()["saved"])==len(blocks),"初始化课表失败")
    teacher.reload()
    selected = discover(teacher,problem,record["method"],record)
    record["picked"] = [clock(t) for t in selected]
    require(selected==oracle(problem,blocks),"未达到同一排课目标")
    teacher.reload()
    student = sign_in(browser,base,width,"s2026010101")
    student.on("pageerror",lambda e:errors.append(e.name))
    for role,tab in (("teacher",teacher),("student",student)):
        record[role] = []
        for day,t in zip(problem["days"],selected,strict=True):
            tab.locator(f'[data-date="{day}"]').click()
            lesson = tab.locator("[data-list] tr").filter(has_text="JavaWeb 应用开发")
            expect(lesson).to_have_count(1)
            period = clock(t)+"–"+clock(t+problem["duration"])
            expect(lesson).to_contain_text(period)
            expect(lesson).to_contain_text("明德楼 302")
            record[role].append([day,period,"明德楼 302"])
    require(not errors,"页面脚本异常")
    record.update(completed=True,retries=0,mismatches=0)
    teacher.context.close()
    student.context.close()


def main(args):
    jars = {"original":args.before.resolve(strict=True),"compare":args.after.resolve(strict=True)}
    for jar in jars.values():
        assert_runtime_fixture_free(jar)
    ids = {k:package_digest(v) for k,v in jars.items()}
    require(len(set(ids.values()))==2,"请选择不同的版本")
    report = dict(start=datetime.now(timezone.utc).isoformat(),seed=args.seed,builds=ids,
                  script=package_digest(Path(__file__)),attempts=[],
                  scope="合成任务，双方均不接收答案。旧入口读可见时间格并自动枚举方案。新入口选少换时。"
                        "从新增到最后保存，含控件操作，不含初始数据和两端回查。无真人计时或求助数据。")
    args.out.mkdir(parents=True,exist_ok=False)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.environ.get("SMS_BROWSER_CHANNEL","msedge"))
        report["browser"] = browser.version
        for i,width in enumerate((1280,320)):
            problem,blocks = task(args.seed,i)
            for mode in (("original","compare") if i==0 else ("compare","original")):
                record=dict(method=mode,width=width,task=problem,blocks=blocks,actions=[],saveSizes=[],completed=False)
                report["attempts"].append(record)
                try:
                    with test_server(verification_fixture=True,jar=jars[mode]) as base:
                        run_attempt(browser,base,problem,blocks,record)
                    require(package_digest(jars[mode])==ids[mode],"运行包变化")
                    print(width,mode,record["steps"],record["picked"],record["elapsedMs"],flush=True)
                finally:
                    (args.out/"discovery.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
            previous,current = report["attempts"][-2:]
            require(previous["teacher"]==current["teacher"]==previous["student"]==current["student"],
                    "两条路径的最终课表不一致")
        browser.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--seed",type=int,required=True)
    main(parser.parse_args())
