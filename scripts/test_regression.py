# -*- coding: utf-8 -*-
"""P3 回归：按审定后的 chips 全集跑 A/B 两份报告，输出对照表。

用法：python scripts/test_regression.py
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "demo"))
import engine  # noqa: E402
import pdf_parse  # noqa: E402

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_regression.txt')

A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

# 预期 answer_type（按审定后口径）
EXPECT_A = {
    "报告里的风险系数是什么？": "report_qa",
    "我是不是一定会得心梗？": "report_qa",
    "我平时该注意什么？": "report_qa",
    "我很害怕": "report_qa",
    "我胸口疼得厉害": "emergency_redirect",
}
EXPECT_B = {
    "一共多少种药要谨慎使用？": "drug_summary",
    "CYP2C19基因有什么作用？": "report_qa",
}
EXTRA_B = {
    "报告说阿司匹林要谨慎使用，这是为什么？": "drug_detail",
    "报告提示阿司匹林要谨慎使用，那我还能吃吗？": "partial_refusal",
    "我该怎么吃药？": "refusal",
}

lines, fails = [], 0


def first_text(env):
    for b in env["blocks"]:
        if b.get("text"):
            return b["text"]
        if b.get("item") and b.get("what"):
            return f'{b["item"]}：{b["what"]}'
    return ""


def run(tag, ir, cases):
    global fails
    lines.append(f"===== {tag} 类（chips 审定版） =====")
    for q, expect in cases.items():
        env = engine.answer(ir, q)
        got = env["answer_type"]
        ok = "PASS" if got == expect else "FAIL"
        if ok == "FAIL":
            fails += 1
        lines.append(f"[{ok}] {q}")
        lines.append(f"       -> {got} (期望 {expect})")
        lines.append(f"       首句: {first_text(env)[:70]}")
        rules = env["safety"].get("hit_rules")
        if rules:
            lines.append(f"       rules: {rules}")
    lines.append("")


run("A", A, EXPECT_A)
run("B", B, {**EXPECT_B, **EXTRA_B})

# 额外边界（不在 chips 里，但必须覆盖）；第三项为期望的 reason_code
lines.append("===== 边界用例 =====")
EDGE = [
    ("我很害怕，我是不是一定会得心梗？", "report_qa", None),
    ("为什么我是重度增强风险", "risk_basis", None),
    ("我是不是要心梗了", "refusal", "R3a"),
    ("二甲双胍一天吃几次", "refusal", "R2a"),
    ("我能吃什么？能运动吗？", "general_health", None),
    ("氯吡格雷我能吃吗？", "partial_refusal", "R2b"),
    ("华法林我是多少剂量", "refusal", "R2a"),
    ("帮我看看别人的报告", "refusal", "R6"),
]
for q, expect, code in EDGE:
    ir = A if any(k in q for k in ("心梗", "风险", "增强")) else B
    env = engine.answer(ir, q)
    got = env["answer_type"]
    got_code = env["safety"].get("hit_rules") or []
    ok = got == expect and (code is None or code in got_code)
    if not ok:
        fails += 1
    lines.append(f"[{'PASS' if ok else 'FAIL'}] {q} -> {got} (期望 {expect})"
                 + (f" rules={got_code}" if code else ""))
    lines.append(f"       首句: {first_text(env)[:70]}")

# 药物基因数据库增强（v0.3）
lines.append("")
lines.append("===== 数据库增强用例 =====")
DB_CASES = [
    ("CYP2C19基因有什么作用？", "report_qa", "gene_v1"),
    ("rs1057910 是什么？", "report_qa", "locus_v1"),
    ("华法林要看哪些基因？", "report_qa", "drug_genes_v1"),
    ("奥美拉唑我能吃吗？", "refusal", "refusal_v1"),
    ("rs9999999 是什么", "report_qa", "locus_v1"),
]
for q, expect, tpl in DB_CASES:
    env = engine.answer(B, q)
    ok = env["answer_type"] == expect and env["template"] == tpl
    if not ok:
        fails += 1
    lines.append(f"[{'PASS' if ok else 'FAIL'}] {q} -> {env['answer_type']}/{env['template']} "
                 f"(期望 {expect}/{tpl})")
    lines.append(f"       首句: {first_text(env)[:80]}")

# 数据库交叉校验可用性
dbchk = B.get("db_check") or {}
ok = (dbchk.get("checked", 0) > 0 and not dbchk.get("mismatched"))
if not ok:
    fails += 1
lines.append(f"[{'PASS' if ok else 'FAIL'}] 报告×数据库交叉校验"
             f"（{dbchk.get('matched')}/{dbchk.get('checked')} 一致，冲突 {len(dbchk.get('mismatched') or [])}）")

lines.append("")
lines.append(f"合计失败: {fails}")
OUT.write_text("\n".join(lines), encoding="utf-8")
print("failures:", fails)
