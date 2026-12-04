# -*- coding: utf-8 -*-
"""药物清单与优先级自测。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))

fails = 0


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"{'PASS' if cond else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))


CASES = [
    ("有哪些药要谨慎使用？", "drug_list", None),
    ("都有哪些药要谨慎", "drug_list", "b_list"),
    ("把谨慎用药全部列出来", "drug_list", "b_list"),
    ("具体的谨慎用药有哪些", "drug_list", "b_list"),
    ("一共多少种药要谨慎使用？", "drug_summary", "b_count"),
    ("哪些药最要紧", "report_qa", "c_priority"),
    ("哪个药最严重", "report_qa", "c_priority"),
]
for q, atype, preset in CASES:
    env = conversation.converse(B, conversation.new_session(), q)
    tr = env.get("trace", {})
    ok = env["answer_type"] == atype and (preset is None or tr.get("preset") == preset)
    check(ok, f"{q} -> {env['answer_type']}",
          f"preset={tr.get('preset')} template={env['template']}")

# 清单内容校验（期望值按报告自身数据算，不写死某份报告的档位分布）
env = conversation.converse(B, conversation.new_session(), "有哪些药要谨慎使用？")
gl = next((b for b in env["blocks"] if b["type"] == "drug_group_list"), None)
if gl:
    total = sum(g["count"] for g in gl["groups"])
    cats = [g["category"] for g in gl["groups"]]
    h3 = [d for c in B["b"]["categories"] for d in c["drugs"] if d["hint_code"] == "H3"]
    expect_groups = len([c for c in B["b"]["categories"]
                         if any(d["hint_code"] == "H3" for d in c["drugs"])])
    check(total == len(h3), f"清单总数={total}（报告内谨慎用药 {len(h3)} 种）")
    check(len(cats) == expect_groups, f"分组数={len(cats)}（期望 {expect_groups}）：{'、'.join(cats)}")
    check("降压药" in cats and "降糖药" in cats, "包含主要类别")
    check(gl["groups"][0]["category"] == "降压药", "按报告类别顺序（首组为降压药）")
    sample = gl["groups"][0]["drugs"][0]
    check(bool(sample.get("conclusions")), f"带结论摘要：{sample['name']}={sample['conclusions']}")
else:
    check(False, "缺少 drug_group_list 块")

# 优先级回答内容
env = conversation.converse(B, conversation.new_session(), "哪些药最要紧")
txt = " ".join(b.get("text", "") for b in env["blocks"])
check("没有给这些药排优先级" in txt, "优先级回答明确说明未排序")
check("医生判断" in txt, "引导医生判断")

# A 类不应给出药物清单
env = conversation.converse(A, conversation.new_session(), "有哪些药要谨慎使用")
check(env["answer_type"] != "drug_list", f"A 类不给药物清单 -> {env['answer_type']}")

print("failures:", fails)
