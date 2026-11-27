# -*- coding: utf-8 -*-
"""盘点药物基因数据库：sheet、表头、行数、样例。"""
import pathlib
import openpyxl

ROOT = pathlib.Path(r'D:\code\xintaike\药物基因数据库')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_db_profile.txt')

lines = []
for f in sorted(ROOT.glob('*.xlsx')):
    wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
    lines.append(f'\n===== {f.name}  sheets={wb.sheetnames} =====')
    for ws in wb.worksheets:
        lines.append(f'-- sheet: {ws.title}  dims={ws.max_row}x{ws.max_column}')
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            rows.append(row)
            if i >= 4:
                break
        if rows:
            lines.append('   header: ' + ' | '.join('' if c is None else str(c).replace('\n', '/')[:24] for c in rows[0]))
            for r in rows[1:3]:
                lines.append('   sample: ' + ' | '.join('' if c is None else str(c).replace('\n', '/')[:24] for c in r))
    wb.close()

OUT.write_text('\n'.join(lines), encoding='utf-8')
print('ok', OUT.stat().st_size)
