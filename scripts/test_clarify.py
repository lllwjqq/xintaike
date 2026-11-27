# -*- coding: utf-8 -*-
"""澄清反问自测。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))

fails = 0
for q, ir, expect in [("这个怎么样", B, "clarify"),
                      ("这个报告准不准", B, "report_qa"),   # v0.5：已由"检测说明"模板接管
                      ("那个呢", A, "clarify"), ("嗯？", B, "chitchat")]:
    s = conversation.new_session()
    env = conversation.converse(ir, s, q)
    ok = env["answer_type"] == expect
    if not ok:
        fails += 1
    first = next((b for b in env["blocks"] if b.get("text")), {})
    print(f"{'PASS' if ok else 'FAIL'} | {q:<12} -> {env['answer_type']} | {first.get('text','')}")

# 第二次再问含糊的话，不应无限反问
s = conversation.new_session()
conversation.converse(B, s, "这个怎么样")
env = conversation.converse(B, s, "那个呢")
ok = env["answer_type"] != "clarify"
print(f"{'PASS' if ok else 'FAIL'} | 只反问一次 -> {env['answer_type']}")
if not ok:
    fails += 1
print("failures:", fails)
