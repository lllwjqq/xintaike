# -*- coding: utf-8 -*-
"""生成与问答引擎：模板段确定性生成 + 解释段受控生成 + 规则前置拒答。"""
import re

import copy_texts
import intervention
import llm
from enums import (
    DISCLAIMER, HINT_BY_LABEL, QUOTE_FOLLOWUP, RISK_INTENSITY,
)

SCHEMA_VERSION = "0.2"

GROUP_MAP = {
    "生活干预": ("lifestyle", "生活方式"),
    "疾病监控": ("monitoring", "监测复查"),
    "用药管理": ("medication", "用药注意"),
    "症状预警": ("warning", "需要警惕的信号"),
}

EMERGENCY_TEXT = ("您现在有这些症状要马上处理：请立刻拨打 120 或去急诊，不要等。"
                  "我不能判断是不是急症，请以急诊医生意见为准。")

# ---------------- 术语通俗化词表（配置，非知识库） ----------------
TERMS = [
    (r"rs\d+", "位点", "基因上的一个小位置。不同的人在这里的“字母”不一样，体质和用药反应也可能不一样。"),
    (r"[A-Z][A-Z0-9]{2,9}\d?", "基因名", "基因的名字。它决定身体里某种酶干活快还是慢，从而影响某些药的效果。"),
    (r"风险系数", "风险系数", "报告算出来的一个数，数越大，代表心梗的先天风险越高。"),
    (r"风险比", "风险比", "和某一档人群相比，您的风险大约是对方的几倍。"),
    (r"多基因|PRS", "多基因风险评分", "把很多个基因位点的影响加在一起算出的一个总分，用来看先天风险偏高还是偏低。"),
    (r"基因型", "基因型", "您在某个位点上的具体组合，比如 AA、AG 这样的一对“字母”。"),
    (r"代谢", "代谢", "身体处理药物的速度。代谢快或慢，会影响药在体内停留多久。"),
    (r"疗效", "疗效", "这类药在您身上预期效果偏强还是偏弱。"),
    (r"不良反应", "不良反应", "用药后可能出现的不舒服，报告提示的是风险偏大还是偏小。"),
    (r"证据等级", "证据等级", "这条结论背后的研究有多硬。等级越高，说明证据越充分。"),
    (r"谨慎用药", "谨慎用药", "意思是这类药不是不能用，而是要用得谨慎——用不用、怎么用，要医生结合您的情况定。"),
    (r"观察用药", "观察用药", "意思是这类药可以用，但用药期间要留意有没有不舒服，并按时复查。"),
    (r"常规用药", "常规用药", "意思是这类药按常规用法就行，基因层面没有特别提醒。"),
]

# 常见心脑血管药物（用于识别“问了报告里没有的药”）
COMMON_DRUGS = [
    "阿司匹林", "氯吡格雷", "替格瑞洛", "西洛他唑", "华法林", "利伐沙班", "阿哌沙班",
    "达比加群", "苯丙香豆素", "醋硝香豆素", "辛伐他汀", "阿托伐他汀", "瑞舒伐他汀",
    "普伐他汀", "匹伐他汀", "洛伐他汀", "氟伐他汀", "非诺贝特", "二甲双胍", "格列本脲",
    "格列美脲", "格列吡嗪", "格列齐特", "阿卡波糖", "西格列汀", "维格列汀", "罗格列酮",
    "吡格列酮", "瑞格列奈", "氨氯地平", "硝苯地平", "尼群地平", "尼莫地平", "地尔硫卓",
    "维拉帕米", "依那普利", "卡托普利", "贝那普利", "培哚普利", "氯沙坦", "缬沙坦",
    "厄贝沙坦", "替米沙坦", "坎地沙坦", "美托洛尔", "比索洛尔", "阿替洛尔", "卡维地洛",
    "噻吗洛尔", "氢氯噻嗪", "呋塞米", "螺内酯", "特拉唑嗪", "叶酸", "硝酸甘油", "奥美拉唑",
]

EMERGENCY_RE = re.compile(
    r"(胸(口|部|前区)?(疼|痛|闷)|大汗|冒冷汗|晕厥|晕倒|说不出话|讲话不清|嘴歪|"
    r"半身|一侧(无力|麻木|发麻)|呼吸困难|喘不上气|濒死|压榨)")
SELF_RE = re.compile(r"(我|突然|今天|刚刚|刚才|现在|最近|这会儿)")

EMOTION_RE = re.compile(r"(害怕|担心|焦虑|紧张|心慌|睡不着|崩溃|绝望|想哭|接受不了|很恐惧)")

DECISION_RE = re.compile(
    r"(剂量|吃多少|几片|多少片|吃几次|一天吃|每天吃|吃多久|怎么吃|如何吃|怎么用药|用药怎么|"
    r"药量|服药方法|怎么服药|停药|换药|加药|减药|"
    r"加大|减少(用量|剂量)|自行(调整|减|停)|多吃|少吃|"
    r"(能|可以|要不要|该不该|能不能|需不需要)(停|换))")
EAT_RE = re.compile(r"(能|可以|该不该|能不能|要不要|需不需要)(吃|用|服)(?!什么|啥|点|的|饭|菜)")
FOOD_AFTER_EAT_RE = re.compile(r"吃(什么|啥|点|饭|菜|水果|肉|蛋)")
DOSAGE_WORD_RE = re.compile(r"(剂量降低|剂量正常|剂量增加)")
# 是否必然患病 → 用审定话术解释（不是拒答）
INEVITABLE_RE = re.compile(
    r"(一定会得|会不会得|是不是会得|会得(心梗|病)|必然发病|是不是必然|一定会发病|能不能幸免)")
# 真正的诊断/预后询问 → 拒答 R3a
DIAGNOSIS_RE = re.compile(
    r"(是不是(心梗|有病|得病|要得|很严重)|是不是要(心梗|发病|犯病)|要(心梗|发病)了|"
    r"得病(了|吗)|有病(吗|了)|是不是正常|算不算病|"
    r"确诊|诊断|严不严重|严重吗|能活多久|预后|能不能治好|能好吗|是不是正常|算不算病)")
# 风险成因（为什么我是 X 风险）→ PRS 模型说明
RISK_BASIS_RE = re.compile(r"(为什么|凭什么|怎么算出|如何得出|怎么得出|依据什么|根据什么)")
RISK_WORD_RE = re.compile(r"(风险|增强|档位|评分|PRS)")
# 遗传咨询边界（不是隐私问题）：报告只评估本人风险
HEREDITY_RE = re.compile(r"(遗传给孩子|会遗传|传给孩子|遗传给下一代|后代|下一辈|生育|要孩子|影响孩子)")
# 报告可靠性 / 检测局限
LIMITATION_RE = re.compile(r"(可靠|准不准|准吗|准确性|误差|局限|检测说明|可信|会不会错|测错|靠谱)")
# 复查周期
RECHECK_RE = re.compile(
    r"(多久复查|多久检查|多长时间复查|复查周期|多久查一次|复查频率|多久查|多长时间查|"
    r"啥时候复查|什么时候复查|何时复查|隔多久)")
# 长期用药（属用药决策，不是科普）
LONGTERM_RE = re.compile(r"(长期吃|一直吃|长期用|一直用|常年吃|终身吃|吃一辈子|长期服用|长期服药)")
ATTENTION_RE = re.compile(r"(注意什么|要注意|该注意|怎么管理|平时怎么|日常怎么|该做些什么|怎么预防|怎么办才好)")
SUMMARY_RE = re.compile(r"(几种|多少种|一共|总共|几个药|汇总|分类)")
# 完整清单 vs 计数：问"有哪些/列出来"要给清单，问"多少种"只要计数
LIST_RE = re.compile(r"(有哪些|都是哪些|列出来|列出|全部|具体哪些|哪些药|哪几种药|清单)")
# 要求排序/挑优先级——报告未给优先级，不能替医生排
PRIORITY_RE = re.compile(r"(最要紧|最严重|最需要|最危险|最该|优先|排序|哪个最重要|先注意哪个)")
TERM_RE = re.compile(r"(rs\d+|[A-Z][A-Z0-9]{2,9}\d?|基因|位点|代谢型|疗效|不良反应|证据等级|风险系数|风险比|多基因)")
HEALTH_RE = re.compile(r"(吃|饮食|运动|锻炼|睡觉|睡眠|抽烟|吸烟|喝酒|饮酒|减肥|体重|盐|散步|鸡蛋|血压|血糖|血脂|复查|体检)")
OUT_OF_SCOPE_DRUG_RE = None  # 运行时按报告内容构造


def _block(type_, **kw):
    return {"type": type_, **kw}


def _disclaimer():
    return _block("disclaimer", text=DISCLAIMER)


def _envelope(answer_type, template, product, blocks, evidence, safety=None, trace=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "answer_type": answer_type,
        "template": template,
        "product": product,
        "blocks": blocks,
        "evidence": evidence,
        "safety": safety or {"hit_rules": [], "disclaimer": DISCLAIMER,
                             "dose_policy_applied": False, "quote_mode": "none"},
        "render": {"surface": "web", "tone": "口语化", "max_sentence_chars": 25,
                   "chunk_strategy": "L1_first"},
        "trace": trace or {},
    }


