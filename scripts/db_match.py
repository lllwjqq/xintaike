# -*- coding: utf-8 -*-
"""数据库能与报告解析结果对上多少：位点级交叉校验覆盖率。"""
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import openpyxl
import pdf_parse

DB = pathlib.Path(r'D:\code\xintaike\药物基因数据库')
ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_db_match.txt')

COLS = ['编号', '大类', '分类', '药物', '基因', '位点', '染色体位置',
        '突变', '证据等级', '基因型', '等位基因', '结论']
rows = []
for f in sorted(DB.glob('*.xlsx')):
    wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    next(it, None)
    for r in it:
        if not r or not r[3] or not r[9]:
            continue
        d = dict(zip(COLS, list(r) + [None] * (12 - len(r))))
        d['来源'] = f.stem
        rows.append(d)
    wb.close()

print(f'数据库行数: {len(rows)}')

by_key = collections.defaultdict(list)
by_locus = collections.defaultdict(list)
for d in rows:
    drug = str(d['药物']).strip()
    gene = str(d['基因']).strip()
    locus = str(d['位点']).strip()
    geno = str(d['基因型']).strip()
    by_key[(drug, gene, locus, geno)].append(d)
    by_locus[(gene, locus)].append(d)

# 结论词表
concl = collections.Counter(str(d['结论']).strip() for d in rows if d['结论'])
lines = [f'数据库行数 {len(rows)}', '', '== 结论词表（按频次）==']
for k, v in concl.most_common():
    lines.append(f'  {k}  x{v}')

# 与 6 份 B 类报告比对
REPORTS = [
    '心脑血管个体化用药基因检测（全面版）',
    '心脑血管个体化用药基因检测（核心版）',
    '降压药物个体化用药基因检测',
    '降糖药物个体化用药基因检测',
    '降脂药物个体化用药基因检测',
    '抗栓药物个体化用药基因检测',
]
lines.append('')
lines.append('== 报告解析结果 vs 数据库 ==')
for name in REPORTS:
    ir = pdf_parse.parse_report(next(ROOT.rglob(name + '.pdf')))
    drugs = [d for c in ir['b']['categories'] for d in c['drugs']]
    hit = miss = mismatch = 0
    mism_samples = []
    for d in drugs:
        for loc in d['loci']:
            key = (d['name'], loc['gene'], loc['locus'], loc['genotype'])
            cands = by_key.get(key)
            if not cands:
                # 药物名可能带类别命名差异，退化为按位点基因型匹配
                cands = [x for x in by_locus.get((loc['gene'], loc['locus']), [])
                         if str(x['基因型']).strip() == loc['genotype']
                         and str(x['药物']).strip() == d['name']]
            if cands:
                db_concl = {str(x['结论']).strip() for x in cands if x['结论']}
                rep_concl = (loc['conclusion'] or loc['conclusion_raw'] or '').strip()
                if rep_concl and db_concl and rep_concl not in db_concl:
                    mismatch += 1
                    if len(mism_samples) < 3:
                        mism_samples.append(f"{d['name']}/{loc['gene']}/{loc['locus']}/{loc['genotype']}: 报告={rep_concl} DB={db_concl}")
                else:
                    hit += 1
            else:
                miss += 1
    total = hit + miss + mismatch
    lines.append(f'{name[:22]:<24} 位点 {total:>3} | 命中 {hit:>3} | 未匹配 {miss:>3} | 结论不一致 {mismatch:>2}'
                 f' | 命中率 {hit / max(total,1):.0%}')
    for s in mism_samples:
        lines.append(f'     ! {s}')

OUT.write_text('\n'.join(lines), encoding='utf-8')
print('written')
