"""文档一致性检查：只查"含义唯一、错了就是硬伤"的地方。

为什么不用"全局扫数字"：
    第一版我写的是"把文档里所有 `N 个接口` / `N 张表` 都对一遍"，结果误报一大片——
    增量二报告里"2 个接口"说的是它自己那个增量，增量一里"7 张截图"说的是它自己那 7 张，
    "JUnit 5" 还会被 `JUnit\\d+` 吃掉当成"5 个用例"。
    **一个天天误报的检查器等于没有**，所以这里改成三类定点检查：

    1. 总览表：根 README §8、后端 README §一 里那些"就是总数"的行
    2. 测试分类表：行数 = 声明的类数、各行用例数之和 = 声明的总数
       （这条上一轮手工抓出过一个重复行：数字对、行数错）
    3. 图片引用：每份报告里 `![](实验报告截图/xxx.png)` 必须真的存在

用法（在 backend/ 下）：
    python tools/check_docs.py
    python tools/check_docs.py --extra 某文档.md

退出码：全部一致 0，有问题 1。
"""
import argparse
import os
import re
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(TOOLS)
PROJECT = os.path.dirname(BACKEND)

ROOT_README = os.path.join(PROJECT, "README.md")
BK_README = os.path.join(BACKEND, "README.md")
REPORTS_DIR = os.path.join(PROJECT, "02-交付报告")
REPORT1 = os.path.join(REPORTS_DIR, "实验报告-增量1-成绩录入与确认.md")
REPORT2 = os.path.join(REPORTS_DIR, "实验报告-增量2-学生成绩查询.md")
FINAL_DEMO = os.path.join(REPORTS_DIR, "期末演示.md")


# ---------------- 代码侧真实数字 ----------------
def walk_java(root):
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith(".java"):
                yield os.path.join(dirpath, f)


def count_in(path, pattern):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return sum(len(re.findall(pattern, line)) for line in fh)


def truth():
    main = os.path.join(BACKEND, "src", "main", "java")
    endpoints = sum(count_in(p, r"@(Get|Post|Put|Patch|Delete)Mapping")
                    for p in walk_java(main) if p.endswith("Controller.java"))
    return {
        "接口": endpoints,
        "数据表": count_in(os.path.join(BACKEND, "src", "main", "resources", "db", "h2",
                                        "schema.sql"), r"CREATE TABLE"),
        "Java 类": sum(1 for _ in walk_java(main)),
        "Mapper": len([f for f in os.listdir(os.path.join(BACKEND, "src", "main",
                                                          "resources", "mapper"))
                       if f.endswith(".xml")]),
        "用例": sum(count_in(p, r"@Test\b") for p in walk_java(os.path.join(BACKEND, "src", "test"))
                   if not p.endswith("ApiTestSupport.java")),
    }


# ---------------- 检查 1：总览表 ----------------
def check_summary_table(path, facts, problems):
    """总览表里形如 `| 接口 | 22 个端点全部实现… |` 的行，取其首个数字与真实值比对。"""
    if not os.path.exists(path):
        return
    labels = {"接口": "接口", "数据表": "数据表", "Java 类": "Java 类", "Mapper": "Mapper"}
    rel = os.path.relpath(path, PROJECT)
    with open(path, encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            m = re.match(r"\|\s*([^|]{1,12}?)\s*\|\s*(.*)$", line.strip())
            if not m:
                continue
            label, rest = m.group(1), m.group(2)
            key = labels.get(label)
            if not key:
                continue
            num = re.search(r"(\d+)", rest)
            if not num:
                continue
            got = int(num.group(1))
            if got != facts[key]:
                problems.append((rel, lineno, f"{label}", got, facts[key], line.strip()[:52]))


# ---------------- 检查 2：测试分类表 ----------------
def check_test_table(path, facts, problems):
    """`**86 个用例，0 失败**，分 7 个测试类` + 一张每行一个测试类的表，三者必须自洽。"""
    if not os.path.exists(path):
        return
    rel = os.path.relpath(path, PROJECT)
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()

    stated_total = stated_classes = total_line = None
    for i, line in enumerate(lines, 1):
        m = re.search(r"\*\*(\d+) 个用例[^*]*\*\*.{0,12}分\s*(\d+)\s*个测试类", line)
        if m:
            stated_total, stated_classes, total_line = int(m.group(1)), int(m.group(2)), i
            break
    if stated_total is None:
        return

    rows = []
    for i, line in enumerate(lines[total_line:], total_line + 1):
        m = re.match(r"\|\s*`(\w+Test)`\s*\|\s*(\d+)\s*\|", line.strip())
        if m:
            rows.append((m.group(1), int(m.group(2)), i))
        elif line.strip().startswith("|") is False and rows:
            break

    if not rows:
        problems.append((rel, total_line, "测试分类表", 0, stated_classes, "没解析到表格行"))
        return

    if len(rows) != stated_classes:
        problems.append((rel, total_line, "测试类行数", len(rows), stated_classes,
                         "表的行数与声明的类数不符（可能重复或遗漏）"))
    s = sum(n for _, n, _ in rows)
    if s != stated_total:
        problems.append((rel, total_line, "用例数之和", s, stated_total, "各行相加与声明总数不符"))
    if stated_total != facts["用例"]:
        problems.append((rel, total_line, "用例总数", stated_total, facts["用例"],
                         "声明的总数与代码里 @Test 数量不符"))
    # 重复类名
    names = [n for n, _, _ in rows]
    dupes = {n for n in names if names.count(n) > 1}
    for d in dupes:
        line = next(l for n, _, l in rows if n == d)
        problems.append((rel, line, "重复行", 0, 1, f"{d} 在表里出现了多次"))


# ---------------- 检查 3：图片引用 ----------------
def check_images(path, problems):
    if not os.path.exists(path):
        return
    rel = os.path.relpath(path, PROJECT)
    base = os.path.dirname(path)
    n = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", line):
                target = m.group(1).strip()
                p = target if os.path.isabs(target) else os.path.join(base, target)
                n += 1
                if not os.path.exists(p):
                    problems.append((rel, lineno, "缺图", 0, 1, target))
    print(f"  {rel}: 引用 {n} 张图片")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", action="append", default=[], help="额外检查（图片引用）的文件")
    args = ap.parse_args()

    facts = truth()
    print("=== 代码里的真实数字 ===")
    for k, v in facts.items():
        print(f"  {k:>6}: {v}")

    problems = []

    print("\n=== 1) 总览表 ===")
    for doc in (ROOT_README, BK_README):
        check_summary_table(doc, facts, problems)
    print("  已检查根 README 与后端 README")

    print("\n=== 2) 测试分类表（行数/求和/重复行）===")
    check_test_table(BK_README, facts, problems)
    print("  已检查" if not problems else "  发现问题，见下")

    print("\n=== 3) 图片引用 ===")
    for doc in (ROOT_README, REPORT1, REPORT2, FINAL_DEMO):
        check_images(doc, problems)
    for extra in args.extra:
        check_images(os.path.abspath(extra), problems)

    print("\n" + "=" * 60)
    if not problems:
        print("  全部一致 ✔")
        return 0
    print(f"  发现 {len(problems)} 个问题：\n")
    print(f"  {'文件':<32}{'行':>5}  {'项':<12}{'写的':>5}{'应为':>6}   片段")
    for rel, lineno, label, got, want, snippet in problems:
        print(f"  {rel:<32}{lineno:>5}  {label:<12}{got:>5}{want:>6}   {snippet[:30]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
