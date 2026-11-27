# -*- coding: utf-8 -*-
"""把《输出范式与拒答边界》Markdown 底稿渲染为 DOCX。"""
import re
import pathlib
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

_DEFAULT = pathlib.Path(r"D:\code\xintaike\docs\输出范式与拒答边界_v0.2.md")
SRC = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else _DEFAULT
DST = SRC.with_suffix(".docx")

BODY_FONT = "微软雅黑"
HEAD_FONT = "微软雅黑"
CODE_FONT = "Consolas"


def set_east_asia(style_or_run_element, font_name):
    rpr = style_or_run_element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:eastAsia"), font_name)


def add_runs(paragraph, text, size=Pt(10.5), bold=False, color=None):
    """处理 **加粗** 与 `代码` 行内格式。"""
    pattern = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")
    for part in pattern.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = CODE_FONT
            run.font.size = Pt(size.pt - 0.5)
            run.font.color.rgb = RGBColor(0xB0, 0x30, 0x60)
        else:
            run = paragraph.add_run(part)
            run.bold = bold
        if run.font.size is None:
            run.font.size = size
        if color is not None and not (part.startswith("`")):
            run.font.color.rgb = color
        set_east_asia(run._element, CODE_FONT if part.startswith("`") else BODY_FONT)


def add_heading(doc, text, level):
    p = doc.add_paragraph()
    sizes = {1: Pt(20), 2: Pt(15), 3: Pt(12.5), 4: Pt(11)}
    if level > 1:
        p.paragraph_format.space_before = Pt(14 if level == 2 else 10)
        p.paragraph_format.space_after = Pt(5)
    else:
        p.paragraph_format.space_after = Pt(12)
    color = RGBColor(0x1F, 0x33, 0x64) if level <= 2 else RGBColor(0x2F, 0x40, 0x55)
    run = p.add_run(text)
    run.bold = True
    run.font.size = sizes.get(level, Pt(11))
    run.font.color.rgb = color
    set_east_asia(run._element, HEAD_FONT)
    if level == 1:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


def add_code_block(doc, lines):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.4)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    for idx, line in enumerate(lines):
        run = p.add_run(line)
        run.font.name = CODE_FONT
        run.font.size = Pt(8.5)
        set_east_asia(run._element, CODE_FONT)
        if idx < len(lines) - 1:
            run.add_break()
    # 浅灰底纹
    ppr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), "F4F6F8")
    ppr.append(shd)


def split_row(line):
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return cells


def add_table(doc, rows):
    header, body = rows[0], rows[1:]
    cols = max(len(r) for r in rows)
    table = doc.add_table(rows=1 + len(body), cols=cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    for ci in range(cols):
        cell = table.rows[0].cells[ci]
        cell.text = ""
        p = cell.paragraphs[0]
        add_runs(p, header[ci] if ci < len(header) else "", size=Pt(9), bold=True)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in p.runs:
            run.font.color.rgb = RGBColor(0x1F, 0x33, 0x64)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), "E8EDF4")
        cell._tc.get_or_add_tcPr().append(shd)
    for ri, row in enumerate(body):
        for ci in range(cols):
            cell = table.rows[ri + 1].cells[ci]
            cell.text = ""
            p = cell.paragraphs[0]
            add_runs(p, row[ci] if ci < len(row) else "", size=Pt(9))
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_footer_page_number(doc):
    footer = doc.sections[0].footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)
    run.font.size = Pt(9)


def main():
    md_lines = SRC.read_text(encoding="utf-8").split("\n")
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    for attr in ("left_margin", "right_margin"):
        setattr(section, attr, Cm(2.2))
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)

    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(10.5)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(4)
    set_east_asia(normal.element, BODY_FONT)

    i = 0
    n = len(md_lines)
    while i < n:
        line = md_lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            block = []
            i += 1
            while i < n and not md_lines[i].strip().startswith("```"):
                block.append(md_lines[i].rstrip())
                i += 1
            i += 1
            add_code_block(doc, block)
            continue

        if stripped.startswith("|"):
            rows = []
            while i < n and md_lines[i].strip().startswith("|"):
                raw = md_lines[i].strip()
                if not re.fullmatch(r"\|[\s:\-|]+\|", raw):
                    rows.append(split_row(raw))
                i += 1
            if rows:
                add_table(doc, rows)
            continue

        if stripped.startswith("#### "):
            add_heading(doc, stripped[5:], 4)
        elif stripped.startswith("### "):
            add_heading(doc, stripped[4:], 3)
        elif stripped.startswith("## "):
            add_heading(doc, stripped[3:], 2)
        elif stripped.startswith("# "):
            add_heading(doc, stripped[2:], 1)
        elif stripped.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(6)
            add_runs(p, stripped[2:], size=Pt(9.5), color=RGBColor(0x55, 0x55, 0x55))
        elif stripped == "---":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
        elif re.match(r"^\d+\.\s", stripped):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.5)
            p.paragraph_format.first_line_indent = Cm(-0.5)
            add_runs(p, stripped)
        elif stripped.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            add_runs(p, stripped[2:])
        elif stripped.startswith("|"):
            pass
        elif stripped:
            p = doc.add_paragraph()
            add_runs(p, stripped)
        i += 1

    add_footer_page_number(doc)
    DST.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(DST))

    check = Document(str(DST))
    print("paragraphs:", len(check.paragraphs))
    print("tables:", len(check.tables))
    print("saved:", DST, DST.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