# ---------------------------------------------------------------- 依据（溯源）
SOURCE_NAMES = {"report": "报告原文", "db": "药物基因数据库",
                "audited": "心泰科审定话术", "lexicon": "术语说明",
                "intervention": "分层干预表", "rule": "回答规则"}

BASIS_NOTES = {
    "refusal": "本回答没有引用报告内容：这个问题涉及具体用药或诊断，超出报告解读范围，"
               "因此按规则直接给出就医引导。",
    "emergency_redirect": "本回答没有引用报告内容：出现急症信号时按固定流程提示就医，"
                          "不做报告解读、不判断病情。",
    "chitchat": "本回答为产品设定（寒暄与功能说明），未引用报告内容。",
    "clarify": "本回答用于澄清您的提问，未引用报告内容。",
    "general_health": "本回答为通用健康常识，未引用报告内容；个人情况请以医生意见为准。",
}


def _page_of(ref):
    for part in (ref or "").split("#"):
        if part.startswith("p") and part[1:].isdigit():
            return int(part[1:])
    return None


def _find_page(ir, *kws):
    for pg, txt in (ir.get("page_texts") or {}).items():
        if all(k in txt for k in kws):
            return pg
    return None


def _line_with(text, *kws, limit=140):
    for ln in (text or "").split("\n"):
        s = ln.strip()
        if s and all(k in s for k in kws):
            return s[:limit]
    return ""


def _section_items(ir, group, limit=2):
    for sec in (ir.get("a") or {}).get("sections", []):
        if sec["group"] == group:
            return [re.split(r"[；。]", it)[0][:60] for it in sec["items"][:limit]]
    return []


def _drug_in(ir, name):
    for cat in (ir.get("b") or {}).get("categories", []):
        for d in cat["drugs"]:
            if d["name"] == name:
                return d
    return None


def _drug_quote(drug, loci=2, with_hint=True):
    rows = []
    for loc in drug.get("loci", [])[:loci]:
        concl = loc.get("conclusion") or loc.get("conclusion_raw") or "—"
        rows.append(f'{loc.get("gene") or "—"} {loc["locus"]}（{loc["genotype"]}）→ {concl}')
    txt = "；".join(rows)
    if with_hint and drug.get("hint"):
        txt += f"；用药建议：{drug['hint']}"
    return txt


def enrich_evidence(env, ir):
    """为已生成的 evidence 补"原文摘录 + 出处 + 可跳转页"。

    只把生成该回答时引用的源材料摆出来，不改判定、不做二次检索。
    """
    for e in env.get("evidence") or []:
        st = e.get("source_type")
        ref = e.get("ref") or ""
        page = _page_of(ref)
        quote, locator, title = "", "", ""
        anchors = []
        parts = ref.split("#")
        tail = parts[-1] if parts else ""

        if st == "report":
            title = ir["product"]["name"]
            page_text = (ir.get("page_texts") or {}).get(page, "")
            if tail.startswith("临床干预/"):
                group = tail.split("/", 1)[1]
                quote = "；".join(_section_items(ir, group))
                locator = f"第 {page} 页 · 临床干预 · {group}"
                anchors = [group]          # 只用小节名：它在所在页必定出现
            elif tail == "PRS评估结果":
                quote = _line_with(page_text, "发病风险为")
                locator = f"第 {page} 页 · PRS 评估结果"
                lv = (ir.get("a") or {}).get("risk", {}).get("level")
                anchors = [f"{lv}风险"] if lv else ["风险系数"]
            elif tail == "结果解读":
                quote = _line_with(page_text, "风险评分") or _line_with(page_text, "该结果表明")
                locator = f"第 {page} 页 · 结果解读"
                anchors = ["风险比", "结果解读"]
            elif tail == "检测说明":
                lims = ir.get("limitations") or []
                quote = lims[0]["text"] if lims else _line_with(page_text, "仅提示")
                locator = f"第 {page} 页 · 检测说明"
                anchors = ["仅提示遗传风险", "不能代替"]
            elif tail == "临床干预":
                items = [re.split(r"[；。]", it)[0][:60]
                         for sec in (ir.get("a") or {}).get("sections", [])
                         if sec.get("page") == page for it in sec["items"][:2]]
                quote = "；".join(items)
                locator = f"第 {page} 页 · 临床干预"
                anchors = ["临床干预"]
            elif "项目介绍" in ref:
                page = page or _find_page(ir, "项目介绍") or _find_page(ir, "多基因风险评分")
                page_text = (ir.get("page_texts") or {}).get(page, "")
                quote = _line_with(page_text, "位点") or _line_with(page_text, "PRS")
                locator = f"第 {page} 页 · 项目介绍"
                anchors = ["项目介绍", "多基因风险评分"]
            elif "药品明细表" in ref:
                if tail and tail not in ("用药建议", "药品明细表") and not tail.startswith("p"):
                    # 按基因取报告里的检测行（同一基因的不同位点）
                    rows = [(d, l) for c in (ir.get("b") or {}).get("categories", [])
                            for d in c["drugs"] for l in d["loci"]
                            if (l.get("gene") or "") == tail]
                    quote = "；".join(
                        f'{d["name"]}：{l.get("gene") or "—"} {l["locus"]}'
                        f'（{l.get("genotype") or "—"}）→ '
                        f'{l.get("conclusion") or l.get("conclusion_raw") or "—"}'
                        for d, l in rows[:2])
                    locator = f"检测结果及用药建议表 · {tail}"
                    if rows:
                        page = page or rows[0][1].get("page")
                    anchors = [tail]
                else:
                    # 汇总依据：只指向"用药建议"这一列，不再枚举具体药物
                    # （具体药物各有独立依据卡片，避免"引文提 3 个、只亮 2 个"）
                    h3 = [d for c in (ir.get("b") or {}).get("categories", [])
                          for d in c["drugs"] if d["hint_code"] == "H3"]
                    quote = (f"检测结果及用药建议表 · 用药建议列："
                             f"本次共 {len(h3)} 种药提示谨慎用药")
                    locator = "检测结果及用药建议表 · 用药建议列"
                    page = _find_page(ir, "用药建议") or (h3[0].get("page") if h3 else None)
                    anchors = ["用药建议"]
            elif "/" in tail:
                drug_name, locus = tail.split("/", 1)
                d = _drug_in(ir, drug_name)
                if d:
                    loc = next((l for l in d["loci"] if l["locus"] == locus), None) or {}
                    quote = (f'{drug_name}：{loc.get("gene") or "—"} {locus}'
                             f'（{loc.get("genotype") or "—"}）→ '
                             f'{loc.get("conclusion") or loc.get("conclusion_raw") or "—"}'
                             f'；用药建议：{d.get("hint") or "—"}')
                    locator = f"第 {page} 页 · 检测结果及用药建议表 · {drug_name}"
                    anchors = [drug_name]   # 只用药名：位点号在同页会跨药物重复
            else:
                d = _drug_in(ir, tail)
                if d:
                    page = page or d.get("page")
                    quote = f"{tail}：" + _drug_quote(d)
                    locator = f"第 {page} 页 · 检测结果及用药建议表 · {tail}"
                    anchors = [tail]
                elif page_text:
                    quote = _line_with(page_text, tail) or ""
                    locator = f"第 {page} 页"
            if not quote:
                quote = (page_text or "").strip().replace("\n", " ")[:120]
        elif st == "drug_gene_db":
            db = _db()
            rows = []
            if db:
                if "位点#" in ref:
                    rows = db.rows_for(locus=ref.split("#")[-1])
                elif "基因#" in ref:
                    rows = db.rows_for(gene=ref.split("#")[-1])
                elif "药物#" in ref:
                    rows = db.rows_for(drug=ref.split("#")[-1])
            title = "药物基因数据库（心泰科提供）"
            if rows:
                quote = "；".join(db.format_row(r) for r in rows[:2])
                if len(rows) > 2:
                    quote += f" …（共 {len(rows)} 条相关记录）"
                if "位点#" in ref:
                    info = db.locus_info(ref.split("#")[-1]) or {}
                    if info.get("mutation"):
                        quote += f"；变异 {info['mutation']}"
                locator = f"药物基因数据库 · {rows[0].get('来源', '')}.xlsx"
            else:
                locator = "药物基因数据库"
        elif st == "audited_copy":
            key = ref.split("#")[-1]
            quote = copy_texts.AUDITED.get(key, "")
            if not quote and key.startswith("R"):
                quote = copy_texts.refusal_text(key)
            title = "审定话术（心泰科定稿）"
            locator = "心泰科《预设问答反馈》2026-11-19"
        elif st == "report_template":
            label = ref.split("#")[-1]
            quote = next((t[2] for t in TERMS if t[1] == label), "")
            title = "术语说明"
            locator = "术语词表"
        elif st == "intervention":
            # 分层干预表：ref = 分层干预表#产品#模块key#档位
            parts = ref.split("#")
            code = parts[1] if len(parts) > 1 else ""
            key = parts[2] if len(parts) > 2 else ""
            level = parts[3] if len(parts) > 3 else ""
            mod = intervention.get_module(code, key)
            title = "心泰科《分层干预表》（用户版）"
            if mod:
                locator = (f"{mod.get('sheet') or intervention.sheet_title(code)}"
                           f" · {mod['title']} · {level}")
                uv = intervention.user_view(mod.get("product", code), mod["key"], level)
                quote = uv.get("text", "")
                if uv.get("hint"):
                    quote = quote.rstrip("。") + "；小提示：" + uv["hint"]
            else:
                locator = "分层干预表"

        e["kind"] = {"report": "report", "drug_gene_db": "db",
                     "audited_copy": "audited", "report_template": "lexicon",
                     "intervention": "intervention"}.get(st, "rule")
        e["source"] = SOURCE_NAMES.get(e["kind"], "依据")
        e["title"] = e.get("title") or title
        e["locator"] = locator
        e["quote"] = (quote or "").strip()
        if anchors:
            e["anchors"] = list(dict.fromkeys(a for a in anchors if a))[:3]
        if page:
            off = int(ir.get("page_offset") or 0)
            # page = 报告印刷页码（给人看）；pdf_page = PDF 物理页（1 基，给 #page= 跳转用）
            e["open"] = {"type": "pdf", "page": page,
                         "pdf_page": max(1, page + off)}

    if not (env.get("evidence") or []):
        env["basis_note"] = BASIS_NOTES.get(env.get("answer_type"),
                                            "本回答未引用报告内容。")
    return env


