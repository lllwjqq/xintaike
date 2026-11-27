# -*- coding: utf-8 -*-
"""交叉校验明细：未匹配 / 不一致 的具体条目，判断是库缺口还是解析问题。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
for name in ['心脑血管个体化用药基因检测（全面版）', '降压药物个体化用药基因检测']:
    ir = pdf_parse.parse_report(next(ROOT.rglob(name + '.pdf')))
    chk = ir['db_check']
    print(f"\n== {name[:20]} ==")
    print(f"   {ir['preview'].get('db_line')}")
    print(f"   不一致 {len(chk['mismatched'])}:")
    for m in chk['mismatched']:
        print(f"     {m['where']}: 报告={m['report']} DB={m['db']}")
    print(f"   库中无记录 {len(chk['unknown'])}: {chk['unknown'][:12]}")
