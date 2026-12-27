"""Read-only checks for the merged story table, Python 3.10+."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
INDEX = "0f93cd02df34d4907cfc2e42278374fc5f39772a986cf19da1ada1cccd073526"
OLD = "../../第十三轮/"
COLUMNS = "columns/evidence/results.json"


def require(value, detail):
    if not value:
        raise ValueError(detail)


def read(file):
    return file.read_text(encoding="utf-8-sig")


def check_file(file, expected):
    body = read(file)
    require(sha256(body.encode()).hexdigest() == expected, f"记录内容不符 {file}")
    return body


def check_word(file, original):
    with ZipFile(file) as archive:
        doc = ElementTree.fromstring(archive.read("word/document.xml"))
    paragraphs = ["".join(t.text or "" for t in p.iterfind(".//{*}t"))
                  for p in doc.findall("./{*}body/{*}p")]
    extracted = [{"paragraph": i, "source": paragraphs[i-1:i+2]}
                 for i, line in enumerate(paragraphs, 1) if re.match(r"^S\d+[ab]? ", line)]
    require(extracted == original, "附件三正文与摘录不一致")


def check_columns(archive, index):
    old, new = archive[COLUMNS], archive["../第十四轮/" + COLUMNS]
    require(old["jarSha256"] == index["distribution"] and
            new["jarSha256"] == index["columns14"], "表头实包摘要")
    for series in (old, new):
        require([s["width"] for s in series["release"]] == [320, 540, 541, 768, 1280], "宽度")
        for sample in series["release"]:
            count = 0 if series is old and sample["width"] <= 540 else 1
            require([h["label"] for h in sample["headers"]] == ["学生数", "未录入", "不及格"]
                    and all(h["byRole"] == count for h in sample["headers"]), "表头角色")
            require(len(sample["cells"]) == 12 and all(c["visible"] for c in sample["cells"]), "单元格")
    for before, after in zip(old["release"], new["release"], strict=True):
        require(before["cells"] == after["cells"], "统计格变化")


def check_tests(row, archive, jar, current):
    for test in row["tests"]:
        doc = archive[test["manifest"]]
        suite, name = test["suite"], test["case"]
        if test["manifest"] == "JUnit.json":
            require(doc["distribution"] == jar and
                    sum(t["group"] == suite and t["case"] == name for t in doc["tests"]) == 1, name)
        else:
            require(doc["sha256"] == jar and doc["complete"] is True and doc["returnCode"] == 0
                    and doc["suite"] == suite
                    and [t["state"] for t in doc["cases"] if t["case"] == name] == ["passed"], name)
    for ref in row["observations"]:
        record = archive[ref["manifest"]]
        target = record["after"] if ref["manifest"] == "views/results.json" else record
        require(target["jar"] == (current if ref["manifest"].startswith("../第十四轮/") else jar), ref)
        for key in ref["field"].split("."):
            record = record[key]
        require(record is not None, ref)


def render(index):
    summary = "、".join(f"{label} {n} 条" for label, n in index["counts"].items())
    lines = [f"""# 附件三逐条核对表

依据第十三轮业务测试和独立专项整理。第十四轮复核了小屏表头，并[用原例补测 S08 和 S13](../members/README.md)。教学数据和浏览器自动化只能说明这些样本的观察结果，不能据此推定真实课堂使用效果或教师认级。

按附件三原序共 27 条正文、26 个不同编号。{summary}。S21 位于 S13 前，S20 两段相同且共用证据。附件三没有 S26。附件二第 33 段把 S26 用于转班，页面划分文档第 35 行用于区分通过状态，可分别查 S13 和 S25，此处不补号。

**读表方法**　¶ 为 Word 正文段号。逐项符合按所列验收条件判断。行为有别包括跳转、布局、返回码及操作流程变化。文字有别单列提示语或符号差异。未实测列明缺少的样本或断言。S23 依原文挂起。各项可查[附件三原文](../../第十三轮/stories/original.json)与[合并明细](results.json)，按段号或编号搜索即可找到完整三段、实现位置、测试类、方法和专项字段。

| 故事与结论 | 附件三验收原文 | 实测与边界 | 原始记录 |
|---|---|---|---|"""]
    for row in index["stories"]:
        first, last = row["paragraphs"]
        note = row["observed"]
        if row["limit"]:
            note += "<br>**范围**　" + row["limit"]
        links = []
        for ref in row["observations"]:
            if ref["manifest"].startswith("../第十四轮/"):
                links.append("[第十四轮 · " + ref["field"] + "](../members/evidence/results.json)")
                continue
            group = ref["manifest"].split("/")[0]
            links.append(f'[{group} · {ref["field"]}]({OLD}{ref["manifest"]})')
        for test in row["tests"]:
            path = test["manifest"]
            label = "JUnit" if path == "JUnit.json" else test["suite"].removesuffix("_test")
            link = f"[{label}]({OLD}{path})"
            if link not in links:
                links.append(link)
        lines.append(f'| {row["source"][0]}<br>¶{first}–{last}<br>**{row["status"]}** | '
                     f'{row["source"][2]} | '
                     f'{note} | {"<br>".join(links)} |')
    lines.append("""
