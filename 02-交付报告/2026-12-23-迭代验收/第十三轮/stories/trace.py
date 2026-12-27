"""Cross-check the supplied story map against test manifests. Python 3.10+, stdlib."""
import argparse
import json
import math
import re
from collections import Counter
from functools import cache
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
JAVA = "backend/src/main/java/com/example/sms/"
JS = "backend/src/main/resources/static/"
CONTROLLERS = dict(A="auth/AuthController", D="directory/ClassController",
                   C="course/CourseController", S="student/StudentSelfController",
                   P="directory/StudentAccountService", W="workspace/WorkspaceController")
GROUPS = dict(AT="auth.AuthApiTest", DT="directory.DirectoryApiTest",
              CT="course.CourseApiTest", WT="workspace.WorkspaceApiTest",
              ST="student.StudentSelfApiTest", RT="workspace.RosterIntegrityTest",
              OT="directory.DirectoryOperationsTest", CL="campus.CourseLifecycleTest",
              RA="workspace.RosterAnomalyTest")
UI = dict(E="e2e_test", WI="workspace_ui_test", DF="directory_flow_test",
          SI="score_editor_ui_test", LI="learning_ui_test")


def check(value, msg):
    if not value:
        raise ValueError(msg)


@cache
def text(file):
    return file.read_text(encoding="utf-8-sig")


def read(file):
    return json.loads(text(file))


