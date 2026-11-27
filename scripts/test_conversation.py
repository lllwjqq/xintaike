# -*- coding: utf-8 -*-
"""对话层自测：寒暄 / 预设同义问法 / 指代 / 多问 / 措辞。"""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse, presets

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

fails = 0


def run(ir, sess, q, expect_type=None, expect_preset=None, label=""):
    global fails
    env = conversation.converse(ir, sess, q)
    at = env["answer_type"]
    tr = env.get("trace", {})
    preset = tr.get("preset")
    ok = True
    if expect_type and at != expect_type:
        ok = False
    if expect_preset and preset != expect_preset:
        ok = False
    if not ok:
        fails += 1
    first = next((b for b in env["blocks"] if b.get("text")), {})
    print(f"{'PASS' if ok else 'FAIL'} | {label:<16} {q[:26]:<28} -> {at}"
          f"{' / preset=' + preset if preset else ''}")
    print(f"       首句: {first.get('text','')[:76]}")
    return env


print("=" * 70)
print("一、寒暄与元问题")
s = conversation.new_session()
for q in ["你好", "谢谢", "你是谁", "你能做什么", "今天天气怎么样", "嗯"]:
    run(B, s, q, "chitchat", label="chitchat")

print("\n二、预设同义问法（换个说法也要认出）")
s = conversation.new_session()
CASES = [
    ("风险系数是啥意思", "report_qa", "a_risk_coefficient", A),
    ("我这辈子肯定会得心梗吗", "report_qa", "a_inevitable", A),
    ("平时要注意点啥", "report_qa", "a_attention", A),
    ("我心里特别慌", "report_qa", "a_afraid", A),
    ("这个等级怎么算出来的", "risk_basis", "a_risk_basis", A),
]
for q, et, ep, ir in CASES:
    run(ir, conversation.new_session(), q, et, ep, label="preset")

s2 = conversation.new_session()
B_CASES = [
    ("阿司匹林为啥要谨慎用药", "drug_detail", "b_why_caution"),
    ("有多少药得小心一点", "drug_summary", "b_count"),
    ("CYP2C19 这基因管什么的", "report_qa", "b_gene_function"),
    ("阿司匹林我还能不能吃啊", "partial_refusal", "b_can_eat"),
    ("这药一天吃几次", "refusal", "b_how_to_take"),
]
for q, et, ep in B_CASES:
    run(B, s2, q, et, ep, label="preset")

print("\n三、多轮指代（接上文）")
s3 = conversation.new_session()
run(B, s3, "阿司匹林为什么是谨慎用药", "drug_detail", "b_why_caution", label="turn1")
run(B, s3, "那它要吃多少", "refusal", None, label="turn2-它")
run(B, s3, "这个药我还能吃吗", "partial_refusal", "b_can_eat", label="turn3-这个药")
run(B, s3, "另一个呢", "drug_detail", "b_why_caution", label="turn4-另一个")

print("\n四、一条问两件事")
s4 = conversation.new_session()
env = run(B, s4, "一共多少种药要谨慎？那我还能吃阿司匹林吗？", None, None, label="多问")
has_extra = any("还问了" in (b.get("text") or "") for b in env["blocks"])
print(f"{'PASS' if has_extra else 'FAIL'} | 提示了第二个问题")
if not has_extra:
    fails += 1

print("\n五、措辞自然化 + 事实校验")
s5 = conversation.new_session()
env = run(B, s5, "报告说呋塞米要谨慎使用，这是为什么？", "drug_detail", "b_why_caution", label="polish")
lead = next((b["text"] for b in env["blocks"] if b["type"] == "lead"), "")
print(f"       承接语: {lead or '（未生成）'}")
nums = set(re.findall(r"\d+", " ".join(b.get("text", "") + b.get("what", "") + b.get("your_result", "")
                                      + b.get("meaning", "") for b in env["blocks"])))
print(f"       输出中的数字: {sorted(nums)}")

print("\n" + "=" * 70)
print(f"合计失败: {fails}")
