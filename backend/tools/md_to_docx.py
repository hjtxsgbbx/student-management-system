"""把 Markdown 实验报告转成排好版的 .docx（A4，中文字体，表格有框线，截图按页宽缩放）。

用法：
    python tools/md_to_docx.py 实验报告-增量1-成绩录入与确认.md
    python tools/md_to_docx.py 实验报告-增量2-学生成绩查询.md
    python tools/md_to_docx.py a.md b.md          # 可一次转多份

输出：与源文件同目录、同名 .docx。

支持的语法（够用就好）：
    标题 # ## ###          → Word 标题 1/2/3
    段落 + **粗体** + `行内代码`
    管道表格 | a | b |     → 带框线的 Word 表格（首行加粗）
    ``` 代码块 ```          → 浅灰底 + Consolas
    > 引用                  → 缩进 + 灰色
    - 无序 / 1. 有序        → Word 列表
    ![alt](路径.png)       → 插入图片（按页宽缩放）
    ---                     → 忽略（不画横线）
"""
import os
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

CN_FONT = "微软雅黑"
CODE_FONT = "Consolas"
PAGE_TEXT_WIDTH_CM = 16.0

INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def set_font(run, ascii_name, east_name=None):
    run.font.name = ascii_name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), ascii_name)
    rfonts.set(qn("w:hAnsi"), ascii_name)
    rfonts.set(qn("w:eastAsia"), east_name or ascii_name)


def shade(par, fill="F4F6FA"):
    ppr = par._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)


def add_runs(par, text, size=None, color=None, bold_all=False):
    """把一段带 **粗体** / `代码` 的文本写进段落。"""
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = par.add_run(part[2:-2])
            run.bold = True
            set_font(run, CN_FONT)
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            run = par.add_run(part[1:-1])
            set_font(run, CODE_FONT)
            run.font.size = Pt(9.5)
        else:
            run = par.add_run(part)
            set_font(run, CN_FONT)
            if bold_all:
                run.bold = True
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = color


def setup_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)      # A4
    sec.top_margin = sec.bottom_margin = Cm(2.2)
    sec.left_margin = sec.right_margin = Cm(2.4)

    normal = doc.styles["Normal"]
    normal.font.name = CN_FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), CN_FONT)
    normal.paragraph_format.line_spacing = 1.4
    normal.paragraph_format.space_after = Pt(4)

    for name, size in (("Heading 1", 18), ("Heading 2", 15), ("Heading 3", 12.5)):
        st = doc.styles[name]
        st.font.name = CN_FONT
        st.font.size = Pt(size)
        st.font.color.rgb = RGBColor(0x1F, 0x33, 0x54)
        st.element.rPr.rFonts.set(qn("w:eastAsia"), CN_FONT)
    return doc


def add_table(doc, rows):
    header, body = rows[0], rows[1:]
    # 「无表头」表（首行全空，如报告开头的元信息表）：不加表头行，首列加粗当标签
    headerless = all(c.strip() == "" for c in header)

    table = doc.add_table(rows=0, cols=len(header))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    if not headerless:
        cells = table.add_row().cells
        for i, cell in enumerate(header):
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(0)
            add_runs(par, cell, size=9.5, bold_all=True)

    for row in body:
        cells = table.add_row().cells
        for i, cell in enumerate(row[: len(header)]):
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(0)
            add_runs(par, cell, size=9.5, bold_all=(headerless and i == 0))

    doc.add_paragraph()


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def convert(md_path):
    with open(md_path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    base = os.path.dirname(os.path.abspath(md_path))

    doc = setup_document()
    i = 0
    in_code = False
    code_buf = []
    stats = {"tables": 0, "images": 0, "code": 0}

    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()

        # ---------- 代码块 ----------
        if line.strip().startswith("```"):
            if in_code:
                par = doc.add_paragraph()
                par.paragraph_format.left_indent = Cm(0.3)
                par.paragraph_format.space_before = Pt(2)
                par.paragraph_format.space_after = Pt(6)
                shade(par)
                run = par.add_run("\n".join(code_buf))
                set_font(run, CODE_FONT)
                run.font.size = Pt(9)
                code_buf, in_code = [], False
                stats["code"] += 1
            else:
                in_code = True
            i += 1
            continue
        if in_code:
            code_buf.append(raw)
            i += 1
            continue

        # ---------- 图片 ----------
        m = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", line.strip())
        if m:
            alt, rel = m.group(1), m.group(2)
            path = rel if os.path.isabs(rel) else os.path.join(base, rel)
            if os.path.exists(path):
                par = doc.add_paragraph()
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                par.add_run().add_picture(path, width=Cm(PAGE_TEXT_WIDTH_CM))
                stats["images"] += 1
                if alt:
                    cap = doc.add_paragraph()
                    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    add_runs(cap, alt, size=9, color=RGBColor(0x6B, 0x77, 0x88))
            else:
                par = doc.add_paragraph()
                add_runs(par, f"[缺图：{rel}]", size=9)
            i += 1
            continue

        # ---------- 表格 ----------
        if line.strip().startswith("|") and i + 1 < len(lines) and \
                re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            rows = [split_row(line)]
            i += 2                                    # 跳过表头分隔行
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            add_table(doc, rows)
            stats["tables"] += 1
            continue

        # ---------- 标题 ----------
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            doc.add_heading("", level=min(level, 3))
            par = doc.paragraphs[-1]
            add_runs(par, text, size=None)
            i += 1
            continue

        # ---------- 分隔线 ----------
        if re.match(r"^-{3,}\s*$", line.strip()):
            i += 1
            continue

        # ---------- 引用 ----------
        if line.strip().startswith(">"):
            text = line.strip().lstrip(">").strip()
            par = doc.add_paragraph()
            par.paragraph_format.left_indent = Cm(0.5)
            par.paragraph_format.space_before = Pt(2)
            add_runs(par, text, size=10, color=RGBColor(0x4A, 0x56, 0x68))
            i += 1
            continue

        # ---------- 列表 ----------
        m = re.match(r"^\s*[-*+]\s+(.*)$", line)
        if m:
            par = doc.add_paragraph(style="List Bullet")
            par.paragraph_format.line_spacing = 1.3
            add_runs(par, m.group(1))
            i += 1
            continue
        m = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if m:
            par = doc.add_paragraph(style="List Number")
            par.paragraph_format.line_spacing = 1.3
            add_runs(par, m.group(1))
            i += 1
            continue

        # ---------- 普通段落 ----------
        if line.strip():
            par = doc.add_paragraph()
            add_runs(par, line.strip())
        i += 1

    out = os.path.splitext(md_path)[0] + ".docx"
    doc.save(out)
    print(f"{os.path.basename(md_path)} → {os.path.basename(out)}  "
          f"（表格 {stats['tables']}、截图 {stats['images']}、代码块 {stats['code']}）")
    return out


def main():
    files = sys.argv[1:]
    if not files:
        print(__doc__)
        return 1
    for f in files:
        if not os.path.exists(f):
            print("找不到:", f)
            return 1
        convert(f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
