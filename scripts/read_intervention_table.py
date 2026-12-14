# -*- coding: utf-8 -*-
"""完整读取「分层干预表格」：sheet、合并单元格、每行内容。"""
import pathlib
from openpyxl import load_workbook

SRC = pathlib.Path(r'D:\code\xintaike\分层干预表格201612.xlsx')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_intervention_table.txt')

wb = load_workbook(SRC, data_only=True)
lines = []
for ws in wb.worksheets:
    lines.append(f"\n{'='*80}\nSHEET: {ws.title} | dims={ws.dimensions} | max_row={ws.max_row} max_col={ws.max_column}")
    merged = [str(r) for r in ws.merged_cells.ranges]
    lines.append(f"merged ({len(merged)}): {merged[:40]}")
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=ws.max_column):
        vals = []
        for c in row:
            v = c.value
            if v is None:
                continue
            s = str(v).replace('\n', ' / ').strip()
            if s:
                vals.append(f"{c.coordinate}={s}")
        if vals:
            lines.append(" | ".join(vals))

OUT.write_text("\n".join(lines), encoding='utf-8')
print("sheets:", [ws.title for ws in wb.worksheets])
print("lines:", len(lines))
print("out:", OUT)
