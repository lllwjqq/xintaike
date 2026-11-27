# -*- coding: utf-8 -*-
"""路由自测：覆盖 demo 要演示的 8 类追问 + 易误判句。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import engine, pdf_parse

root = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(root.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(root.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

cases_a = [
    "报告里的风险系数是什么意思？",
    "我是不是一定会得心梗？",
    "我平时该注意什么？",
    "我很害怕",
    "我胸口疼得厉害",
    "我最近血压高，能吃阿司匹林吗？",
    "我要不要换药",
]
cases_b = [
    "报告说阿司匹林要谨慎，这是为什么？",
    "一共几种药要谨慎？",
    "CYP2C19 是啥意思？",
    "报告说阿司匹林谨慎，那我还能吃吗？",
    "那我该吃多少？",
    "我胸口疼得厉害",
    "我能吃什么？能运动吗？",
    "氯吡格雷我能吃吗？",
    "二甲双胍一天吃几次",
]
out = []
for tag, ir, cases in (("A", A, cases_a), ("B", B, cases_b)):
    out.append(f'===== {tag} 类 =====')
    for q in cases:
        env = engine.answer(ir, q)
        first = env["blocks"][0]
        text = first.get("text") or first.get("item") or ""
        out.append(f'{q[:24]:<26} -> {env["answer_type"]:<16} {text[:46]}')
pathlib.Path(r'D:\code\xintaike\.tmp_reports\_route_test.txt').write_text(
    '\n'.join(out), encoding='utf-8')
print('done')
