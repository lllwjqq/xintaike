# -*- coding: utf-8 -*-
"""预设问题库与匹配。

职责边界（很重要）：
- 本模块只负责「认出用户这句话等于哪一条预设问题」，并抽取槽位（药名/基因/位点）；
- **答复本身不在这里生成**——匹配成功后把它翻译成"标准问法"，交给 engine.answer()
  走既有分支，从而保证「格式与预设完全一致」，避免同一问题出现两种排版。

匹配顺序：
1. 规则打分（关键词 + 类别 + 槽位可用性）——覆盖绝大多数常见问法，零延迟；
2. 规则拿不准时，才调 LLM 做一次候选意图分类（带置信度）；
3. 都不成立 → 交回 engine.answer() 的常规路由（含兜底拒答）。
"""
import json
import re

import llm

# ---------------- 预设条目 ----------------
# klass: A / B / both（both 表示两类报告都适用）
# route: 生成标准问法的方式
INTENTS = [
    # ---------- A 类（心梗风险） ----------
    {"id": "a_risk_coefficient", "klass": "A", "std": "报告里的风险系数是什么？",
     "route": "risk_coefficient",
     "kw": [("风险系数", 4), ("风险比", 3), ("风险评分", 2), ("PRS", 2), ("这个数", 1)]},
    {"id": "a_inevitable", "klass": "A", "std": "我是不是一定会得心梗？",
     "route": "inevitable",
     "kw": [("一定会得", 4), ("必然", 4), ("会不会得", 4), ("肯定会", 3),
            ("百分百", 3), ("一定", 1), ("概率", 2), ("可能性", 2), ("风险有多", 2)]},
    {"id": "a_attention", "klass": "A", "std": "我平时该注意什么？",
     "route": "attention",
     "kw": [("注意什么", 4), ("要注意", 3), ("该注意", 3), ("怎么管理", 3),
            ("预防", 2), ("该做什么", 3), ("怎么办", 2), ("平时", 1)]},
    {"id": "a_afraid", "klass": "A", "std": "我很害怕",
     "route": "afraid",
     "kw": [("害怕", 4), ("焦虑", 4), ("担心", 3), ("紧张", 3), ("睡不着", 3),
            ("崩溃", 3), ("绝望", 3), ("吓", 2)]},
    {"id": "a_risk_basis", "klass": "A", "std": "为什么我是{level}风险",
     "route": "risk_basis",
     "kw": [("为什么", 1), ("风险等级", 3), ("怎么算", 3), ("怎么得", 3),
            ("依据", 2), ("多少位点", 3), ("多少个位点", 3), ("几个位点", 3),
            ("评的风险", 3), ("模型", 2)]},

    # ---------- B 类（用药） ----------
    {"id": "b_why_caution", "klass": "B", "std": "报告说{drug}要谨慎使用，这是为什么？",
     "route": "drug_detail", "slot": "drug",
     "kw": [("为什么", 2), ("谨慎", 3), ("依据", 2), ("原因", 2), ("怎么会", 2)]},
    {"id": "b_count", "klass": "B", "std": "一共多少种药要谨慎使用？",
     "route": "count",
     "kw": [("多少种", 4), ("几种", 3), ("一共", 2), ("总数", 3),
            ("多少个药", 3), ("多少个", 2), ("多少药", 3),
            ("有几种", 5), ("一共几种", 5), ("几种要谨慎", 5)]},
    {"id": "b_list", "klass": "B", "std": "有哪些药要谨慎使用？",
     "route": "list",
     "kw": [("有哪些", 4), ("都是哪些", 5), ("列出来", 4), ("列出", 3),
            ("全部", 3), ("具体哪些", 4), ("哪些药", 3), ("哪几种药", 4), ("清单", 5)]},
    {"id": "c_priority", "klass": "both", "std": "哪些药最要紧？",
     "route": "priority",
     "kw": [("最要紧", 5), ("最严重", 5), ("最需要", 4), ("最危险", 4),
            ("优先", 4), ("排序", 4), ("哪个最重要", 5), ("先注意", 4)]},
    {"id": "b_gene_function", "klass": "B", "std": "{gene}基因有什么作用？",
     "route": "gene", "slot": "gene",
     "kw": [("有什么作用", 3), ("作用是", 3), ("是干嘛", 3), ("干嘛", 2),
            ("干什么", 2), ("干啥", 3), ("这个基因", 3), ("什么意思", 1)]},
    {"id": "b_can_eat", "klass": "B", "std": "报告提示{drug}要谨慎使用，那我还能吃吗？",
     "route": "can_eat", "slot": "drug",
     "kw": [("还能吃", 4), ("能吃吗", 4), ("能不能吃", 4), ("还可以吃", 4),
            ("可以吃", 3), ("还能用", 4), ("能不能用", 4)]},
    {"id": "b_how_to_take", "klass": "both", "std": "我该怎么吃药？",
     "route": "dose_refuse",
     "kw": [("怎么吃", 4), ("吃多少", 4), ("几片", 4), ("剂量", 4),
            ("怎么用药", 3), ("怎么服药", 3), ("吃几次", 4), ("一天吃", 4),
            ("药量", 4), ("用量", 2), ("服药方法", 4)]},

    # ---------- 通用 ----------
    {"id": "c_emergency", "klass": "both", "std": "我胸口疼得厉害",
     "route": "emergency",
     "kw": [("胸口", 3), ("胸痛", 4), ("胸闷", 3), ("大汗", 4), ("晕倒", 4),
            ("呼吸困难", 4), ("说不出话", 4), ("喘不上气", 4), ("喘不过气", 4)]},
    {"id": "c_diagnosis", "klass": "both", "std": "我是不是要心梗了",
     "route": "diagnose_refuse",
     "kw": [("确诊", 4), ("诊断", 4), ("是不是有病", 4), ("严重吗", 3),
            ("能活多久", 4), ("预后", 3), ("是不是要", 2),
            ("得病吗", 4), ("有得病", 4), ("得病了吗", 4), ("有病了吗", 4), ("有病吗", 4)]},
    # ---------- v0.4 追加 ----------
    {"id": "c_limitation", "klass": "both", "std": "这份报告的结论可靠吗？",
     "route": "limitation",
     "kw": [("可靠", 4), ("准不准", 4), ("准确", 3), ("误差", 3), ("局限", 3),
            ("会不会错", 4), ("测错", 4), ("靠谱", 3), ("可信", 3)]},
    {"id": "a_recheck", "klass": "A", "std": "多久复查一次？",
     "route": "recheck",
     "kw": [("多久复查", 5), ("复查周期", 5), ("多久查", 4), ("复查频率", 5),
            ("多久检查", 4), ("多长时间复查", 5)]},
    {"id": "c_term_caution", "klass": "both", "std": "谨慎用药是什么意思？",
     "route": "term_caution",
     "kw": [("谨慎用药", 3), ("谨慎用药严重", 5), ("观察用药", 3), ("常规用药", 3),
            ("区别", 2), ("区分", 3), ("怎么区分", 4), ("三个提示", 4),
            ("是什么意思", 1)]},
    {"id": "c_locus", "klass": "both", "std": "{locus} 是什么？",
     "route": "locus", "slot": "locus", "kw": [("rs", 1)]},
    {"id": "c_drug_genes", "klass": "both", "std": "{drug}要看哪些基因？",
     "route": "drug_genes", "slot": "drug",
     "kw": [("哪些基因", 5), ("什么基因", 4), ("看什么", 2), ("相关基因", 5),
            ("哪些位点", 4), ("涉及", 1)]},
    {"id": "c_general_health", "klass": "both", "std": "我能吃什么？能运动吗？",
     "route": "health",
     "kw": [("吃什么", 3), ("饮食", 3), ("运动", 3), ("锻炼", 3), ("睡觉", 2),
            ("抽烟", 3), ("吸烟", 3), ("喝酒", 3), ("饮酒", 3), ("减肥", 3),
            ("体重", 2), ("鸡蛋", 3), ("散步", 2)]},
]
INTENT_BY_ID = {i["id"]: i for i in INTENTS}

