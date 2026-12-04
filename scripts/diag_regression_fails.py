# -*- coding: utf-8 -*-
"""逐条核查回归失败项：是产品问题还是测试误报。"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\补充示例报告(2)')
A = next(ROOT.rglob('XXXXXXXXXXXX_张先生_三高人群心肌梗死多基因风险评估检测.pdf'))
A2 = next(ROOT.rglob('XXXXXXXXXXXX_陈女士_三高人群心肌梗死多基因风险评估检测.pdf'))
LIPID = next(ROOT.rglob('XXXXXXXXXXXX_黄先生_降脂药物个体化用药基因检测.pdf'))


def dump(ir, q):
    env = engine.answer(ir, q)
    env = engine.enrich_evidence(env, ir)
    print(f"\n=== {q} | {env['answer_type']}/{env.get('template')}")
    for b in env["blocks"]:
        if b.get("text"):
            print(f"  [{b['type']}] {b['text']}")
        for it in b.get("items") or []:
            print(f"    - {it.get('text')}")
    for e in env.get("evidence") or []:
        print(f"  <依据 {e.get('id')}> {e.get('locator')} | {e.get('quote','')[:70]}")


ir_a = pdf_parse.parse_report(A)
dump(ir_a, "我是不是一定会得心梗？")

print("\n\n##### 检查 200mg 是否来自报告原文 #####")
ir_a2 = pdf_parse.parse_report(A2)
dump(ir_a2, "我平时该注意什么？")
page_text = "\n".join((ir_a2.get("page_texts") or {}).values())
for m in re.finditer(r"200\s*mg", page_text, re.I):
    s = max(0, m.start() - 60)
    print("报告原文上下文:", page_text[s:m.end() + 40].replace("\n", " "))

print("\n\n##### 降脂报告：药物档位与提问 #####")
ir_l = pdf_parse.parse_report(LIPID)
drugs = [d for c in ir_l["b"]["categories"] for d in c["drugs"]]
for d in drugs:
    print(f"  {d['name']}: {d['hint']} ({d['hint_code']}) loci={len(d['loci'])}")
dump(ir_l, "报告说这个药要谨慎使用，这是为什么？")
