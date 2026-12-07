# -*- coding: utf-8 -*-
"""枚举字典 v0.1：所有关键结论只能从此表取值（对应《输出范式与拒答边界 v0.1》第 3 节）。"""

# ---------- A 类：心梗遗传风险 ----------
RISK_LEVELS = [
    {"code": "A1", "label": "轻度增强", "rank": 1},
    {"code": "A2", "label": "中度增强", "rank": 2},
    {"code": "A3", "label": "重度增强", "rank": 3},
]
RISK_BY_LABEL = {x["label"]: x for x in RISK_LEVELS}

# 建议强度随档位联动（报告原文措辞，不得跨档混用）
RISK_INTENSITY = {
    "A1": "按常规节奏管理即可",
    "A2": "建议适当加强管理",
    "A3": "需要高强度、全维度、高频次管理",
}

# ---------- B 类：用药 ----------
DRUG_HINTS = [
    {"code": "H1", "label": "常规用药"},
    {"code": "H2", "label": "观察用药"},
    {"code": "H3", "label": "谨慎用药"},
]
HINT_BY_LABEL = {x["label"]: x for x in DRUG_HINTS}

EFFICACY = [
    {"code": "E1", "label": "疗效好"},
    {"code": "E2", "label": "疗效中等"},
    {"code": "E3", "label": "疗效正常"},
    {"code": "E4", "label": "疗效差"},
]
ADR = [
    {"code": "D1", "label": "不良反应小"},
    {"code": "D2", "label": "不良反应中等"},
    {"code": "D3", "label": "不良反应大"},
]
# 代谢维度：以药物基因数据库（2026-11-19）词表为准；同义关系仍待心泰科确认，按原文照录
METABOLISM = [
    {"code": "M1", "label": "正常代谢型"},
    {"code": "M2", "label": "中间代谢型"},
    {"code": "M3", "label": "代谢良好"},
    {"code": "M4", "label": "代谢正常"},
    {"code": "M5", "label": "代谢降低"},
    {"code": "M6", "label": "代谢异常"},
    {"code": "M7", "label": "慢代谢型"},
    {"code": "M8", "label": "快代谢型"},
    {"code": "M9", "label": "超快代谢型"},
]
DOSE_DIRECTION = [
    {"code": "W1", "label": "剂量降低"},
    {"code": "W2", "label": "剂量正常"},
    {"code": "W3", "label": "剂量增加"},
    {"code": "W4", "label": "剂量中等"},
    {"code": "W5", "label": "正常剂量"},
]
CONCL_BY_LABEL = {}
for _g in (EFFICACY, ADR, METABOLISM, DOSE_DIRECTION):
    for _x in _g:
        CONCL_BY_LABEL[_x["label"]] = _x

# 数据库里出现的同义写法 → 标准词（显示仍用原文，判定用标准词）
CONCLUSION_ALIASES = {
    "疗效较好": "疗效好",
    "疗效较差": "疗效差",
    "正常剂量": "剂量正常",
}

DIMENSION_OF_PREFIX = [
    ("疗效", "efficacy"),
    ("不良反应", "adr"),
    ("代谢", "metabolism"),
    ("剂量", "dose_direction"),
]

EVIDENCE_LEVELS = ["国内指南", "CPIC", "FDA", "1A", "1B", "2A", "2B", "3", "4"]

# 报告里的药物类别
CATEGORIES = {
    "利尿剂", "α，β-受体阻滞剂", "钙通道阻滞剂", "血管紧张素转换酶抑制剂",
    "血管紧张素Ⅱ拮抗剂", "抗血小板药", "抗凝药", "他汀类", "贝特类", "双胍类",
    "磺酰脲类衍生物", "噻唑啉二酮类", "（PPAR）α/γ激动剂", "其他降血糖药",
    "二肽基肽酶-4(DPP-4)抑制剂", "阻断钾离子通道", "抗心绞痛药", "抗HCY血症药",
    "抗心绞痛药", "抗心律失常药", "其他",
}

# 免责声明固定串（需求八.1；含产品名"心脉智读"）
DISCLAIMER = "心脉智读输出仅为科普参考，不构成诊疗建议，不能替代医师诊断，具体请以医生意见为准。"

# 报告原文照录后的固定随访句（对应剂量/用药陈述政策）
QUOTE_FOLLOWUP = "以上为报告原文，具体用药请遵医嘱。"


def classify_conclusion(text: str):
    """把结论原文映射到维度与编码；未命中返回 None（enum_missing）。

    返回 label 为原文（忠实展示），canonical 为标准词（用于判定与去重）。
    """
    t = (text or "").strip()
    if not t:
        return None
    canonical = CONCLUSION_ALIASES.get(t, t)
    item = CONCL_BY_LABEL.get(canonical)
    if not item:
        return None
    dim = "efficacy"
    for prefix, d in DIMENSION_OF_PREFIX:
        if canonical.startswith(prefix):
            dim = d
            break
    return {"label": t, "canonical": canonical, "code": item["code"], "dimension": dim}


def risk_from_text(text: str):
    """从报告原文里抽风险档位（如 '心肌梗死的发病风险为：重度增强风险'）。"""
    for label, item in RISK_BY_LABEL.items():
        if label in text:
            return item
    return None
