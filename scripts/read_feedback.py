# -*- coding: utf-8 -*-
"""读取 预设问答反馈.docx：段落、表格、内嵌图片。"""
import pathlib, zipfile
from docx import Document

SRC = pathlib.Path(r'D:\code\xintaike\预设问答反馈.docx')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_feedback')
OUT.mkdir(parents=True, exist_ok=True)

doc = Document(str(SRC))
lines = []
for i, p in enumerate(doc.paragraphs):
    t = p.text.strip()
    if t:
        lines.append(f'[P{i:03d}][{p.style.name}] {t}')

lines.append('\n===== TABLES =====')
for ti, tb in enumerate(doc.tables):
    lines.append(f'--- table {ti} ({len(tb.rows)}x{len(tb.columns)}) ---')
    for r in tb.rows:
        lines.append(' | '.join(c.text.strip().replace('\n', ' / ') for c in r.cells))

# 图片
with zipfile.ZipFile(SRC) as z:
    media = [n for n in z.namelist() if n.startswith('word/media/')]
    lines.append(f'\n===== MEDIA ({len(media)}) =====')
    for n in media:
        data = z.read(n)
        ext = pathlib.Path(n).suffix
        dst = OUT / (pathlib.Path(n).stem + ext)
        dst.write_bytes(data)
        lines.append(f'{n}  {len(data)//1024} KB -> {dst.name}')

OUT.joinpath('_feedback.txt').write_text('\n'.join(lines), encoding='utf-8')
print('paras', len(doc.paragraphs), 'tables', len(doc.tables), 'media', len(media))