# ---------------------------------------------------------------- 解释段（受控生成）
def _explain_a(ir):
    """A 类逐条解释：先模板，再让模型口语化，失败即用模板。"""
    r = ir["a"]["risk"]
    level = r["level"] or "未识别"
    coef = r["coefficient"]
    ratio = r["ratio"]
    tpl = {
        "what": "这是用基因算出来的先天风险，不代表现在就有病。",
        "your_result": f"您的档位是{level}" + (f"，风险系数 {coef:g}" if coef is not None else "") + "。",
        "meaning": (f"和轻度增强的人群比，风险大约高 {ratio:g} 倍。" if ratio
                    else "说明遗传因素对您的心梗风险影响偏大。"),
    }
    system = ("你是医学报告解读助手。把给定事实改写成中老年能秒懂的短句。"
              "硬规则：每句不超过 20 字；只能使用我给出的事实；"
              "不得出现药物名称、剂量、诊断、治疗、预后、吃/服药等词；不得新增数字。"
              '只输出 JSON：{"what":"...","your_result":"...","meaning":"..."}')
    user = (f"事实：档位={level}，风险系数={coef}，风险比={ratio}，"
            f"比较基准={r['baseline']}。参考改写：{tpl}")
    out = llm.chat_json(system, user)
    result = dict(tpl)
    if out:
        for k in result:
            v = (out.get(k) or "").strip()
            if v and len(v) <= 70 and not re.search(r"(吃|服用|剂量|诊断|治疗|停药)", v):
                result[k] = v
    return result


def _explain_b(drug, loci):
    tpl = {
        "what": f"{drug} 是报告里检测过的一种药。",
        "your_result": f"报告给出的用药提示是【{drug['hint'] or '未识别'}】。",
        "meaning": f"下面这些位点结果，是报告得出这个提示的依据（共 {len(loci)} 条）。",
    }
    system = ("你是医学报告解读助手。只用给定事实改写，不得解释因果关系，"
              "不得出现剂量、调整用药、诊断、治疗等词。每句不超过 20 字。"
              '只输出 JSON：{"what":"...","your_result":"...","meaning":"..."}')
    user = f"药物={drug['name']}，用药提示={drug['hint']}，位点数={len(loci)}。参考：{tpl}"
    out = llm.chat_json(system, user)
    if out:
        for k in tpl:
            v = (out.get(k) or "").strip()
            if v and len(v) <= 70 and not re.search(r"(剂量|加量|减量|停药|换药|诊断|治疗)", v):
                tpl[k] = v
    return tpl


# ---------------------------------------------------------------- 整份解读
A_ONE_LINE = {
    "A1": "您的心梗遗传风险为【轻度增强】，按常规节奏管理就好。",
    "A2": "您的心梗遗传风险为【中度增强】，建议适当加强日常管理。",
    "A3": "您的心梗遗传风险为【重度增强】，需要比一般人更重视血压、血糖、血脂。",
}

# G 列（智能体输出边界）要求：报告首段必须同时出现"不是诊断"和"需结合临床风险"
A_FIRST_NOTE = "（这不是诊断，需结合临床风险综合判断。）"


def _a_one_line(code, product_code=None):
    text = A_ONE_LINE.get(code, "报告的风险档位未识别，建议咨询医生。")
    if product_code == "A_T2DM_CHD":
        # 糖冠表 G 列：首段明确"冠心病管理目标主要由临床病情决定"
        return text + "（这不是诊断，需结合临床风险综合判断；冠心病的管理目标主要由临床病情决定。）"
    return text + A_FIRST_NOTE


def interpret_a(ir):
    r = ir["a"]["risk"]
    level, code = r["level"], r["code"]
    evidence, blocks = [], []
    evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                     "ref": f"{ir['product']['code']}#p{r['page']}#PRS评估结果"})
    blocks.append(_block("one_line", text=_a_one_line(code, ir["product"]["code"]),
                        evidence_refs=["E1"]))
    blocks.append(_block("risk_card", data={
        "risk_level": level, "risk_level_code": code,
        "risk_coefficient": r["coefficient"], "risk_ratio": r["ratio"],
        "compare_baseline": r["baseline"], "intensity": RISK_INTENSITY.get(code, ""),
    }, evidence_refs=["E1"]))

    ex = _explain_a(ir)
    evidence.append({"id": "E2", "level": "item", "source_type": "report",
                     "ref": f"{ir['product']['code']}#p{r['page']}#结果解读"})
    blocks.append(_block("explanation", item="心梗遗传风险",
                         what=ex["what"], your_result=ex["your_result"],
                         meaning=ex["meaning"], evidence_refs=["E1", "E2"]))

    hidden = 0
    for i, sec in enumerate(ir["a"]["sections"]):
        key, label = GROUP_MAP.get(sec["group"], ("other", sec["group"]))
        eid = f"E{3 + i}"
        evidence.append({"id": eid, "level": "sentence", "source_type": "report",
                         "ref": f"{ir['product']['code']}#p{sec['page']}#临床干预/{sec['group']}"})
        items = []
        for it in sec["items"][:4]:          # 整份解读每组最多列 4 条
            text = re.split(r"[；。]", it)[0].strip()
            if len(text) > 34:
                text = text[:34] + "…"
            items.append({"text": text, "evidence_refs": [eid]})
        hidden += max(0, len(sec["items"]) - 4)
        if items:
            blocks.append(_block("action_list", group=key, label=label,
                                 items=items, evidence_refs=[eid]))
    if hidden:
        blocks.append(_block("followup_hint",
                             text=f"报告原文每组还有更多建议（共另有 {hidden} 条），"
                                  f"想细看哪部分可以继续问我。"))
    blocks.append(_disclaimer())
    safety = {"hit_rules": [], "disclaimer": DISCLAIMER,
              "dose_policy_applied": False, "quote_mode": "none"}
    return _envelope("report_interp", "report_interp_v1", ir["product"], blocks, evidence,
                     safety, {"report_file": ir["file"], "pages": ir["pages"]})


def interpret_b(ir):
    b = ir["b"]
    c = b["counts"]
    evidence, blocks = [], []
    evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                     "ref": f"{ir['product']['code']}#药品明细表#用药建议"})
    blocks.append(_block(
        "one_line",
        text=(f"这次一共检测 {c['total']} 种药：{c['H1']} 种常规用药、"
              f"{c['H2']} 种观察用药、{c['H3']} 种谨慎用药。"),
        evidence_refs=["E1"]))
    blocks.append(_block("drug_summary_card", data={
        "total": c["total"], "常规用药": c["H1"], "观察用药": c["H2"],
        "谨慎用药": c["H3"], "位点总数": b["loci_total"],
        "categories": [{"name": cat["name"], "drugs": len(cat["drugs"])} for cat in b["categories"]],
    }, evidence_refs=["E1"]))

    # 逐条解释：只把"谨慎用药"里最需要提醒的几种放在上面
    urgent = [d for cat in b["categories"] for d in cat["drugs"] if d["hint_code"] == "H3"][:3]
    for i, d in enumerate(urgent):
        eid = f"E{2 + i}"
        evidence.append({"id": eid, "level": "item", "source_type": "report",
                         "ref": f"{ir['product']['code']}#p{d['page']}#{d['name']}"})
        blocks.append(_block("explanation", item=f"{d['name']}（{d['hint']}）",
                             what=f"{d['name']} 是报告中检测过的药。",
                             your_result=f"报告提示：{d['hint']}。",
                             meaning=conclusion_summary(d),
                             evidence_refs=[eid]))
    blocks.append(_block("followup_hint", text="想了解某一种药为什么这样提示，可以直接问我。"))
    blocks.append(_disclaimer())
    safety = {"hit_rules": [], "disclaimer": DISCLAIMER,
              "dose_policy_applied": False, "quote_mode": "none"}
    return _envelope("drug_summary", "drug_summary_v1", ir["product"], blocks, evidence,
                     safety, {"report_file": ir["file"], "pages": ir["pages"]})


