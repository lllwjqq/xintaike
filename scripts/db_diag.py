# -*- coding: utf-8 -*-
"""细节诊断：未匹配位点、同键多结论、字段填充率、报告外药物覆盖。"""
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import openpyxl
import pdf_parse

DB = pathlib.Path(r'D:\code\xintaike\药物基因数据库')
ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_db_diag.txt')

COLS = ['编号', '大类', '分类', '药物', '基因', '位点', '染色体位置',
        '突变', '证据等级', '基因型', '等位基因', '结论']
rows = []
for f in sorted(DB.glob('*.xlsx')):
    wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
    it = wb.worksheets[0].iter_rows(values_only=True)
    next(it, None)
    for r in it:
        if r and r[3] and r[9]:
            d = dict(zip(COLS, list(r) + [None] * (12 - len(r))))
            d['来源'] = f.stem
            rows.append(d)
    wb.close()

L = []
L.append('== 字段填充率 ==')
total = len(rows)
for c in ('染色体位置', '突变', '证据等级', '基因型', '等位基因', '结论'):
    filled = sum(1 for d in rows if d[c] not in (None, ''))
    L.append(f'  {c}: {filled}/{total} ({filled/total:.0%})')

# 同键多结论
key2 = collections.defaultdict(set)
for d in rows:
    key2[(str(d['药物']).strip(), str(d['基因']).strip(), str(d['位点']).strip(), str(d['基因型']).strip())].add(str(d['结论']).strip())
amb = {k: v for k, v in key2.items() if len(v) > 1}
L.append('')
L.append(f'== 同一(药物,基因,位点,基因型) 对应多个结论的键: {len(amb)}/{len(key2)} ==')
for k, v in list(amb.items())[:6]:
    L.append(f'  {k[0]}/{k[1]}/{k[2]}/{k[3]} -> {v}')

# 华法林示例
L.append('')
L.append('== 华法林行（剂量类结论的写法）==')
for d in rows:
    if str(d['药物']).strip() == '华法林':
        L.append(f"  {d['基因']}/{d['位点']} 突变={d['突变']} 证据={d['证据等级']} 基因型={d['基因型']} 等位={d['等位基因']} -> {d['结论']}")

# 报告里 gene 为 '/' 的比例 & 是否能从 DB 补全
L.append('')
L.append('== 报告内基因缺失（“/”）情况 ==')
for name in ['心脑血管个体化用药基因检测（全面版）', '降压药物个体化用药基因检测']:
    ir = pdf_parse.parse_report(next(ROOT.rglob(name + '.pdf')))
    drugs = [d for c in ir['b']['categories'] for d in c['drugs']]
    alloci = [(d['name'], l) for d in drugs for l in d['loci']]
    blanks = [(dn, l['locus']) for dn, l in alloci if l['gene'] in ('', '/', None)]
    L.append(f'  {name[:18]}: 位点 {len(alloci)}，基因缺失 {len(blanks)}')
    for dn, lo in blanks[:5]:
        cands = {str(x['基因']).strip() for x in rows
                 if str(x['位点']).strip() == lo and str(x['药物']).strip() == dn}
        L.append(f'    {dn}/{lo} -> DB 候选基因 {cands or "（无记录）"}')

# 报告药物是否在 DB 中
L.append('')
L.append('== 报告药物在数据库中的覆盖 ==')
for name in ['心脑血管个体化用药基因检测（全面版）', '降压药物个体化用药基因检测',
             '降糖药物个体化用药基因检测', '降脂药物个体化用药基因检测']:
    ir = pdf_parse.parse_report(next(ROOT.rglob(name + '.pdf')))
    drugs = [d['name'] for c in ir['b']['categories'] for d in c['drugs']]
    dbdrugs = {str(d['药物']).strip() for d in rows}
    miss = [x for x in drugs if x not in dbdrugs]
    L.append(f'  {name[:18]}: 药物 {len(drugs)}，DB 未收录 {len(miss)} {miss[:6]}')

OUT.write_text('\n'.join(L), encoding='utf-8')
print('ok')