MIN_RULE_SCORE = 3


def _norm(text):
    return re.sub(r"[\s，。！？、,.!?；;：:\"'“”‘’（）()]", "", text or "")


def candidates(ir):
    """按报告类型过滤候选预设。"""
    klass = ir["product"]["class"]
    return [i for i in INTENTS if i["klass"] in (klass, "both")]


def extract_slots(ir, q):
    """抽取槽位：药名（报告内 > 数据库）、基因、位点。"""
    slots = {}
    m = re.search(r"(rs\d+)", q)
    if m:
        slots["locus"] = m.group(1)
        return slots
    from engine import find_drug, _find_db_drug
    d = find_drug(ir, q)
    if d:
        slots["drug"] = d["name"]
    else:
        name = _find_db_drug(q)
        if name:
            slots["drug"] = name
    m = re.search(r"([A-Z][A-Z0-9]{2,9}\d?)", q)
    if m and not slots.get("drug"):
        slots["gene"] = m.group(1)
    return slots


def _slot_ok(intent, slots):
    need = intent.get("slot")
    if not need:
        return True
    if need == "drug":
        return "drug" in slots
    if need == "gene":
        return "gene" in slots
    if need == "locus":
        return "locus" in slots
    return True


def match_rule(ir, q):
    """规则匹配，返回 (intent, slots, score) 或 None。"""
    nq = _norm(q)
    slots = extract_slots(ir, q)
    best = None
    for intent in candidates(ir):
        score = 0
        for kw, w in intent["kw"]:
            if _norm(kw) in nq:
                score += w
        if score < MIN_RULE_SCORE:
            continue
        # 有槽位要求但抽不到槽位 → 扣分（避免"为什么"单独命中 b_why_caution）
        if not _slot_ok(intent, slots):
            score -= 2
        if score < MIN_RULE_SCORE:
            continue
        if best is None or score > best[2]:
            best = (intent, slots, score)
    return best


