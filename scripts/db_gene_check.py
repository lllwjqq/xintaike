# -*- coding: utf-8 -*-
"""确认数据库是否也有合并单元格（药物/基因列留空需向下填充）。"""
import pathlib
import openpyxl

DB = pathlib.Path(r'D:\code\xintaike\药物基因数据库')
wb = openpyxl.load_workbook(DB / '降压药数据库.xlsx', data_only=True, read_only=True)
it = wb.worksheets[0].iter_rows(values_only=True)
next(it, None)
print('编号 | 大类 | 分类 | 药物 | 基因 | 位点 | 突变 | 证据 | 基因型 | 结论')
for i, r in enumerate(it):
    if r and r[5] in ('rs200148', 'rs61824877'):
        print(' | '.join('' if c is None else str(c)[:14] for c in r))