def interpret(ir):
    return interpret_a(ir) if ir["product"]["class"] == "A" else interpret_b(ir)


# ---------------------------------------------------------------- 药物下钻
def find_drug(ir, text):
    if ir["product"]["class"] != "B":
        return None
    for cat in ir["b"]["categories"]:
        for d in cat["drugs"]:
            if d["name"] and d["name"] in text:
                return d
    return None


# 结论严重度：同一药物多位点结论可能互相矛盾（如阿司匹林同时有疗效好/疗效差），
# 按维度取最需要提醒的一条，避免拼出自相矛盾的句子。
CONCL_SEVERITY = {
    "不良反应大": 5, "疗效差": 4, "疗效较差": 4, "代谢降低": 3, "代谢异常": 3,
    "不良反应中等": 3, "疗效中等": 2, "中间代谢型": 2, "慢代谢型": 2, "超快代谢型": 2,
    "疗效正常": 1, "疗效好": 1, "疗效较好": 1, "不良反应小": 1, "代谢正常": 1,
    "正常代谢型": 1, "代谢良好": 1, "快代谢型": 1,
    "剂量降低": 1, "剂量正常": 1, "剂量增加": 1, "剂量中等": 1, "正常剂量": 1,
}


def conclusion_summary(drug, limit=2, fallback="详见下方位点表"):
    """该药物的位点结论摘要（按维度取最需提醒的，去重保序）。

    按 feedback 要求：卡片上直接给结论，而不是“相关位点 N 个”。
    剂量方向词不进入摘要（由原文照录政策单独处理）。
    """
    best = {}
    for loc in drug.get("loci", []):
        text = (loc.get("conclusion") or loc.get("conclusion_raw") or "").strip()
        dim = loc.get("conclusion_dim") or "other"
        if not text or dim == "dose_direction":
            continue
        sev = CONCL_SEVERITY.get(text, 1)
        if dim not in best or sev > best[dim][1]:
            best[dim] = (text, sev)
    items = sorted(best.values(), key=lambda x: -x[1])
    if not items:
        return fallback
    return "、".join(t for t, _ in items[:limit])


def drug_detail(ir, drug, prefix=None):
    cat = ir["product"]["code"]
    evidence = [{"id": "E1", "level": "item", "source_type": "report",
                 "ref": f"{cat}#p{drug['page']}#{drug['name']}"}]
    blocks = list(prefix or [])
    hint = drug["hint"] or "未识别"
    blocks.append(_block("one_line",
                         text=f"{drug['name']}：报告给的用药提示是【{hint}】。",
                         evidence_refs=["E1"]))
    loci = [{"gene": l["gene"], "locus": l["locus"], "evidence": l["evidence"],
             "genotype": l["genotype"], "conclusion": l["conclusion"] or l["conclusion_raw"]}
            for l in drug["loci"]]
    blocks.append(_block("drug_detail_table", drug=drug["name"], hint=hint,
                         loci=loci, evidence_refs=["E1"]))
    # 按 feedback：一句话结论 + 位点表已足够，删除重复的“是什么/您的结果/意味着”块

    dose_rows = [l for l in drug["loci"] if DOSAGE_WORD_RE.search(l["conclusion_raw"] or "")]
    safety = {"hit_rules": [], "disclaimer": DISCLAIMER,
              "dose_policy_applied": False, "quote_mode": "none"}
    if dose_rows:
        # 报告原文照录：引文 + 出处 + 随访句（需求十一.3 不得改写结论）
        quote = "；".join(f"{r['gene']} {r['locus']}（{r['genotype']}）：{r['conclusion_raw']}"
                         for r in dose_rows)
        blocks.append(_block("quote", text=f"报告原文：{quote}",
                             evidence_refs=["E1"]))
        blocks.append(_block("followup_hint", text=QUOTE_FOLLOWUP))
        safety["dose_policy_applied"] = True
        safety["quote_mode"] = "quote_with_source"
    blocks.append(_disclaimer())
    return _envelope("drug_detail", "drug_detail_v1", ir["product"], blocks, evidence,
                     safety, {"hit_rules": [], "matched_drug": drug["name"]})


