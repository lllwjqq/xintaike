# -*- coding: utf-8 -*-
"""数据库增强回答自测。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import engine, pdf_parse
from drug_gene_db import get_db

db = get_db()
print('DB:', db.stats())

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))

print('\n预览页 DB 核对行:', B['preview'].get('db_line'))
print('DB 补全基因数:', B.get('db_gene_filled'))
print('交叉校验:', {k: (v if not isinstance(v, list) else len(v)) for k, v in B['db_check'].items()})

QS = [
    ("CYP2C19基因有什么作用？", B),
    ("rs1057910 是什么？", B),
    ("华法林要看哪些基因？", B),
    ("阿司匹林涉及哪些位点？", B),
    ("氯吡格雷我能吃吗？", B),
    ("rs9999999 是什么", B),
    ("CYP2C19基因有什么作用？", A),
]
for q, ir in QS:
    env = engine.answer(ir, q)
    first = next((b for b in env['blocks'] if b.get('text')), {})
    ex = next((b for b in env['blocks'] if b['type'] == 'explanation'), {})
    print(f'\nQ: {q}')
    print(f'   type={env["answer_type"]} template={env["template"]}')
    print(f'   首句: {first.get("text","")[:80]}')
    if ex:
        print(f'   是什么: {ex.get("what","")[:100]}')
        print(f'   您的结果: {ex.get("your_result","")[:90]}')
        print(f'   意味着: {ex.get("meaning","")[:70]}')
    ev = [e['ref'] for e in env['evidence']]
    print('   依据:', ev)
