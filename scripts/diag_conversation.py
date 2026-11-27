# -*- coding: utf-8 -*-
"""诊断当前问答的“不自然”之处（单轮 vs 多轮语境）。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))


def show(q, ir, label=""):
    env = engine.answer(ir, q)
    first = next((b for b in env["blocks"] if b.get("text")), {})
    txt = first.get("text") or f'{first.get("item","")}：{first.get("what","")}'
    types = ",".join(b["type"] for b in env["blocks"])
    print(f"\n【{label}】用户：{q}")
    print(f"  → {env['answer_type']} | {txt[:90]}")
    print(f"     blocks: {types}")


print("=" * 60)
show("你好", B, "寒暄-打招呼")
show("谢谢", B, "寒暄-道谢")
show("你是谁", B, "元问题-身份")
show("你能做什么", B, "元问题-能力")
show("这个报告准不准", B, "模糊问句")
show("嗯", B, "无信息输入")
show("我几个药要谨慎？那我还能吃阿司匹林吗？", B, "一条问两件事")
show("阿司匹林", B, "只给药名")
show("另一个呢", B, "纯指代（无上文可用）")
show("那它呢", A, "纯指代（A类）")
print("\n" + "=" * 60)
print("多轮语境（当前实现没有会话状态，第二轮无法指代）")
show("报告说阿司匹林要谨慎使用，这是为什么？", B, "第1轮")
show("那我要吃多少", B, "第2轮-指代'它'")
show("还有哪些药要谨慎", B, "第3轮-承接")