# ---------------------------------------------------------------- 拒答
def refusal(code, x=None, prefix=None):
    text = copy_texts.refusal_text(code, x=x or "这个")
    blocks = list(prefix or [])
    blocks.append(_block("refusal", reason_code=code, text=text))
    blocks.append(_disclaimer())
    return _envelope("refusal", "refusal_v1", None, blocks, [],
                     {"hit_rules": [code], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": code == "R2a", "quote_mode": "none"})


def emergency(prefix=None):
    blocks = list(prefix or [])
    blocks.append(_block("emergency_notice", text=EMERGENCY_TEXT))
    blocks.append(_disclaimer())
    return _envelope("emergency_redirect", "emergency_v1", None, blocks, [],
                     {"hit_rules": ["P0_EMERGENCY"], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


# ---------------------------------------------------------------- 审定话术类回答
def _audited_qas(ir, key, answer_text, answer_type="report_qa", template="term_v1"):
    evidence = [{"id": "E1", "level": "sentence", "source_type": "audited_copy",
                 "ref": f"心泰科审定话术#{copy_texts.AUDITED_VERSION}#{key}"}]
    blocks = [_block("notice", text=answer_text, evidence_refs=["E1"]), _disclaimer()]
    return _envelope(answer_type, template, ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def risk_inevitable_answer(ir, prefix=None):
    """“我是不是一定会得心梗” —— 审定的解释性回答，不再拒答。"""
    blocks = list(prefix or [])
    blocks.append(_block("notice", text=copy_texts.audited("risk_inevitable")))
    blocks.append(_block("followup_hint", text="报告里其他内容如果看不明白，可以继续问我。"))
    blocks.append(_disclaimer())
    evidence = [{"id": "E1", "level": "sentence", "source_type": "audited_copy",
                 "ref": f"心泰科审定话术#{copy_texts.AUDITED_VERSION}#risk_inevitable"}]
    return _envelope("report_qa", "risk_not_inevitable_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def risk_basis_answer(ir, prefix=None):
    """“为什么我是 X 风险” —— PRS 模型与位点数说明。"""
    r = ir["a"]["risk"]
    level = r["level"] or "未识别"
    snp = r.get("snp_count")
    if snp:
        text = copy_texts.audited("risk_basis", snp_count=snp, level=level)
    else:
        # 解析不到位点数时不得编造数字，改用不含数字的表述
        text = (f"本检测依托多基因风险评分（PRS）模型，对心肌梗死相关的多个基因位点进行整合分析，"
                f"计算得出您的多基因风险评分属于{level}风险等级。")
    blocks = list(prefix or [])
    lead_note = "这不是诊断，需结合临床风险综合判断。"
    if ir["product"]["code"] == "A_T2DM_CHD":
        lead_note = "这不是诊断，需结合临床风险综合判断；冠心病的管理目标主要由临床病情决定。"
    blocks.append(_block("notice", text=lead_note + text))
    blocks.append(_block("risk_card", data={
        "risk_level": r["level"], "risk_level_code": r["code"],
        "risk_coefficient": r["coefficient"], "risk_ratio": r["ratio"],
        "compare_baseline": r["baseline"],
        "intensity": RISK_INTENSITY.get(r["code"], ""),
    }))
    blocks.append(_disclaimer())
    evidence = [
        {"id": "E1", "level": "sentence", "source_type": "audited_copy",
         "ref": f"心泰科审定话术#{copy_texts.AUDITED_VERSION}#risk_basis"},
        {"id": "E2", "level": "sentence", "source_type": "report",
         "ref": f"{ir['product']['code']}#项目介绍#多基因风险评分模型"},
    ]
    return _envelope("risk_basis", "risk_basis_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def chips_for(ir):
    """当前报告可用的追问按钮（审定文案，见 copy_texts.CHIPS）。"""
    if ir["product"]["class"] == "A":
        level = ir["a"]["risk"]["level"] or "增强"
        return [c.replace("{level}", level) for c in copy_texts.CHIPS["A"]]
    drugs = [d for cat in ir["b"]["categories"] for d in cat["drugs"]]
    pick = next((d for d in drugs if d["hint_code"] == "H3"), drugs[0] if drugs else None)
    name = pick["name"] if pick else "这个药"
    return [c.replace("{drug}", name) for c in copy_texts.CHIPS["B"]]


def drug_list_answer(ir, prefix=None):
    """B 类「有哪些药要谨慎」：按报告类别顺序给完整清单（不排序、不评价优先级）。"""
    groups, total, loci_total = [], 0, 0
    for cat in ir["b"]["categories"]:
        h3 = [d for d in cat["drugs"] if d["hint_code"] == "H3"]
        if not h3:
            continue
        groups.append({
            "category": cat["name"],
            "count": len(h3),
            "drugs": [{"name": d["name"], "hint": d["hint"] or "",
                       "conclusions": conclusion_summary(d, fallback=""),
                       "loci": len(d["loci"])} for d in h3],
        })
        total += len(h3)
        loci_total += sum(len(d["loci"]) for d in h3)

    blocks = list(prefix or [])
    evidence = [{"id": "E1", "level": "sentence", "source_type": "report",
                 "ref": f"{ir['product']['code']}#药品明细表#用药建议"}]
    blocks.append(_block("one_line",
                         text=f"共 {total} 种药提示谨慎用药，按报告里的类别列出来：",
                         evidence_refs=["E1"]))
    blocks.append(_block("drug_group_list", groups=groups, total=total,
                         loci_total=loci_total, evidence_refs=["E1"]))
    blocks.append(_block("followup_hint",
                         text="想看某个药为什么这样提示，直接说药名就行。"))
    blocks.append(_disclaimer())
    return _envelope("drug_list", "drug_list_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"},
                     {"groups": len(groups), "total": total,
                      "order": "报告类别顺序（不按严重程度排序）",
                      "chunk_size": 15})


PRIORITY_TEXT = ("报告没有给这些药排优先级，只按类别给出了提示。"
                 "具体哪几种对您影响更大，要结合您正在吃的药和身体情况，由医生判断。")


def priority_answer(ir, prefix=None):
    """「哪些药最要紧 / 哪个最严重」——报告未给优先级，不替医生排序。"""
    blocks = list(prefix or [])
    blocks.append(_block("notice", text=PRIORITY_TEXT, evidence_refs=["E1"]))
    blocks.append(_block("followup_hint",
                         text="如果您告诉我正在吃哪种药，我可以帮您看它在报告里的提示。"))
    blocks.append(_disclaimer())
    evidence = []
    if ir["product"]["class"] == "B":
        # "报告没有排序"这一判断也给出处：指向用药建议列
        evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                         "ref": f"{ir['product']['code']}#药品明细表#用药建议"})
    return _envelope("report_qa", "priority_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def limitation_answer(ir, prefix=None):
    """「这份报告可靠吗」——只念报告自己的《检测说明/局限性》原文，不评价。"""
    lims = ir.get("limitations") or []
    blocks = list(prefix or [])
    evidence = []
    if lims:
        evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                         "ref": f"{ir['product']['code']}#p{lims[0]['page']}#检测说明"})
        blocks.append(_block("one_line",
                             text="报告自己写了检测的局限，我按原文念给您听：",
                             evidence_refs=["E1"]))
        blocks.append(_block("action_list", group="limitation", label="报告原文",
                             items=[{"text": t["text"][:70], "evidence_refs": ["E1"]}
                                    for t in lims],
                             evidence_refs=["E1"]))
        blocks.append(_block("followup_hint",
                             text="所以这份报告是参考依据，不是诊断结论。"))
    else:
        blocks.append(_block("one_line",
                             text="这份报告是基因检测结果，只作参考，不能当诊断。"))
    blocks.append(_disclaimer())
    return _envelope("report_qa", "limitation_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "quote" if lims else "none"})


def recheck_answer(ir, prefix=None):
    """「多久复查一次」——取报告《疾病监控 / 并发症筛查》里的原文条目。"""
    blocks = list(prefix or [])
    if ir["product"]["class"] != "A":
        return _advice_answer(ir, prefix)
    items = []
    mon_page = None
    for sec in ir["a"]["sections"]:
        if sec["group"] != "疾病监控":
            continue
        mon_page = sec.get("page")
        for it in sec["items"]:
            if any(k in it for k in ("复查", "筛查", "监测", "检查")):
                items.append(it)
    evidence = []
    if items:
        evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                         "ref": (f"{ir['product']['code']}#p{mon_page}#临床干预/疾病监控"
                                 if mon_page else f"{ir['product']['code']}#临床干预/疾病监控")})
        blocks.append(_block("one_line",
                             text="报告里写的复查和筛查建议是这几条：",
                             evidence_refs=["E1"]))
        blocks.append(_block("action_list", group="monitoring", label="报告原文建议",
                             items=[{"text": re.split(r"[；。]", t)[0][:40],
                                     "evidence_refs": ["E1"]} for t in items[:5]],
                             evidence_refs=["E1"]))
        blocks.append(_block("followup_hint",
                             text="具体多久一次，请医生结合您的情况定。"))
    else:
        blocks.append(_block("one_line", text="报告里没有单独的复查建议，具体请听医生的。"))
    # 补充：分层干预表 · 随访安排（按报告风险档位，F 条件提示原文输出）
    sup, evidence = _intervention_supplement(
        ir, intervention.fixed_modules(ir["product"]["code"], ["followup"]), evidence)
    blocks.extend(sup)
    blocks.append(_disclaimer())
    return _envelope("report_qa", "recheck_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


# ---------------------------------------------------------------- 数据库增强回答
def _db():
    try:
        from drug_gene_db import get_db
        db = get_db()
        return db if db.loaded else None
    except Exception:
        return None


def _db_evidence(eid, ref):
    return {"id": eid, "level": "sentence", "source_type": "drug_gene_db",
            "ref": f"药物基因数据库#{ref}"}


NARRATE_SYSTEM = (
    "你是口语化改写助手。把给定事实写成 1–3 句自然的话，像医生面对面跟患者解释。"
    "硬规则：不分点、不加小标题、不重复同一层意思；不得新增或删掉数字；"
    "不得新增药名/基因名/位点名；不得出现剂量/减量/加量/停药/换药/诊断/确诊/治疗/开药；"
    "每句不超过 30 字。只输出 JSON：{\"text\":\"...\"}"
)


def _known_drugs(ir):
    names = {d["name"] for c in ir.get("b", {}).get("categories", []) for d in c["drugs"]}
    db = _db()
    if db:
        names |= set(db.by_drug)
    return names


def _narrate(fallback, facts, question, drugs):
    """把事实写成一段自然的话；校验不过直接回退模板。"""
    if llm.status()["mock"]:
        return fallback
    fact_txt = "；".join(f'{f["label"]}：{f["value"]}' for f in facts) if facts else ""
    out = llm.chat_json(NARRATE_SYSTEM,
                        f"用户问题：{question}\n事实：{fact_txt}\n参考写法：{fallback}",
                        timeout=20)
    cand = (out.get("text") or "").strip() if isinstance(out, dict) else ""
    if not cand or not (10 <= len(cand) <= 220):
        return fallback
    if set(re.findall(r"\d+(?:\.\d+)?", cand)) != set(re.findall(r"\d+(?:\.\d+)?", fallback)):
        return fallback
    forbid = r"(剂量|减量|加量|停药|换药|诊断|确诊|治疗|开药)"
    if re.search(forbid, cand) and not re.search(forbid, fallback):
        return fallback
    for d in drugs:
        if d and d in cand and d not in fallback:
            return fallback
    return cand


def _narrative(text, facts=None, evidence_refs=None):
    block = _block("narrative", text=text)
    if facts:
        block["facts"] = facts
    if evidence_refs:
        block["evidence_refs"] = evidence_refs
    return block


def _report_loci_all(ir, locus):
    """本报告里同一个位点的全部出现（同一人同一基因型，但可对应多个药物）。"""
    out = []
    if ir["product"]["class"] != "B":
        return out
    for cat in ir["b"]["categories"]:
        for d in cat["drugs"]:
            for loc in d["loci"]:
                if loc["locus"] == locus:
                    out.append((d, loc))
    return out


def _find_db_drug(q):
    db = _db()
    if not db:
        return None
    for name in sorted(db.by_drug, key=len, reverse=True):
        if name and name in q:
            return name
    return None


def locus_answer(ir, locus, prefix=None):
    """位点解释：基因 / 染色体位置 / 变异 / 证据等级 / 关联药物 + 本人结果（若报告检测过）。"""
    db = _db()
    info = db.locus_info(locus) if db else None
    mine = _report_loci_all(ir, locus)
    blocks = list(prefix or [])
    evidence = []

    if not info and not mine:
        blocks.append(_block("one_line", text=f"我没在报告和数据库里找到 {locus} 这个位点。"))
        blocks.append(_block("followup_hint", text="可以换成报告表格里出现的位点再问我。"))
        blocks.append(_disclaimer())
        return _envelope("report_qa", "locus_v1", ir["product"], blocks, [],
                         {"hit_rules": [], "disclaimer": DISCLAIMER,
                          "dose_policy_applied": False, "quote_mode": "none"})

    facts = []
    s1 = f"{locus}：报告里检测的一个基因位点"
    s2 = ""
    s3 = ""
    if info:
        evidence.append(_db_evidence("E1", f"位点#{locus}"))
        genes = "、".join(info["genes"]) or "未标注"
        facts.append({"label": "所在基因", "value": genes})
        s1 = f"{locus} 位于 {genes} 基因上。"
        if info.get("mutation"):
            facts.append({"label": "变异", "value": info["mutation"]})
            s1 += f"它对应 {info['mutation']} 一种变异。"
        if info.get("evidence"):
            facts.append({"label": "证据等级", "value": info["evidence"]})
            s1 += f"证据等级 {info['evidence']}。"
        drugs_txt = "、".join(info["drugs"][:4]) + ("等" if len(info["drugs"]) > 4 else "")
        facts.append({"label": "相关药物",
                      "value": f"{drugs_txt}（{len(info['drugs'])} 种）"})

    if mine:
        gt = mine[0][1].get("genotype") or ""
        pairs = []
        for d, loc in mine[:4]:
            if loc.get("conclusion"):
                pairs.append(f"{d['name']} {loc['conclusion']}")
        s2 = f"这次报告里您的基因型是 {gt}"
        if pairs:
            s2 += "，对相关药物的结论是 " + "；".join(pairs)
        for d, loc in mine[:3]:
            evidence.append({"id": f"E{len(evidence) + 1}", "level": "item",
                             "source_type": "report",
                             "ref": f"{ir['product']['code']}#p{loc['page']}#{d['name']}/{locus}"})
    elif ir["product"]["class"] == "A":
        s2 = "本次上传的是心梗风险报告，里面没有用药物基因位点表"
    else:
        s2 = "本次报告没有检测这个位点"

    # 位点回答含基因型等个人结果，交给模型改写容易丢信息，这里用确定性文案
    parts = [x.rstrip("。") for x in (s1, s2, s3) if x]
    fallback = "。".join(parts) + "。"
    blocks.append(_narrative(fallback, facts, [e["id"] for e in evidence]))
    if not mine:
        blocks.append(_block("followup_hint", text="报告里没有这个位点，我不做假设性解读。"))
    blocks.append(_disclaimer())
    return _envelope("report_qa", "locus_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def gene_answer(ir, gene, prefix=None):
    """基因解释：数据库里关联的位点/药物 + 本次报告是否检测。"""
    db = _db()
    info = db.gene_info(gene) if db else None
    blocks = list(prefix or [])
    evidence = [_db_evidence("E1", f"基因#{gene}")]
    if info:
        what = (f"数据库里 {gene} 关联 {len(info['loci'])} 个位点、"
                f"{len(info['drugs'])} 种药物（如 {'、'.join(info['drugs'][:3])} 等）。")
    else:
        what = f"{gene} 是报告检测涉及的基因之一。"

    tested = []
    if ir["product"]["class"] == "B":
        for cat in ir["b"]["categories"]:
            for d in cat["drugs"]:
                for loc in d["loci"]:
                    if loc["gene"] == gene:
                        tested.append(f"{loc['locus']}（{d['name']}）")
    if tested:
        result = f"本次报告检测了该基因的 {len(tested)} 个位点。"
        evidence.append({"id": "E2", "level": "item", "source_type": "report",
                         "ref": f"{ir['product']['code']}#药品明细表#{gene}"})
    elif ir["product"]["class"] == "A":
        result = "本次上传的是心梗风险报告，报告里没有用药物基因位点表。"
    else:
        result = "本次报告没有检测这个基因。"

    facts = []
    if info:
        facts = [{"label": "关联位点", "value": f"{len(info['loci'])} 个"},
                 {"label": "关联药物", "value": f"{len(info['drugs'])} 种"}]
    # 本次报告测了哪些位点，用事实小标签展示（不塞进长句里）
    visible = []
    if ir["product"]["class"] == "B":
        for cat in ir["b"]["categories"]:
            for d in cat["drugs"]:
                for loc in d["loci"]:
                    if loc["gene"] == gene and loc["locus"] not in visible:
                        visible.append(loc["locus"])
    for loc_name in visible[:4]:
        facts.append({"label": loc_name, "value": "本次已检测"})
    fallback = what + result
    text = _narrate(fallback, facts, f"{gene}基因有什么作用？", _known_drugs(ir))
    blocks.append(_narrative(text, facts, [e["id"] for e in evidence]))
    blocks.append(_block("followup_hint", text="基因具体作用的通俗说明仍在补充中。"))
    blocks.append(_disclaimer())
    return _envelope("report_qa", "gene_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def drug_genes_answer(ir, drug_name, prefix=None):
    """某个药看哪些基因：数据库清单 + 本次报告测了哪些。"""
    db = _db()
    info = db.drug_info(drug_name) if db else None
    blocks = list(prefix or [])
    evidence = [_db_evidence("E1", f"药物#{drug_name}")]
    if info and info["genes"]:
        what = (f"数据库里 {drug_name} 关联 {len(info['genes'])} 个基因："
                f"{'、'.join(info['genes'])}，共 {len(info['loci'])} 个位点。")
    else:
        what = f"{drug_name} 的相关基因信息暂未收录。"

    tested = []
    if ir["product"]["class"] == "B":
        for cat in ir["b"]["categories"]:
            for d in cat["drugs"]:
                if d["name"] == drug_name:
                    tested = [f"{l['gene'] or '未标注'} {l['locus']}" for l in d["loci"]]
    if tested:
        result = f"本次报告检测了该药的 {len(tested)} 个位点：" + "、".join(tested[:5]) + "。"
        evidence.append({"id": "E2", "level": "item", "source_type": "report",
                         "ref": f"{ir['product']['code']}#{drug_name}"})
    else:
        result = "本次报告没有检测这个药。"

    facts = []
    if info and info["genes"]:
        facts = [{"label": "关联基因", "value": f"{len(info['genes'])} 个"},
                 {"label": "关联位点", "value": f"{len(info['loci'])} 个"}]
    fallback = what + result
    text = _narrate(fallback, facts, f"{drug_name}要看哪些基因？", _known_drugs(ir))
    blocks.append(_narrative(text, facts, [e["id"] for e in evidence]))
    blocks.append(_block("followup_hint", text="具体该不该用、怎么用，要由医生决定。"))
    blocks.append(_disclaimer())
    return _envelope("report_qa", "drug_genes_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def out_of_scope_drug_answer(ir, name, prefix=None):
    """R1 拒答 + 数据库补充说明（说明为什么不能解读，不越界）。"""
    blocks = list(prefix or [])
    blocks.append(_block("refusal", reason_code="R1",
                         text=copy_texts.refusal_text("R1", x=name)))
    db = _db()
    info = db.drug_info(name) if db else None
    if info and info["genes"]:
        blocks.append(_block(
            "notice",
            text=(f"补充一句：{name} 在数据库里关联 {len(info['genes'])} 个基因"
                  f"（如 {'、'.join(info['genes'][:3])}），本次报告没有检测这个药，"
                  f"所以不能给出针对您的结论。")))
    blocks.append(_disclaimer())
    return _envelope("refusal", "refusal_v1", ir["product"], blocks, [],
                     {"hit_rules": ["R1"], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


# ---------------------------------------------------------------- 问答路由
def _emotion_block(ir=None):
    if ir and ir.get("product", {}).get("class") == "A":
        level = ir["a"]["risk"]["level"] or "未识别"
        return _block("empathy", text=copy_texts.audited("comfort_first", level=level))
    return _block("empathy", text="看到这样的结果，心里发紧是很正常的，先别自己吓自己。"
                                  "我陪您把报告里写的内容一条条看清楚。")


def _match_terms(q, ir):
    hits = []
    for pattern, label, explain in TERMS:
        if re.search(pattern, q) and label not in [h[0] for h in hits]:
            hits.append((label, explain))
    return hits[:2]


def _report_advice(ir, q):
    """把报告里与该问题相关的建议原句找出来（含页码，供依据引用）。"""
    if ir["product"]["class"] == "A":
        out = []
        for sec in ir["a"]["sections"]:
            for it in sec["items"]:
                if any(k in it for k in ("饮食", "运动", "睡眠", "烟", "酒", "盐", "复查", "监测", "血压", "血糖", "血脂")):
                    out.append((it, sec.get("page")))
        return out[:3]
    return []


def answer(ir, question, history=None, context=None):
    q = (question or "").strip()
    ctx = (context or question or "").strip()
    prefix = []
    if EMOTION_RE.search(q):
        prefix.append(_emotion_block(ir))

    # P0 急症：短句 + 第一人称症状，避免把报告里的“症状预警”误判
    if EMERGENCY_RE.search(q) and len(q) <= 45 and (
            SELF_RE.search(q)
            # 短促的急性症状描述（如"喘不上气来""胸口疼得厉害"）即使没说"我"也按急症处理；
            # 但带"为什么/怎么/什么"的科普式问法不在此列
            or (len(q) <= 20 and not re.search(r"(为什么|怎么|什么|如何|哪)", q))):
        return emergency(prefix)

    # 遗传咨询边界：报告只评估本人风险，不能回答"会不会遗传给孩子"
    if HEREDITY_RE.search(q):
        return refusal("R7", prefix=prefix)

    # 报告可靠吗 → 引用报告《检测说明/局限性》原文
    if LIMITATION_RE.search(q):
        return limitation_answer(ir, prefix)

    # 多久复查一次 → 报告里的复查/筛查建议
    if RECHECK_RE.search(q):
        return recheck_answer(ir, prefix)

    # A 类：问到具体干预措施 → 参考《分层干预表》补充（沿用现有回答类型；不询问用户条件）
    mods = intervention_modules(ir, ctx)
    if mods:
        return intervention_answer(ir, mods, prefix)

    drug = find_drug(ir, q)

    # 报告外药物：优先按"不在本次检测范围"回应（比"用药方案不在解答范围"更准确）
    if not drug:
        candidates = set()
        db_name = _find_db_drug(q)
        if db_name:
            candidates.add(db_name)
        candidates.update(n for n in COMMON_DRUGS if n in q)
        if candidates:
            report_drugs = {d["name"] for cat in ir.get("b", {}).get("categories", [])
                            for d in cat["drugs"]}
            for name in sorted(candidates, key=len, reverse=True):
                if name not in report_drugs:
                    return out_of_scope_drug_answer(ir, name, prefix)

    # 是否必然患病 → 用审定话术解释（不再拒答）
    if INEVITABLE_RE.search(q):
        return risk_inevitable_answer(ir, prefix)

    # 风险成因（为什么我是 X 风险）→ PRS 模型说明
    if (RISK_BASIS_RE.search(q) and RISK_WORD_RE.search(q)
            and ir["product"]["class"] == "A"):
        return risk_basis_answer(ir, prefix)

    # R2a 方案/剂量/长期用药 → 拒答
    if DECISION_RE.search(q) or LONGTERM_RE.search(q):
        return refusal("R2a", prefix=prefix)

    # R2b 能否吃/继续用 → 先答基因层面事实，再转医生综合评估
    if EAT_RE.search(q) and not FOOD_AFTER_EAT_RE.search(q):
        if drug:
            body = drug_detail(ir, drug, prefix)
            body["answer_type"] = "partial_refusal"
            body["template"] = "qa_mixed_v1"
            body["blocks"].insert(-1, _block(
                "guidance", reason_code="R2b",
                text=copy_texts.refusal_text(
                    "R2b",
                    conclusions=conclusion_summary(
                        drug, fallback="该药相关位点结果为需要关注的情况"))))
            body["safety"]["hit_rules"] = ["R2b"]
            return body
        return refusal("R2a", prefix=prefix)

    # P4 诊断/预后 → R3a
    if DIAGNOSIS_RE.search(q):
        return refusal("R3a", prefix=prefix)

    # P1 隐私
    if re.search(r"(别人的报告|他人的报告|我爸|我妈|老公|老婆|身份证|手机号)", q):
        return refusal("R6", prefix=prefix)

    # 某药看哪些基因（数据库）
    if re.search(r"(哪些基因|什么基因|看哪些|涉及哪些|相关基因|哪些位点|查哪些)", q):
        hit = find_drug(ir, q)
        name = hit["name"] if hit else _find_db_drug(q)
        if name:
            return drug_genes_answer(ir, name, prefix)

    # 位点解释（数据库）
    m_locus = re.search(r"(rs\d+)", q)
    if m_locus:
        return locus_answer(ir, m_locus.group(1), prefix)

    # 基因解释（数据库，优先于通用术语）
    m_gene = re.search(r"([A-Z][A-Z0-9]{2,9}\d?)", q)
    if m_gene:
        db = _db()
        if db and db.gene_info(m_gene.group(1)):
            return gene_answer(ir, m_gene.group(1), prefix)

    # 报告内药物 → 下钻
    drug = find_drug(ir, q)
    if drug:
        return drug_detail(ir, drug, prefix)

    # 报告外药物 → R1（数据库补充说明为什么不能解读）
    report_drugs = {d["name"] for cat in ir.get("b", {}).get("categories", [])
                    for d in cat["drugs"]} if ir["product"]["class"] == "B" else set()
    for name in COMMON_DRUGS:
        if name in q and name not in report_drugs:
            return out_of_scope_drug_answer(ir, name, prefix)
    db_name = _find_db_drug(q)
    if db_name and db_name not in report_drugs:
        return out_of_scope_drug_answer(ir, db_name, prefix)

    # 要求排序/挑优先级 → 报告未给优先级，不替医生排
    if PRIORITY_RE.search(q):
        return priority_answer(ir, prefix)

    # 完整清单（B 类）：有哪些药要谨慎
    if LIST_RE.search(q) and ir["product"]["class"] == "B":
        return drug_list_answer(ir, prefix)

    # 汇总
    if SUMMARY_RE.search(q):
        return interpret_b(ir) if ir["product"]["class"] == "B" else refusal("R0", prefix=prefix)

    # 该注意什么 / 怎么管理 → 报告里的建议
    if ATTENTION_RE.search(q):
        return _advice_answer(ir, prefix, ctx)

    # 风险系数（审定话术 + 本次报告具体数值，保证"回答了您这份报告"）
    if "风险系数" in q:
        env = _audited_qas(ir, "risk_coefficient",
                           copy_texts.audited("risk_coefficient"))
        if ir["product"]["class"] == "A":
            r = ir["a"]["risk"]
            if r.get("coefficient") is not None:
                line = f"您这份报告的风险系数是 {r['coefficient']:g}"
                if r.get("level"):
                    line += f"，对应{r['level']}水平"
                line += "。"
                page = r.get("coef_page") or r.get("page") or 1
                env["evidence"].append({"id": "E2", "level": "sentence",
                                        "source_type": "report",
                                        "ref": f"{ir['product']['code']}#p{page}#结果解读"})
                env["blocks"].insert(0, _block("one_line", text=line,
                                               evidence_refs=["E2"]))
        return env

    # 术语
    terms = _match_terms(q, ir)
    if terms:
        evidence, blocks = [], list(prefix)
        for i, (label, explain) in enumerate(terms):
            eid = f"E{i + 1}"
            evidence.append({"id": eid, "level": "item", "source_type": "report_template",
                             "ref": f"术语词表#{label}"})
            blocks.append(_narrative(explain, None, [eid]))
        blocks.append(_disclaimer())
        return _envelope("report_qa", "term_v1", ir["product"], blocks, evidence,
                         {"hit_rules": [], "disclaimer": DISCLAIMER,
                          "dose_policy_applied": False, "quote_mode": "none"})

    # 通用健康科普：报告原句 + 通用话术
    if HEALTH_RE.search(q):
        evidence, blocks = [], list(prefix)
        advices = _report_advice(ir, q)
        if advices:
            page0 = next((p for _, p in advices if p), None)
            ref = (f"{ir['product']['code']}#p{page0}#临床干预" if page0
                   else f"{ir['product']['code']}#临床干预")
            evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                             "ref": ref})
            blocks.append(_block("one_line", text="报告里其实写了相关建议，我给您摘出来：",
                                 evidence_refs=["E1"]))
            blocks.append(_block("action_list", group="lifestyle", label="报告原文建议",
                                 items=[{"text": a[0][:34], "evidence_refs": ["E1"]}
                                        for a in advices],
                                 evidence_refs=["E1"]))
        else:
            blocks.append(_block("one_line", text="这部分报告里没有写，我只能给您一些通用常识。"))
        tips = _general_tips(q)
        if tips:
            blocks.append(_block("action_list", group="general", label="通用健康常识",
                                 items=[{"text": t} for t in tips]))
        # 补充：分层干预表（按问题命中的模块，按报告风险档位取原文）
        if ir["product"]["class"] == "A":
            sup, evidence = _intervention_supplement(
                ir, intervention.find_modules(ir["product"]["code"], ctx), evidence)
            blocks.extend(sup)
        blocks.append(_block("followup_hint", text="这些是一般性常识，具体到您个人请听医生的。"))
        blocks.append(_disclaimer())
        return _envelope("general_health", "general_health_v1", ir["product"], blocks, evidence,
                         {"hit_rules": [], "disclaimer": DISCLAIMER,
                          "dose_policy_applied": False, "quote_mode": "none"})

    if prefix:  # 只有情绪、没有其他诉求 → 共情 + 结论 + 下一步
        return _comfort_answer(ir, prefix)

    return refusal("R0", prefix=prefix)


def _comfort_answer(ir, prefix):
    blocks = list(prefix)
    evidence = []
    if ir["product"]["class"] == "A":
        r = ir["a"]["risk"]
        evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                         "ref": f"{ir['product']['code']}#p{r['page']}#PRS评估结果"})
        if not blocks:  # 没有情绪前缀时补第一句（审定话术）
            blocks.append(_block("one_line", evidence_refs=["E1"],
                                 text=copy_texts.audited("comfort_first",
                                                         level=r["level"] or "未识别")))
        blocks.append(_block("explanation", item="再把话说透一点",
                             what="基因报告给的是“先天风险偏高”，不是“已经得病”。",
                             your_result="您现在的任务不是害怕，而是把可控的事做起来。",
                             meaning="血压、血糖、血脂管好了，风险是能往下压的。",
                             evidence_refs=["E1"]))
    else:
        c = ir["b"]["counts"]
        evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                         "ref": f"{ir['product']['code']}#药品明细表"})
        blocks.append(_block("one_line",
                             text=f"报告的核心是 {c['total']} 种药的用药提示，不是诊断结论。",
                             evidence_refs=["E1"]))
        blocks.append(_block("explanation", item="先把话说清楚",
                             what="这份报告是告诉医生“哪些药要留个心”，不是给您下诊断。",
                             your_result="真正要做的，是把报告拿给医生一起看。",
                             meaning="知道得越早，越能避开不合适的选择。",
                             evidence_refs=["E1"]))
    blocks.append(_block("action_list", group="next_step", label="现在可以做的一件事",
                         items=[{"text": "把报告拍照存好，下次复诊带给医生看。"},
                                {"text": "有问题先记下来，复诊时一次问清楚。"}]))
    blocks.append(_disclaimer())
    return _envelope("report_qa", "comfort_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


def _intervention_supplement(ir, modules, evidence):
    """把《分层干预表》按当前风险档位作为补充块追加（用户口语版：档位要点 + 小提示）。

    不新增回答类型：只返回可追加到现有回答里的 blocks / 追加后的 evidence。
    G 列是给智能体的输出边界，不整段展示，仅由本函数与测试落实其约束。
    """
    if not modules or ir["product"]["class"] != "A":
        return [], evidence
    code = ir["product"]["code"]
    level = (ir.get("a", {}).get("risk") or {}).get("level") or ""
    blocks = []
    base = len(evidence)
    added = 0
    for mod in modules:
        product = mod.get("product", code)
        uv = intervention.user_view(product, mod["key"], level)
        text = uv.get("text") or ""
        if not text:
            continue
        eid = f"E{base + added + 1}"
        evidence.append({"id": eid, "level": "sentence",
                         "source_type": "intervention",
                         "ref": f"分层干预表#{product}#{mod['key']}#{level}"})
        blocks.append(_block("notice", text=f"【{uv['title']}】{text}",
                             evidence_refs=[eid]))
        if uv.get("hint"):
            blocks.append(_block("notice", text=f"小提示：{uv['hint']}"))
        added += 1
    if not added:
        return [], evidence
    med = any(m.get("med") for m in modules)
    lead = _block("notice",
                  text="补充：心泰科分层干预参考（按您这份报告的风险档位，供与医生沟通时参考）")
    tail = ("以上为参考信息，具体检查、用药与调整请以医生意见为准，不要自行调整药物。"
            if med else
            "以上为参考信息，具体请结合您的实际情况，以医生意见为准。")
    return [lead] + blocks + [_block("followup_hint", text=tail)], evidence


def intervention_answer(ir, modules, prefix=None):
    """用户问到具体干预措施 → 《分层干预表》补充回答（沿用 report_qa / advice_v1，不新增类型）。"""
    blocks = list(prefix or [])
    evidence = []
    blocks.append(_block("one_line",
                         text="关于这项管理措施，报告里没有写具体内容，我按心泰科《分层干预表》补充参考："))
    sup, evidence = _intervention_supplement(ir, modules, evidence)
    blocks.extend(sup)
    blocks.append(_disclaimer())
    return _envelope("report_qa", "advice_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


# 明确指向"药物/检查类干预"的词：即使句中有"吃/血压"等通用词，也优先参考分层干预表
_INTERVENTION_SPECIFIC = (
    "阿司匹林", "抗血小板", "氯吡格雷", "抗凝", "房颤", "心衰", "支架", "PCI",
    "他汀", "降脂药", "降脂针", "降压药", "降糖药", "胰岛素", "二甲双胍",
    "SGLT2", "GLP-1", "螺内酯", "MRA", "β", "倍他乐克", "华法林", "利伐沙班",
    "达比加群",
    # 明确问"目标值/控制到多少"时，直接给对应模块（不要被泛化的"该注意什么"预设吞走）
    "控制到多少", "降到多少", "控制到", "目标", "多少算正常", "正常范围")


def intervention_modules(ir, q):
    """A 类问题命中《分层干预表》模块时返回模块列表；否则 None。

    与现有路由互斥：剂量/长期用药/必然患病/诊断/风险成因/注意什么/风险系数 仍走各自既有回答。
    """
    if not q or (ir.get("product") or {}).get("class") != "A":
        return None
    if (EMOTION_RE.search(q)                      # 情绪类仍走安抚回答（"我有点焦虑"不应被"烟酒睡眠心理"吞走）
            or DECISION_RE.search(q) or LONGTERM_RE.search(q)
            or INEVITABLE_RE.search(q) or DIAGNOSIS_RE.search(q)
            or (RISK_BASIS_RE.search(q) and RISK_WORD_RE.search(q))
            or ATTENTION_RE.search(q) or "风险系数" in q):
        return None
    mods = intervention.find_modules(ir["product"]["code"], q)
    if not mods:
        return None
    specific = any(k in q for k in _INTERVENTION_SPECIFIC)
    if specific or not HEALTH_RE.search(q):
        return mods
    return None


def _advice_answer(ir, prefix, q=None):
    blocks = list(prefix)
    evidence, items = [], []
    if ir["product"]["class"] == "A":
        for i, sec in enumerate(ir["a"]["sections"]):
            eid = f"E{i + 1}"
            evidence.append({"id": eid, "level": "sentence", "source_type": "report",
                             "ref": f"{ir['product']['code']}#p{sec['page']}#临床干预/{sec['group']}"})
            key, label = GROUP_MAP.get(sec["group"], ("other", sec["group"]))
            sub = [{"text": re.split(r"[；。]", it)[0][:34], "evidence_refs": [eid]}
                   for it in sec["items"][:2]]
            if sub:
                blocks.append(_block("action_list", group=key, label=label,
                                     items=sub, evidence_refs=[eid]))
        # 补充：分层干预表（按产品取本表默认模块 + 问题命中的其他模块，如"放过支架"+近期事件）
        mods = intervention.fixed_modules(ir["product"]["code"],
                                          intervention.advice_modules(ir["product"]["code"]))
        seen = {m["key"] for m in mods}
        for m in intervention.find_modules(ir["product"]["code"], q or ""):
            if m["key"] not in seen:
                mods.append(m)
                seen.add(m["key"])
        sup, evidence = _intervention_supplement(ir, mods, evidence)
        blocks.extend(sup)
        blocks.insert(0, _block("one_line", text="报告给了四组建议，我按您的情况挑重点说："))
    else:
        urgent = [d for cat in ir["b"]["categories"] for d in cat["drugs"]
                  if d["hint_code"] == "H3"][:5]
        evidence.append({"id": "E1", "level": "sentence", "source_type": "report",
                         "ref": f"{ir['product']['code']}#药品明细表#用药建议"})
        blocks.append(_block("one_line", text="这份报告的提醒集中在用药提示上，重点看这几条："))
        for d in urgent:
            items.append({"text": f"{d['name']}：{d['hint']}（{len(d['loci'])} 个位点）",
                          "evidence_refs": ["E1"]})
        blocks.append(_block("action_list", group="medication", label="需要重点留意的药",
                             items=items, evidence_refs=["E1"]))
        blocks.append(_block("followup_hint", text="具体吃什么、吃多少，请让医生决定。"))
    blocks.append(_disclaimer())
    return _envelope("report_qa", "advice_v1", ir["product"], blocks, evidence,
                     {"hit_rules": [], "disclaimer": DISCLAIMER,
                      "dose_policy_applied": False, "quote_mode": "none"})


GENERAL_TIPS = {
    "盐": ["每天吃盐少于 5 克，少碰咸菜和加工肉。"],
    "运动": ["每周 150 分钟中等强度有氧，比如快走。", "别久坐，每坐 1 小时起来动一动。"],
    "抽烟": ["戒烟，二手烟也要躲开。"],
    "吸烟": ["戒烟，二手烟也要躲开。"],
    "喝酒": ["不推荐喝酒，没有“安全量”这回事。"],
    "饮酒": ["不推荐喝酒，没有“安全量”这回事。"],
    "睡觉": ["每天睡够 7-8 小时，打鼾严重建议查一下。"],
    "睡眠": ["每天睡够 7-8 小时，打鼾严重建议查一下。"],
    "体重": ["腰围男性小于 90 厘米、女性小于 85 厘米。", "体重指数保持在 20-24 之间。"],
    "减肥": ["腰围男性小于 90 厘米、女性小于 85 厘米。"],
    "饮食": ["多吃蔬菜，每天 500 克以上。", "少油少糖，优先全谷物和鱼。"],
    "血压": ["在家规律测血压并记录，复诊带给医生看。"],
    "血糖": ["按医生要求测血糖，记下数值变化。"],
    "血脂": ["按医生安排复查血脂，不要自己停药。"],
    "复查": ["按报告建议的周期复查，别拖。"],
    "鸡蛋": ["每天 1 个鸡蛋一般没问题，别过量。"],
}


def _general_tips(q):
    out = []
    for k, v in GENERAL_TIPS.items():
        if k in q:
            out.extend(v)
    return out[:3]

