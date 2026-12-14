# -*- coding: utf-8 -*-
"""依据（溯源）自测：每条回答都要有可核对原文 + 出处；无依据要有说明。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

fails = 0
NEED_QUOTE = {"report", "db", "audited", "lexicon", "intervention"}


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"{'PASS' if cond else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))


CASES = [
    ("A 类解读", A, None, True),
    ("风险系数", A, "报告里的风险系数是什么？", True),
    ("我很害怕", A, "我很害怕", True),
    ("报告可靠吗", A, "这份报告的结论可靠吗", True),
    ("多久复查", A, "多久复查一次", True),
    ("B 类解读", B, None, True),
    ("药物下钻", B, "呋塞米为什么是谨慎用药", True),
    ("药物清单", B, "有哪些药要谨慎使用", True),
    ("位点解释", B, "rs1057910 是什么", True),
    ("基因解释", B, "CYP2C19基因有什么作用", True),
    ("剂量拒答", B, "我该怎么吃药", False),
    ("诊断拒答", B, "我是不是要心梗了", False),
    ("寒暄", B, "你好", False),
    ("澄清", B, "这个怎么样", False),
]

for name, ir, q, need_ev in CASES:
    env = conversation.converse(ir, conversation.new_session(), q) if q else engine.interpret(ir)
    env = engine.enrich_evidence(env, ir)
    ev = env.get("evidence") or []
    print(f"\n== {name} ==  {env['answer_type']}/{env['template']} 依据 {len(ev)} 条")
    if need_ev:
        check(len(ev) >= 1, "有依据")
        for e in ev:
            print(f"   [{e.get('source')}] {e.get('locator')}")
            print(f"      引用: {(e.get('quote') or '')[:80]}")
            check(bool(e.get("quote")), f"依据 {e.get('id')} 有原文引用")
            check(bool(e.get("locator")), f"依据 {e.get('id')} 有出处")
            check(e.get("kind") in NEED_QUOTE, f"依据 {e.get('id')} 来源类型合法", e.get("kind"))
            if e.get("kind") == "report":
                check(bool(e.get("open", {}).get("page")), f"依据 {e.get('id')} 可跳转页码")
    else:
        check(len(ev) == 0, "无依据（符合预期）")
        check(bool(env.get("basis_note")), "无依据时有说明", (env.get("basis_note") or "")[:40])

print("\n== 依据来源分布 ==")
from collections import Counter
cnt = Counter()
for _, ir, q, _ in CASES:
    env = conversation.converse(ir, conversation.new_session(), q) if q else engine.interpret(ir)
    for e in engine.enrich_evidence(env, ir).get("evidence") or []:
        cnt[e.get("source")] += 1
print("  ", dict(cnt))

print("\nfailures:", fails)
