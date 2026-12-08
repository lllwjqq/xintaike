# -*- coding: utf-8 -*-
"""问法变体覆盖测试：20 个预设意图 × 5 条口语化问法。

指标：
1) 意图识别准确率：match() 命中的意图是否等于期望意图
2) 规则直中率：由规则命中（不调模型）的比例
3) 端到端一致率：变体回答的 answer_type/template 是否与标准问法一致
输出：.tmp_reports/variants_report.md
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse, presets

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\variants_report.md')

A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

DRUG = next(d["name"] for c in B["b"]["categories"] for d in c["drugs"] if d["hint_code"] == "H3")
GENE = next(l["gene"] for c in B["b"]["categories"] for d in c["drugs"]
            for l in d["loci"] if l.get("gene"))
LOCUS = next(l["locus"] for c in B["b"]["categories"] for d in c["drugs"] for l in d["loci"])

REPORT = {"A": A, "B": B, "both": B}
VARIANTS = {
    "a_risk_coefficient": ["这个风险系数啥意思", "报告上那个数字是啥", "风险比是几啊",
                           "系数高不高", "风险评估那个数怎么看"],
    "a_inevitable": ["我以后肯定会心梗吗", "我一定会得心梗吗", "得心梗的几率大不大",
                     "是不是早晚要得心梗", "这是不是说明我肯定会得病"],
    "a_attention": ["我平时要注意些啥", "生活上怎么注意", "我该咋调理",
                    "平时预防要注意什么", "我该做点啥"],
    "a_afraid": ["我特别担心", "越想越害怕", "心里很慌", "我有点焦虑", "晚上睡不着觉老是担心"],
    "a_risk_basis": ["为啥我是重度增强", "这个等级咋算出来的", "根据啥评的风险",
                     "用了多少个位点算的", "为什么给我评这个风险"],
    "b_why_caution": [f"{DRUG}为啥要谨慎", f"{DRUG}为什么提示谨慎用药",
                      f"报告说{DRUG}谨慎，啥原因", f"{DRUG}这个提示是怎么来的",
                      f"为啥{DRUG}要小心用"],
    "b_count": ["有多少种药要小心", "一共几种药得注意", "谨慎用药有几种",
                "得留意的药一共有多少", "几种药要谨慎"],
    "b_list": ["哪些药得小心", "把要谨慎的药都列出来", "都有啥药要谨慎",
               "具体哪些药得注意", "谨慎用药的清单给我看看"],
    "c_priority": ["哪个药最危险", "这些药哪个最要紧", "最该先注意哪个药",
                   "哪个药最需要小心", "这些药要不要分个轻重"],
    "b_gene_function": [f"{GENE}是干嘛的", f"{GENE}起什么作用", f"{GENE}这个基因是干啥的",
                        f"{GENE}有啥用", f"能说说{GENE}吗"],
    "b_can_eat": [f"{DRUG}我还能不能吃", f"报告说{DRUG}谨慎，那我还能吃吗",
                  f"{DRUG}还能继续用吗", f"这个{DRUG}我还能吃不", f"{DRUG}要不要停"],
    "b_how_to_take": ["这个药一天吃几片", "我该怎么服药", "药量怎么定",
                      "怎么用药才对", "吃多少合适"],
    "c_emergency": ["我现在胸口闷得慌", "突然胸痛出大汗", "喘不上气来",
                    "胸口压得疼", "人晕倒了怎么办"],
    "c_diagnosis": ["我是不是得心梗了", "这报告能确诊吗", "我得病了吗",
                    "情况严重吗", "还能活多久"],
    "c_limitation": ["这报告准不准", "结果会不会出错", "检测靠谱吗",
                     "有没有误差", "这结论可信不"],
    "a_recheck": ["多长时间复查一回", "多久去查一次", "复查频率是多久",
                  "啥时候该复查", "隔多久检查一次"],
    "c_term_caution": ["谨慎用药是啥意思", "观察用药和常规用药有啥区别",
                       "常规用药是什么意思", "这三个提示怎么区分", "谨慎用药严重吗"],
    "c_locus": [f"{LOCUS}是干啥的", f"{LOCUS}这个位点是啥", f"{LOCUS}代表什么",
                f"能解释下{LOCUS}吗", f"{LOCUS}结果怎么看"],
    "c_drug_genes": [f"{DRUG}和哪些基因有关", f"{DRUG}要看啥基因", f"{DRUG}涉及哪些位点",
                     f"查{DRUG}要看哪几个基因", f"{DRUG}相关基因有哪些"],
    "c_general_health": ["我能吃鸡蛋吗", "平时能运动吗", "饮食上注意啥",
                         "能抽烟喝酒吗", "我需要减肥吗"],
}

rows, misses = [], []


def run_text(ir, q):
    env = conversation.converse(ir, conversation.new_session(), q)
    return env


def baseline(ir, intent_id, slots):
    intent = presets.INTENT_BY_ID[intent_id]
    std = presets.canonical_question(ir, intent, slots) or intent["std"]
    std = std.format(**slots) if "{" in std else std
    env = run_text(ir, std)
    return {"std": std, "answer_type": env["answer_type"], "template": env["template"],
            "preset": (env.get("trace") or {}).get("preset")}


total = correct = rule_hit = e2e_ok = 0
TRACEABLE = {"report_interp", "drug_summary", "drug_list", "report_qa",
             "drug_detail", "partial_refusal", "risk_basis"}
trace_n = trace_ok = 0
for iid, variants in VARIANTS.items():
    intent = presets.INTENT_BY_ID[iid]
    ir = REPORT[intent["klass"]]
    slots = {"drug": DRUG, "gene": GENE, "locus": LOCUS}
    base = baseline(ir, iid, slots)
    for q in variants:
        total += 1
        hit = presets.match(ir, q)
        if hit:
            got_id, _, src = hit
            ok_intent = got_id["id"] == iid
            if src == "rule":
                rule_hit += 1
        else:
            got_id, ok_intent, src = None, False, "none"
        if ok_intent:
            correct += 1
            env = run_text(ir, q)
            env = engine.enrich_evidence(env, ir)
            if env["answer_type"] in TRACEABLE:
                trace_n += 1
                ev = env.get("evidence") or []
                if ev and all((e.get("quote") or "").strip() for e in ev):
                    trace_ok += 1
                else:
                    misses.append(f"[依据不全] {iid} <- 「{q}」: {env['answer_type']}")
            same = (env["answer_type"] == base["answer_type"]
                    and env["template"] == base["template"])
            # 槽位型意图（药/基因/位点）不比对 template 的差异（如 drug_detail 通用）
            e2e_ok += 1 if same else 0
            if not same:
                misses.append(f"[模板不一致] {iid} <- 「{q}」: {env['answer_type']}/{env['template']}"
                              f" vs 标准 {base['answer_type']}/{base['template']}")
        else:
            actual = got_id["id"] if got_id else "未命中"
            misses.append(f"[意图错误] {iid} <- 「{q}」: 实际={actual} ({src})")
        rows.append({"id": iid, "q": q, "ok": ok_intent, "src": src,
                     "base": base["answer_type"], "std": base["std"]})

lines = ["# 问法变体覆盖报告", "",
         f"- 变体总数：{total}",
         f"- 意图识别准确率：{correct}/{total} = {correct / total:.1%}",
         f"- 规则直中率：{rule_hit}/{total} = {rule_hit / total:.1%}",
         f"- 端到端一致率（识别正确的变体）：{e2e_ok}/{max(1, correct)} = {e2e_ok / max(1, correct):.1%}",
         f"- 依据完整率（可溯源回答）：{trace_ok}/{max(1, trace_n)} = {trace_ok / max(1, trace_n):.1%}",
         "", "## 未通过明细"]
lines.extend(f"- {m}" for m in misses) if misses else lines.append("- 无")
lines.append("")
lines.append("## 按意图汇总")
by = {}
for r in rows:
    by.setdefault(r["id"], [0, 0])
    by[r["id"]][1] += 1
    by[r["id"]][0] += 1 if r["ok"] else 0
for k, (c, t) in by.items():
    lines.append(f"- {k}: {c}/{t}")
OUT.write_text("\n".join(lines), encoding="utf-8")

print(f"总数={total} 意图准确率={correct}/{total}={correct / total:.1%} "
      f"规则直中={rule_hit}/{total}={rule_hit / total:.1%} "
      f"端到端一致={e2e_ok}/{max(1, correct)}={e2e_ok / max(1, correct):.1%} "
      f"依据完整={trace_ok}/{max(1, trace_n)}={trace_ok / max(1, trace_n):.1%}")
for k, (c, t) in by.items():
    if c < t:
        print(f"  未满分 {k}: {c}/{t}")
print("报告:", OUT)
