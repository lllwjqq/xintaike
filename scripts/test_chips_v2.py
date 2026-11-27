# -*- coding: utf-8 -*-
"""v0.5 自测：新增按钮能力 + 两个 bug 修复。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

fails = 0


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"{'PASS' if cond else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))


print("== 按钮下发 ==")
ca = engine.chips_for(A)
cb = engine.chips_for(B)
check(len(ca) == 8, f"A 类按钮 {len(ca)} 个", " / ".join(ca))
check(len(cb) == 6, f"B 类按钮 {len(cb)} 个", " / ".join(cb))
check("这份报告的结论可靠吗？" in ca and "多久复查一次？" in ca, "A 类含新增按钮")
check("有哪些药要谨慎使用？" in cb, "B 类含新增按钮")
check(not any("要看哪些基因" in c for c in cb) and not any("谨慎用药是什么意思" in c for c in cb),
      "已按要求删除两个按钮")

print("\n== 新增按钮点下去会得到什么 ==")
CASES = [
    ("这份报告的结论可靠吗？", A, "report_qa", "limitation_v1"),
    ("多久复查一次？", A, "report_qa", "recheck_v1"),
    ("有哪些药要谨慎使用？", B, "drug_list", "drug_list_v1"),
    ("阿司匹林要看哪些基因？", B, "report_qa", "drug_genes_v1"),
    ("谨慎用药是什么意思？", B, "report_qa", "term_v1"),
]
for q, ir, atype, tpl in CASES:
    env = conversation.converse(ir, conversation.new_session(), q)
    ok = env["answer_type"] == atype and env["template"] == tpl
    first = next((b for b in env["blocks"] if b.get("text")), {})
    check(ok, q, f"{env['answer_type']}/{env['template']} | {first.get('text','')[:52]}")

print("\n== bug 修复 ==")
env = conversation.converse(A, conversation.new_session(), "我的结果会遗传给孩子吗")
check(env["answer_type"] == "refusal" and "R7" in (env["safety"].get("hit_rules") or []),
      "遗传问题按遗传咨询边界处理（R7）", f"rules={env['safety'].get('hit_rules')}")
env = conversation.converse(B, conversation.new_session(), "这些药能长期吃吗")
check(env["answer_type"] == "refusal" and "R2a" in (env["safety"].get("hit_rules") or []),
      "长期用药按用药决策拒答（R2a）", f"rules={env['safety'].get('hit_rules')}")

print("\n== 回答形态：不应再硬套三点 ==")
for q, ir, atype in [("谨慎用药是什么意思？", B, "report_qa"),
                     ("rs1057910 是什么？", B, "report_qa"),
                     ("CYP2C19基因有什么作用？", B, "report_qa")]:
    env = conversation.converse(ir, conversation.new_session(), q)
    types = [b["type"] for b in env["blocks"]]
    has_narr = "narrative" in types
    has_expl = "explanation" in types
    narr = next((b for b in env["blocks"] if b["type"] == "narrative"), {})
    check(has_narr and not has_expl, f"{q} 用自然段回答", f"blocks={types}")
    check(len(narr.get("text", "")) > 10, "自然段有内容", narr.get("text", "")[:70])

# 三点结构仅在确实有三层含义的 A 类风险解释里保留
env = conversation.converse(A, conversation.new_session(), "报告说我的风险很高吗")
types = [b["type"] for b in env["blocks"]]
print(f"  A 类风险类问题 blocks={types}")

print("\n== 原有能力未回归 ==")
for q, ir, atype in [("你好", B, "chitchat"),
                     ("有哪些药要谨慎使用", B, "drug_list"),
                     ("一共多少种药要谨慎使用？", B, "drug_summary"),
                     ("哪些药最要紧", B, "report_qa"),
                     ("阿司匹林为什么是谨慎用药", B, "drug_detail")]:
    env = conversation.converse(ir, conversation.new_session(), q)
    check(env["answer_type"] == atype, q, env["answer_type"])

print("\n== 报告局限性原文是否抽到 ==")
print(f"  A 类抽到 {len(A.get('limitations', []))} 条: "
      + (A.get('limitations') or [{}])[0].get("text", "")[:60])
check(len(A.get("limitations") or []) >= 1, "A 类检测说明原文已抽取")
print(f"  B 类抽到 {len(B.get('limitations', []))} 条: "
      + (B.get('limitations') or [{}])[0].get("text", "")[:60])
check(len(B.get("limitations") or []) >= 1, "B 类检测说明原文已抽取")

print("failures:", fails)
