# -*- coding: utf-8 -*-
"""把《前端对接说明》Markdown 转成 Word（表格/代码块/标题/列表）。"""
import pathlib
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

SRC = pathlib.Path(r'D:\code\xintaike\docs\前端对接说明_v1.0.md')
DST = pathlib.Path(r'D:\code\xintaike\docs\前端对接说明_v1.0.docx')

doc = Document()

# 页面与默认字体
for section in doc.sections:
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

normal = doc.styles['Normal']
normal.font.name = '微软雅黑'
normal.font.size = Pt(10.5)
normal.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
normal.paragraph_format.space_after = Pt(4)
normal.paragraph_format.line_spacing = 1.35

for name, size, color in (('Heading 1', 18, '1F4E5A'), ('Heading 2', 14, '1F6F7A'),
                          ('Heading 3', 12, '2E5A66')):
    st = doc.styles[name]
    st.font.name = '微软雅黑'
    st.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor.from_string(color)


def shade(paragraph, hex_fill='F2F6F8'):
    pPr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_fill)
    pPr.append(shd)


def add_code(text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.4)
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    run.font.name = 'Consolas'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Consolas')
    run.font.size = Pt(8.5)
    shade(p)
    return p


lines = SRC.read_text(encoding='utf-8').splitlines()
i = 0
while i < len(lines):
    line = lines[i]
    stripped = line.strip()

    if stripped.startswith('```'):
        i += 1
        buf = []
        while i < len(lines) and not lines[i].strip().startswith('```'):
            buf.append(lines[i])
            i += 1
        i += 1
        add_code('\n'.join(buf))
        continue

    if not stripped:
        i += 1
        continue

    m = re.match(r'^(#{1,4})\s+(.*)$', stripped)
    if m:
        level = len(m.group(1))
        text = m.group(2)
        if level == 1:
            p = doc.add_paragraph()
            run = p.add_run(text)
            run.font.size = Pt(15)
            run.font.bold = True
            run.font.color.rgb = RGBColor.from_string('1F4E5A')
            run.font.name = '微软雅黑'
            run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(2)
        else:
            doc.add_heading(text, level=min(level, 3))
        i += 1
        continue

    # 表格
    if stripped.startswith('|'):
        rows = []
        while i < len(lines) and lines[i].strip().startswith('|'):
            cells = [c.strip() for c in lines[i].strip().strip('|').split('|')]
            rows.append(cells)
            i += 1
        rows = [r for r in rows if not all(re.fullmatch(r':?-{2,}:?', c) for c in r if c)]
        if rows:
            ncols = max(len(r) for r in rows)
            table = doc.add_table(rows=0, cols=ncols)
            table.style = 'Table Grid'
            for ri, r in enumerate(rows):
                cells = table.add_row().cells
                for ci in range(ncols):
                    txt = r[ci] if ci < len(r) else ''
                    cell = cells[ci]
                    cell.text = ''
                    para = cell.paragraphs[0]
                    run = para.add_run(txt)
                    run.font.size = Pt(8.5)
                    run.font.name = '微软雅黑'
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                    if ri == 0:
                        run.font.bold = True
                        shade(para, 'E8F1F5')
        continue

    # 引用
    if stripped.startswith('>'):
        p = doc.add_paragraph()
        run = p.add_run(stripped.lstrip('> ').strip())
        run.italic = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0x5A, 0x6B, 0x74)
        p.paragraph_format.left_indent = Cm(0.4)
        i += 1
        continue

    # 列表
    m = re.match(r'^[-*]\s+(.*)$', stripped)
    if m:
        style = 'List Bullet'
        text = m.group(1)
        p = doc.add_paragraph(text, style=style)
        for run in p.runs:
            run.font.size = Pt(10)
        i += 1
        continue
    m = re.match(r'^(\d+)[.、]\s+(.*)$', stripped)
    if m:
        p = doc.add_paragraph(f'{m.group(1)}. {m.group(2)}')
        p.paragraph_format.left_indent = Cm(0.5)
        for run in p.runs:
            run.font.size = Pt(10)
        i += 1
        continue

    # 普通段落（支持 **粗体** 与 `code`）
    p = doc.add_paragraph()
    pos = 0
    for tm in re.finditer(r'\*\*(.+?)\*\*|`([^`]+)`', stripped):
        if tm.start() > pos:
            p.add_run(stripped[pos:tm.start()])
        if tm.group(1):
            r = p.add_run(tm.group(1))
            r.bold = True
        else:
            r = p.add_run(tm.group(2))
            r.font.name = 'Consolas'
            r._element.rPr.rFonts.set(qn('w:eastAsia'), 'Consolas')
            r.font.size = Pt(9.5)
        pos = tm.end()
    if pos < len(stripped):
        p.add_run(stripped[pos:])
    i += 1

doc.save(DST)
print('saved:', DST, DST.stat().st_size // 1024, 'KB')
print('paragraphs:', len(doc.paragraphs), 'tables:', len(doc.tables))
