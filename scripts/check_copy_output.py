# -*- coding: utf-8 -*-
"""检查审定后的关键输出文本：B 类汇总的“意味着”、拆问法的引导句。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

print('=== B 类汇总里的“重点解释” ===')
env = engine.interpret(B)
for b in env['blocks']:
    if b['type'] == 'explanation':
        print(f"  {b['item']}: 意味着={b['meaning']}")

print('\n=== 拆问法（能不能吃）===')
for drug in ('阿司匹林', '呋塞米', '华法林', '特拉唑嗪'):
    q = f'报告提示{drug}要谨慎使用，那我还能吃吗？'
    e = engine.answer(B, q)
    g = [b for b in e['blocks'] if b['type'] == 'guidance']
    print(f'  {drug}: {g[0]["text"] if g else "（无引导块）"}')

print('\n=== “意味着” 抽样（谨慎用药前 8 个） ===')
d = [x for c in B['b']['categories'] for x in c['drugs'] if x['hint_code'] == 'H3'][:8]
for x in d:
    print(f"  {x['name']}: {engine.conclusion_summary(x)}")