def paragraphs(file):
    with ZipFile(file) as doc:
        tree = ElementTree.fromstring(doc.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return ["".join(t.text or "" for t in p.iter(ns + "t"))
            for p in tree.find(ns + "body").findall(ns + "p")]


def original(root):
    records = read(HERE / "original.json")
    check(len(records) == 27, "original row count")
    design = root / "01-需求与设计"
    if design.is_dir():
        src = paragraphs(design / "附件三-用户故事清单.docx")
        ids = [i for i, s in enumerate(src, 1) if re.match(r"^S\d{2}[ab]? ", s)]
        check(ids == [r["paragraph"] for r in records], "source sequence")
        for r in records:
            i = r["paragraph"]
            check(r["source"] == src[i-1:i+2], f"source paragraph {i}")
        check(paragraphs(design / "附件二-产品待办列表.docx")[32] == "S26 转班之后（BR05）", "backlog S26")
        ref = (design / "系统页面设计详情/页面划分-方案与依据.md").read_text(encoding="utf-8-sig")
        check("**S26**" in ref.splitlines()[34] and "已通过和未通过" in ref.splitlines()[34], "design S26")
    else:
        print("无 01-需求与设计，仅核对随附段落摘录。")
    return records


def implementation(ref, root):
    key, symbol = ref.split(".")
    path = JAVA + CONTROLLERS[key] + ".java" if key in CONTROLLERS else JS + key + ".js"
    if (root / "backend/src/main").is_dir():
        code = text(root / path)
        prefix = r"\bfunction\s+" if key not in CONTROLLERS else r"\b(?:public|private)\s+[^\n(]+?\s+"
        check(re.search(prefix + re.escape(symbol) + r"\s*\(", code), ref)
    return path + "#" + symbol


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--round", type=Path, default=HERE.parent)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args()
    folder = args.round.resolve()
    root = args.root or next((p for p in folder.parents if (p / "backend").is_dir()
                              or (p / "01-需求与设计").is_dir()), folder.parent)
    records = original(root)
    mapping = (HERE / "mapping.txt").read_text(encoding="utf-8-sig").splitlines()
    junit = read(folder / "JUnit.json")
    digest = junit["distribution"]
    check(re.fullmatch("[a-f0-9]{64}", digest), "distribution")
    tests = Counter((x["group"], x["case"]) for x in junit["tests"])
    times = {(x["group"], x["case"]): x["time"] for x in junit["tests"]}
    browser = {}
    for suite in UI.values():
        suite_data = read(folder / "browser" / (suite + ".json"))
        check(suite_data["suite"] == suite and suite_data["complete"] is True
              and suite_data["returnCode"] == 0 and suite_data["sha256"] == digest, suite)
        browser[suite] = Counter(c["case"] for c in suite_data["cases"] if c["state"] == "passed")
        check(sum(browser[suite].values()) == len(suite_data["cases"]), suite)
        times.update({(suite, x["case"]): x["seconds"] for x in suite_data["cases"]})
    rows, scope, lines = [], Counter(), []
    names, java_cases, ui_cases = [], set(), set()
    for index, (r, row) in enumerate(zip(records, mapping, strict=True), 1):
        p, story, title, impl, cases, status, note = row.split("|")
        check(int(p) == r["paragraph"] and r["source"][0] == story + " " + title, row)
        names.append(story)
        scope[status] += 1
        paths = [implementation(x, root) for x in impl.split()]
        links, results = [], []
        for ref in cases.split():
            group, case = ref.split(".")
            if group in UI:
                suite = UI[group]
                check(browser[suite][case] == 1, ref)
                manifest = f"browser/{suite}.json"
                test_file = f"backend/tools/{suite}.py"
                state = "通过"
                ui_cases.add(ref)
            else:
                suite = "com.example.sms." + GROUPS[group]
                check(tests[suite, case] == 1, ref)
                manifest = "JUnit.json"
                test_file = "backend/src/test/java/" + suite.replace(".", "/") + ".java"
                state = "收录"
                java_cases.add(ref)
            if (root / "backend/tools").is_dir() and (root / "backend/src/test/java").is_dir():
                source = text(root / test_file)
                check(re.search(r"\b(?:def|void)\s+" + re.escape(case.split("[",1)[0]) + r"\s*\(", source), ref)
            seconds = float(times[suite, case])
            check(math.isfinite(seconds) and seconds >= 0, ref)
            results.append(dict(manifest=manifest, suite=suite, case=case, result=state,
                                testFile=test_file, seconds=seconds))
            links.append(f"[{group}.{case}](../{manifest}) {state}")
        rows.append(dict(index=index, story=story, title=title, paragraphs=[int(p),int(p)+2],
                         implementation=paths, evidence=results, scope=status, note=note))
        lines.append(f"| {index:02} | {story} {title}<br>¶{p}–{int(p)+2} | " +
                     "<br>".join('`' + path.removeprefix(JAVA).removeprefix(JS) + '`' for path in paths)
                     + " | " + "<br>".join(links) + f" | **{status}**　{note} |")
    check(len(set(names)) == 26 and names.count("S20") == 2 and "S26" not in names, "numbering")
    check(records[21]["source"] == records[22]["source"], "S20 duplication")
    counts = "、".join(f"{k} {n} 条" for k, n in scope.items())
    result = dict(round=folder.name, distribution=digest, counts=dict(scope),
                  uniqueJUnit=len(java_cases), uniqueBrowser=len(ui_cases), stories=rows)
    doc = f"""# {folder.name} · 附件三用户故事与测试对照

下表只统计 JUnit 与 23 组浏览器套件。第十三轮的独立补测包括[登录与跳转 S01a、01b、02](../entry/README.md)、[班级与课程 S05、07、11、12、14](../catalog/README.md)、[双标签 S16、18](../concurrent/README.md)、[成绩 S17、19、22、25](../grades/README.md)、[学生 S21、24](../student/README.md)。S10 和 S22 在本轮已增加四种宽度的逐课断言，另有[六种宽度、两版本的浏览器对照](../views/README.md)。[首测与复验](../first-run/README.md)和[看板受压测试](../diagnostics/README.md)分开统计。

附件三有 27 条正文、26 个不同编号。按正文顺序统计，{counts}。S20 原样出现两次，两行共用同一证据。S21 排在 S13 前。S23 仍挂起，现版的课程纠错功能单独列出。此表不据此推定教师评定。

**编号分歧**　附件三没有 S26 正文。附件二《产品待办列表》第 33 段写“S26 转班之后（BR05）”，可查 S13 的转班测试。《系统页面设计详情/页面划分-方案与依据.md》第 35 行把 S26 写成区分已通过与未通过，参见附件三 S25。两种解释均不补号。

**读表**　¶ 从 Word 正文第一段起算，包含标题、故事和验收条件。[原文三段](original.json)逐条保留。[结果明细](results.json)给出完整实现路径、测试文件、用例名和耗时。Java 路径以 `{JAVA}` 开始，脚本路径以 `{JS}` 开始，# 后为方法或函数。

**证据范围**　按用例去重，共 {len(java_cases)} 条 [JUnit 记录](../JUnit.json)和 {len(ui_cases)} 条浏览器通过记录，含挂起项的现版对照。JUnit 清单只列类名、方法与时间，故逐例标“收录”。浏览器逐例要求 passed，且整套完成、退出码为零、发行包摘要一致。“直接覆盖”表示所列断言对应主要验收条件，可使用等价样本。“部分覆盖”指出实现差异或尚未验证的条件。测试结果与原需求符合程度分别记录。

| 顺序 | 原编号、标题与段落 | 实现位置 | 用例和执行记录 | 对照结论 |
|---|---|---|---|---|
""" + "\n".join(lines) + """

## 复核与更新

在本目录用 Python 3.10 以上执行 `python -B -X utf8 trace.py`。默认只读，核对上级目录的 JUnit.json 和 browser 清单，再逐字比对结果。更换同结构的测试记录后，用 `python -B -X utf8 trace.py --update` 更新本页与 results.json。脚本不重新运行测试，覆盖判断由人工核对后维护在 [mapping.txt](mapping.txt)。可用 `--round` 指向验收轮次目录，用 `--root` 指向项目根目录。

原项目在场时核对原文、编号分歧及源码符号。只有交付包时可按随附段落和清单复算。以下缩写对应测试类或浏览器脚本。

""" + "\n".join(f"- {key}　{value}" for key, value in {**GROUPS, **UI}.items()) + "\n"
    for name, value in [("README.md", doc), ("results.json", json.dumps(result, ensure_ascii=False, indent=2)+"\n")]:
        path = HERE / name
        if args.update:
            path.write_text(value, encoding="utf8", newline="\n")
        else:
            check(path.read_text(encoding="utf8") == value, name)
    print(folder.name, len(rows), counts, len(java_cases), len(ui_cases), digest)


if __name__ == "__main__":
    main()