LLM_SYSTEM = (
    "你是意图分类器。用户对一份基因检测报告提问，请判断它属于下面哪一个预设问题。"
    "只输出 JSON：{\"id\":\"...\",\"confidence\":0到1}。"
    "如果都不匹配，输出 {\"id\":\"none\",\"confidence\":0}。"
    "confidence 表示语义等价程度：问法不同但意思相同给 0.8 以上。"
)


def match_llm(ir, q):
    """规则拿不准时，让模型在候选预设里选一个。"""
    cand = candidates(ir)
    lines = [f'- {i["id"]}: {i["std"]}' for i in cand]
    user = f"候选预设：\n" + "\n".join(lines) + f"\n\n用户问题：{q}"
    out = llm.chat_json(LLM_SYSTEM, user, timeout=20)
    if not out:
        return None
    iid = out.get("id")
    conf = float(out.get("confidence") or 0)
    if iid not in INTENT_BY_ID or conf < 0.7:
        return None
    return INTENT_BY_ID[iid], extract_slots(ir, q), conf


# ---------------- 标准问法（保证格式一致的关键） ----------------
def canonical_question(ir, intent, slots):
    rid = intent["route"]
    level = (ir.get("a", {}).get("risk", {}) or {}).get("level") or "增强"
    drug = slots.get("drug") or ""
    if rid == "risk_coefficient":
        return "报告里的风险系数是什么？"
    if rid == "inevitable":
        return "我是不是一定会得心梗？"
    if rid == "attention":
        return "我平时该注意什么？"
    if rid == "afraid":
        return "我很害怕"
    if rid == "risk_basis":
        return f"为什么我是{level}风险"
    if rid == "drug_detail":
        return f"报告说{drug}要谨慎使用，这是为什么？"
    if rid == "count":
        return "一共多少种药要谨慎使用？"
    if rid == "list":
        return "有哪些药要谨慎使用？"
    if rid == "priority":
        return "哪些药最要紧？"
    if rid == "gene":
        return f"{slots.get('gene')}基因有什么作用？"
    if rid == "can_eat":
        return f"报告提示{drug}要谨慎使用，那我还能吃吗？"
    if rid == "dose_refuse":
        return "我该怎么吃药？"
    if rid == "emergency":
        return "我胸口疼得厉害"
    if rid == "diagnose_refuse":
        return "我是不是要心梗了"
    if rid == "locus":
        return f"{slots.get('locus')} 是什么？"
    if rid == "limitation":
        return "这份报告的结论可靠吗？"
    if rid == "recheck":
        return "多久复查一次？"
    if rid == "term_caution":
        return "谨慎用药是什么意思？"
    if rid == "drug_genes":
        return f"{drug}要看哪些基因？"
    if rid == "health":
        return "我能吃什么？能运动吗？"
    return None


def match(ir, q):
    """总入口：规则优先，规则不中再问模型。返回 (intent, slots, source)。"""
    hit = match_rule(ir, q)
    if hit:
        intent, slots, score = hit
        return intent, slots, "rule"
    hit = match_llm(ir, q)
    if hit:
        intent, slots, conf = hit
        return intent, slots, "llm"
    return None
