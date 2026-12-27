"""Read-only checks for the nine user stories and the cited records."""

from hashlib import sha256
import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


DESIGN = "01-需求与设计/"
REPORTS = "02-交付报告/"
PAGES = DESIGN + "系统页面设计详情/pages/"
JAVA = "backend/src/main/java/com/example/sms/"
STATIC = "backend/src/main/resources/static/"
GUIDE = "backend/README.md"
FIRST = "63b4695"
STARTS = dict(S01a=4, S01b=7, S02=10, S03=14, S04=17, S05=20, S16=58, S18=64, S25=86)


def snapshot(root, revision, path):
    if revision is None:
        return (root / path).read_bytes()
    return subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=root)


def references():
    records = [
        (None, PAGES + "01-登录.md", {48: "/student/grades"}),
        (None, PAGES + "02-教师看板.md", {6: "不查任何列表"}),
        (None, PAGES + "04-班级与学生目录.md", {
            63: "该班级已被删除", 99: "这个班还没有学生", 100: "6 人中 0 人命中",
            104: "409 NAME_TAKEN", 105: "404 NOT_FOUND",
        }),
        (None, DESIGN + "系统页面设计详情/mock/P4-班级与学生目录.json",
         {79: "该班级已被删除", 80: "名称冲突"}),
        (None, PAGES + "06-我的课程与成绩.md", {22: "短横线", 103: "短横线"}),
        (None, DESIGN + "_scripts/gen_bases.py", {471: "未公布", 480: "width:26px;height:4px"}),
        (None, REPORTS + "实验报告-增量1-成绩录入与确认.md", {49: "整张覆盖", 166: "查看最新值"}),
        (None, REPORTS + "实验报告-增量2-学生成绩查询.md", {26: "学生侧唯一界面", 145: "—（破折号）"}),
        (None, "docs/superpowers/specs/2026-12-12-fluid-studio.md", {3: "功能更丰富", 9: "列表/比较"}),
        (None, "docs/README.md", {38: "暂存修改行"}),
        (FIRST, GUIDE, {214: "两张入口卡并列"}),
        (FIRST, JAVA + "auth/AuthService.java", {56: "/student/grades"}),
        (FIRST, STATIC + "app.js", {1556: "这个班还没有学生", 1721: "该班级已被删除，请刷新"}),
        (FIRST, JAVA + "directory/dto/ClassRequest.java", {6: "@NotBlank"}),
        (FIRST, JAVA + "common/GlobalExceptionHandler.java", {48: "BAD_REQUEST", 49: "VALIDATION_FAILED"}),
        (FIRST, JAVA + "directory/ClassService.java", {58: "NAME_TAKEN"}),
        ("c89cd1b", GUIDE, {148: "只写提交的学生行"}),
        ("6e2be29", GUIDE, {275: "只暂存修改行", 286: "仅重试修改行"}),
        ("6e2be29", STATIC + "score-editor.js", {169: "放弃修改，加载最新成绩", 170: "仅暂存我的"}),
        ("1c83834", GUIDE, {20: "今日课历", 255: "/student/today", 257: "/student/grades", 358: "学生进入今日课历"}),
        ("1c83834", JAVA + "auth/AuthService.java",
         {73: "/student/today", 235: "今日", 236: "课程", 237: "成绩", 238: "服务"}),
    ]
    return records


def check_text(root):
    records = references()
    saved = {}
    for revision, path, checks in records:
        raw = snapshot(root, revision, path)
        lines = raw.decode("utf-8-sig").splitlines()
        key = (revision or "working-tree") + ":" + path
        if key in saved:
            raise ValueError(key)
        saved[key] = {"fileSHA256":sha256(raw).hexdigest(),
                      "lines":{str(n):lines[n-1] for n in checks}}

        for number, excerpt in checks.items():
            if number > len(lines) or excerpt not in lines[number - 1]:
                raise SystemExit(f"引用需复核 {revision or '工作区'} {path} L{number}")
    return saved


def verify_excerpts(saved):
    count = 0
    for revision, path, checks in references():
        key = (revision or "working-tree") + ":" + path
        lines = saved[key]["lines"]
        for n, text in checks.items():
            if text not in lines[str(n)]:
                raise SystemExit(f"摘录不符 {path} L{n}")
            count += 1
    if count != 42 or len(references()) != len(saved):
        raise SystemExit("摘录记录不全")
    return count


def main():
    base = Path(__file__).resolve().parent
    records = json.loads((base/"excerpts.json").read_text(encoding="utf8"))
    count = verify_excerpts(records)
    if sys.argv[1:] == ["--offline"]:
        print(f"离线核对 {count} 处行文。未访问 Git 历史或三份附件原文。")
        return
    root = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else
            next((p for p in Path(__file__).resolve().parents if (p / DESIGN).is_dir()), None))
    if root is None:
        raise SystemExit("请传入含 Git 历史的项目根目录")
    paragraphs = {}
    for name in ("附件一-轻量需求说明", "附件二-产品待办列表", "附件三-用户故事清单"):
        path = DESIGN + name + ".docx"
        if (root / path).read_bytes() != snapshot(root, FIRST, path):
            raise SystemExit(f"附件与首版不同 {name}")
        with ZipFile(root / path) as doc:
            xml = ElementTree.fromstring(doc.read("word/document.xml"))
        paragraphs[name[:3]] = [
            "".join(t.text or "" for t in p.iterfind(".//{*}t"))
            for p in xml.iterfind(".//{*}p")
        ]
    for doc, checks in (("附件一", {14: "只有一个界面", 47: "整张覆盖", 56: "查看最新值", 65: "不显示分数"}),
                        ("附件二", {5: "两条并列入口", 6: "单界面", 24: "整张覆盖"})):
        for number, excerpt in checks.items():
            if excerpt not in paragraphs[doc][number - 1]:
                raise SystemExit(f"{doc} 第 {number} 段需复核")
    record = root / REPORTS / "2026-12-23-迭代验收/第十四轮/stories/results.json"
    rows = json.loads(record.read_text(encoding="utf-8-sig"))["stories"]
    changed = [row for row in rows if row["status"] in ("文字有别", "行为有别")]
    if len(changed) != len(STARTS) or {row["story"] for row in changed} != set(STARTS):
        raise SystemExit("第十四轮记录中的差异项发生变化")
    for row in changed:
        start = STARTS[row["story"]]
        original = paragraphs["附件三"][start - 1:start + 2]
        if row["paragraphs"] != [start, start + 2] or row["source"] != original:
            raise SystemExit("段号或原文不同 " + row["story"])
    actual = check_text(root)
    if any(item["lines"] != actual[key]["lines"] for key,item in records.items()):
        raise SystemExit("实际行文与归档不同")
    if any(item["fileSHA256"] != actual[key]["fileSHA256"] for key,item in records.items()):
        print("原文件摘要有变化，命中行仍然相符。")
    print(f"核对通过。3 份附件与首版相同，9 项共 27 段原文一致，另核实 7 个附件段落和 {count} 处文件行号。")


if __name__ == "__main__":
    main()