## 需要区分的证据

- **S03**　浏览器用例 `test_directory_search_no_match` 先用前缀 2026010 验证 5+1 分页，再核对无匹配。空班另见 `test_directory_create_class_then_empty_state`。接口用例 `searchBySnoPrefix` 使用完整学号 2026010101。另见[共享目录及其他接口检查](../../第十三轮/smoke13.txt)。
- **S16、S18**　[双标签操作记录](../../第十三轮/concurrent/README.md)使用同一教师会话，按先后顺序提交。最新值在选择前已经显示。原文的「保留我填的 / 查看最新值」与实测两项动作不能逐字对应。
- **S17、S19、S25**　[成绩专项](../../第十三轮/grades/README.md)在隔离数据副本中为第二页准备缺分和非法旧值。S19 以普通成绩单锁定及重读为准，未验证无限期不可逆。S25 的 88.5 与[学生专项](../../第十三轮/student/README.md)的 87.5 来自不同样本。
- **执行记录**　JUnit 记录只证明清单收录对应类和方法。浏览器用例核对整套完成、退出码为零、用例通过及发行包摘要。[首次执行及复验](../../第十三轮/first-run/README.md)另列。这里的分类依据原文和所列证据人工判断。

## 第十四轮小屏表头修正

S10、S22 的三项统计数值在第十三轮已经显示。宽度不超过 540 CSS 像素时，旧样式仍会隐藏数字列表头。第十四轮在 `library.css` 为课程列表的 `th.num` 补上 `display:table-cell`，保留窄屏裁剪。`index.html` 的样式引用由 `course-stats1` 更新为 `course-stats2`。

对照[第十三轮原包](../../第十三轮/columns/evidence/results.json)和[第十四轮原包](../columns/evidence/results.json)的 `release` 字段。按名称查询「学生数、未录入、不及格」三个列头，320 和 540 像素由 0/3 恢复为 3/3，541、768、1280 像素维持 3/3。五种宽度下每次 12 个统计格均可见且两版记录一致。此项验证浏览器可访问性树，未做真人读屏测试。

## 离线核对

在本目录执行 `python -B -X utf8 verify.py`，仅需 Python 3.10 以上和相邻两轮的验收资料。脚本只读，核对原文摘录、段序、编号、用例、专项字段、记录摘要、两轮表头和本页文字。项目中有附件三时再与 Word 正文逐段比对。可用 `--base` 指定第十三轮目录，用 `--docx` 指定原文。脚本不启动应用，也不重新判定需求是否满足。
""")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=HERE / OLD)
    parser.add_argument("--docx", type=Path)
    args = parser.parse_args()
    base = args.base.resolve()
    index = json.loads(check_file(HERE / "results.json", INDEX))
    archive = {}
    for path, expected in index["sha256"].items():
        text = check_file(base / path, expected)
        if path.endswith(".json"):
            archive[path] = json.loads(text)
    original = archive["stories/original.json"]
    docx = args.docx or base.parent.parent.parent / "01-需求与设计/附件三-用户故事清单.docx"
    if args.docx or docx.is_file():
        check_word(docx, original)
        print("已核对 Word 原文")
    else:
        print("未提供 Word，仅核对归档摘录")
    rows = index["stories"]
    keys = [row["story"] for row in rows]
    require(len(keys) == 27 and len(set(keys)) == 26 and keys[21:23] == ["S20"] * 2
            and "S26" not in keys and rows[21]["source"] == rows[22]["source"], "编号")
    require(Counter(r["status"] for r in rows) == index["counts"], "分类计数")
    baseline = archive["stories/results.json"]
    require(baseline["distribution"] == index["distribution"], "基线包")
    for i, (row, src, old) in enumerate(zip(rows, original, baseline["stories"], strict=True), 1):
        p = src["paragraph"]
        require(row["source"] == src["source"] and row["index"] == i and row["paragraphs"] == [p, p+2]
                and row["story"] == old["story"] == src["source"][0].split()[0], f"段落 {p}")
        require(all({k: item[k] for k in ("manifest", "suite", "case")} in row["tests"]
                    for item in old["evidence"]), f"基线用例 {p}")
        check_tests(row, archive, index["distribution"], index["columns14"])
    check_columns(archive, index)
    page = read(HERE / "README.md")
    require(render(index) == page, "合并表与记录不一致")
    for link in set(re.findall(r"\]\(([^)]+)\)", page)):
        if link.startswith(OLD):
            target = base / link.removeprefix(OLD)
        elif link.startswith("../"):
            target = base.parent / "第十四轮" / link.removeprefix("../")
        else:
            target = HERE / link
        require(target.is_file(), f"证据链接失效 {link}")
    print("核对完成，27 条正文，26 个编号，6 组既有专项、S08 与 S13 复测、两轮列头", index["counts"])


if __name__ == "__main__":
    main()

