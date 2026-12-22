# -*- coding: utf-8 -*-
"""对话层：让问答像正常对话，而不是一条条孤立的规则命中。

分层（事实层不动）：
    寒暄/元问题 → 多问拆分 → 指代消解 → 预设匹配 → engine.answer()（事实装配）
    → 措辞自然化（LLM 只改说法）+ 事实校验（数字/药名/结论词必须原样保留）
"""
import re

import copy_texts
import engine
import llm
import presets
from enums import DISCLAIMER

# ---------------------------------------------------------------- 会话状态
def new_session():
    return {"history": [], "last_drug": None, "last_locus": None,
            "last_gene": None, "last_intent": None, "turn": 0, "leads": []}


# ---------------------------------------------------------------- 寒暄与元问题
GREET_RE = re.compile(r"^(你好|您好|哈喽|hello|hi|在吗|在不在|早上好|下午好|晚上好)[啊呀哈~！!。.]*$",
                      re.I)
THANKS_RE = re.compile(r"(谢谢|感谢|多谢|谢了|辛苦了|麻烦你了)")
IDENTITY_RE = re.compile(r"(你是谁|你叫什么|你是机器人|你是人吗|你是ai|你是人工智能|你是什么)")
CAPABILITY_RE = re.compile(
    r"(你能做什么|你会什么|你能干什么|有什么功能|能帮我做什么|你能帮|"
    r"怎么用这个|怎么使用这个|^怎么用[啊吗呢?？。.]*$)")
ACK_RE = re.compile(r"^(嗯|哦|噢|好的|好|行|可以|知道了|明白|收到|ok|okay)[啊呀哈~！!。.？?]*$", re.I)
OFFTOPIC_RE = re.compile(r"(天气|股票|基金|彩票|新闻|足球|篮球|电影|游戏|吃饭了吗|星座|讲个笑话|写首诗|翻译|写代码)")


def _env(answer_type, blocks, template="chat_v1"):
    return {"schema_version": engine.SCHEMA_VERSION, "answer_type": answer_type,
            "template": template, "product": None, "blocks": blocks, "evidence": [],
            "safety": {"hit_rules": [], "disclaimer": DISCLAIMER,
                       "dose_policy_applied": False, "quote_mode": "none"},
            "render": {"surface": "web", "tone": "口语化", "max_sentence_chars": 25,
                       "chunk_strategy": "L1_first"},
            "trace": {}}


def greeting(ir):
    name = "心泰科报告解读助手"
    return _env("chitchat", [
        {"type": "one_line", "text": f"您好，我是{name}。"},
        {"type": "followup_hint", "text": "您的报告我已经看完了，可以直接问我报告里的内容。"},
    ])


def identity(ir):
    return _env("chitchat", [
        {"type": "one_line", "text": "我是心泰科的报告解读助手，不是医生。"},
        {"type": "notice", "text": "我只负责把这份基因检测报告里的内容讲清楚，"
                                   "不做诊断、不开药、不判断急症。具体诊疗请以医生意见为准。"},
    ])


def capability(ir):
    if ir["product"]["class"] == "A":
        tips = ["风险档位和风险系数是什么意思", "平时该注意什么", "为什么是这个风险档位"]
    else:
        tips = ["某个药为什么提示谨慎用药", "一共多少种药要谨慎", "某个基因或位点是什么"]
    return _env("chitchat", [
        {"type": "one_line", "text": "我可以帮您把这份报告读明白。"},
        {"type": "action_list", "label": "您可以这样问我", "items": [{"text": t} for t in tips]},
        {"type": "followup_hint", "text": "涉及用药和诊断的问题，我会建议您找医生。"},
    ])


def thanks(ir):
    return _env("chitchat", [{"type": "one_line", "text": "不客气。还有报告里不明白的地方，随时问我。"}])


def ack(ir):
    return _env("chitchat", [
        {"type": "one_line", "text": "好的。"},
        {"type": "followup_hint", "text": "您可以继续问我报告里的内容，比如某个药的提示、某个指标的意思。"},
    ])


def offtopic(ir):
    return _env("chitchat", [
        {"type": "one_line", "text": "这个我帮不上忙。"},
        {"type": "followup_hint", "text": "我只负责解读您这份报告，报告里的内容可以随时问我。"},
    ])


def match_smalltalk(q):
    text = (q or "").strip()
    if not text:
        return ack
    if GREET_RE.match(text):
        return greeting
    if IDENTITY_RE.search(text):
        return identity
    if CAPABILITY_RE.search(text):
        return capability
    if re.fullmatch(r"(谢谢|感谢|多谢|谢了|辛苦了|麻烦你了)[啊呀哈~！!。.]*", text):
        return thanks
    if ACK_RE.match(text):
        return ack
    if OFFTOPIC_RE.search(text):
        return offtopic
    return None


# ---------------------------------------------------------------- 多问拆分
SPLIT_RE = re.compile(r"[？?]+|；|;(?=\s*[那你还另])")


def split_questions(ir, q):
    """一条消息里问了多件事时，拆出前两件。

    例外：若前一件是"事实/下钻"、后一件是"能不能用"，保留整句，
    交给 engine 的拆问法（partial_refusal）处理，避免答案被拆散。
    """
    q = (q or "").strip()
    parts = [p.strip(" ，,。、") for p in SPLIT_RE.split(q) if p and p.strip(" ，,。、")]
    if len(parts) < 2:
        return [q]
    h0 = presets.match_rule(ir, parts[0])
    h1 = presets.match_rule(ir, parts[1])
    if h0 and h1:
        ids = {h0[0]["id"], h1[0]["id"]}
        if ids <= {"b_why_caution", "b_can_eat"}:
            return [q]
        if h0[0]["id"] != h1[0]["id"]:
            return parts[:2]
    return [q]


# ---------------------------------------------------------------- 指代消解
DRUG_PRONOUN = re.compile(r"(它|这个药|那个药|该药|这种药|这药)")
NEXT_DRUG_RE = re.compile(r"(另一个|别的药|其他药|其它的药|还有什么药|还有哪个药)")
LOCUS_PRONOUN = re.compile(r"(这个位点|那个位点|该位点|这位点)")
GENE_PRONOUN = re.compile(r"(这个基因|那个基因|该基因)")


def _next_drug(ir, last):
    if ir["product"]["class"] != "B":
        return None
    drugs = [d for c in ir["b"]["categories"] for d in c["drugs"] if d["hint_code"] == "H3"]
    names = [d["name"] for d in drugs]
    if not names:
        return None
    if last in names:
        return names[(names.index(last) + 1) % len(names)]
    return names[0]


def resolve_pronoun(ir, q, sess):
    """把"它/这个药/另一个/这个位点"替换成上文对象。返回 (新问题, 解析说明)。"""
    note = None
    if NEXT_DRUG_RE.search(q):
        nxt = _next_drug(ir, sess.get("last_drug"))
        if nxt:
            return f"报告说{nxt}要谨慎使用，这是为什么？", f"{nxt}"
    if DRUG_PRONOUN.search(q) and sess.get("last_drug"):
        q2 = DRUG_PRONOUN.sub(sess["last_drug"], q, count=1)
        note = sess["last_drug"]
        return q2, note
    if LOCUS_PRONOUN.search(q) and sess.get("last_locus"):
        return LOCUS_PRONOUN.sub(sess["last_locus"], q, count=1), sess["last_locus"]
    if GENE_PRONOUN.search(q) and sess.get("last_gene"):
        return GENE_PRONOUN.sub(sess["last_gene"], q, count=1), sess["last_gene"]
    return q, note


# ---------------------------------------------------------------- 措辞自然化
POLISH_TYPES = {"report_qa", "drug_detail", "drug_summary", "general_health", "comfort"}
FORBIDDEN_RE = re.compile(r"(剂量|减量|加量|停药|换药|诊断|确诊|治疗|开药|处方)")
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
LEVEL_WORDS = ("轻度增强", "中度增强", "重度增强")

POLISH_SYSTEM = (
    "你是中文润色助手，只改说法、不改事实。硬规则："
    "1) 不得新增或删掉任何数字；2) 不得新增药名、基因名、位点名；"
    "3) 不得出现剂量/减量/加量/停药/换药/诊断/确诊/治疗/开药 等词；"
    "4) 不得下结论、不得给建议；5) 每句不超过 25 字；"
    "6) 原句里的结论词（如“疗效差”“谨慎用药”“不良反应大”）必须保留，不能替换成“提到过”“检测过”这类空话。"
    "lead 字段是一句口语承接语：必须是完整句子、以句号结尾、像人说话"
    "（例如“接着说这个药。”“这条我给您说清楚。”“咱们先看整体。”），6–20 字，"
    "禁止名词短语堆砌，也不要复述用户原话；lead 必须与本轮答案首句的主题一致，"
    "不能答非所问地泛泛承接。"
    '只输出 JSON：{"lead":"一句承接语","rewrites":[{"i":0,"what":"...","your_result":"...","meaning":"..."}]}'
)

# 原句里出现这些词时，改写结果必须保留，否则视为丢事实
KEY_TERMS = ("疗效好", "疗效中等", "疗效正常", "疗效差", "不良反应小", "不良反应中等",
             "不良反应大", "代谢降低", "代谢异常", "正常代谢型", "中间代谢型",
             "谨慎用药", "观察用药", "常规用药", "轻度增强", "中度增强", "重度增强")

LEAD_FALLBACK = {
    "drug_detail": "具体看这个药的情况。",
    "drug_summary": "先说整体情况。",
    "report_qa": "这条我给您解释一下。",
    "general_health": "这块给您几点建议。",
    "comfort": "先别急，我们慢慢说。",
}


def _all_drugs(ir):
    if ir["product"]["class"] != "B":
        return set()
    return {d["name"] for c in ir["b"]["categories"] for d in c["drugs"]}


def _fact_check(orig, new, drugs):
    """改写结果的事实校验：数字一致、无新药名、无禁用词、关键结论词不丢。"""
    if not new or not isinstance(new, str):
        return False
    on, nn = set(NUM_RE.findall(orig)), set(NUM_RE.findall(new))
    if not on.issubset(nn) or not nn.issubset(on):
        return False
    for d in drugs:
        if d and d in new and d not in orig:
            return False
    if FORBIDDEN_RE.search(new) and not FORBIDDEN_RE.search(orig):
        return False
    for term in KEY_TERMS:
        if term in orig and term not in new:
            return False
    if len(new) <= 10 or len(new) > max(60, len(orig) * 2):
        return False
    return True


def polish(env, sess, ir, question):
    """只润色解释段 + 生成一句承接语；失败即保持原样。"""
    if env.get("answer_type") not in POLISH_TYPES:
        return env
    if llm.status()["mock"]:
        return env
    exps = [b for b in env["blocks"] if b["type"] == "explanation"]
    items = [{"i": i, "what": b.get("what", ""), "your_result": b.get("your_result", ""),
              "meaning": b.get("meaning", "")} for i, b in enumerate(exps[:2])]
    head = next((b.get("text") for b in env["blocks"] if b.get("text")), "")
    user = (f"用户问题：{question}\n上一次聊到：{sess.get('last_drug') or sess.get('last_locus') or '无'}\n"
            f"本轮答案首句：{head}\n对话轮次：{sess.get('turn', 0)}\n"
            f"待润色内容（JSON，可能为空）：{items}")
    out = llm.chat_json(POLISH_SYSTEM, user, timeout=20)
    if not isinstance(out, dict):
        return env
    drugs = _all_drugs(ir)
    for rw in (out.get("rewrites") or []):
        try:
            blk = exps[int(rw.get("i"))]
        except (TypeError, ValueError, IndexError):
            continue
        for k in ("what", "your_result", "meaning"):
            orig = (blk.get(k) or "").strip()
            if not orig:            # 空字段不润色，避免模型凭空补出重复内容
                continue
            cand = (rw.get(k) or "").strip()
            if cand and _fact_check(orig, cand, drugs):
                blk[k] = cand
        # 三个字段不允许出现同一句话（保留靠前的，清掉靠后的重复）
        order = ("what", "your_result", "meaning")
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                va = (blk.get(a) or "").strip()
                if va and va == (blk.get(b) or "").strip():
                    blk[b] = ""
    lead = (out.get("lead") or "").strip()
    vague = ("下面", "说说", "报告里", "接下来我", "我们来看")
    # 药物下钻的承接语用确定性模板，避免模型给出与主题不符的空泛承接
    if env.get("answer_type") == "drug_detail":
        drug = next((b.get("drug") for b in env["blocks"] if b["type"] == "drug_detail_table"), None)
        if drug:
            lead = (f"接着说{drug}。" if sess.get("turn", 0) > 0 else f"先看{drug}这个药。")
            vague = ()
    if not lead or any(v in lead for v in vague) or len(lead) > 24 or NUM_RE.search(lead) \
            or FORBIDDEN_RE.search(lead) or lead in sess.get("leads", [])[-3:]:
        lead = LEAD_FALLBACK.get(env.get("answer_type"), "")
        if lead and lead in sess.get("leads", [])[-3:]:
            lead = ""
    if lead:
        env["blocks"].insert(0, {"type": "lead", "text": lead})
        sess.setdefault("leads", []).append(lead)
    return env


# ---------------------------------------------------------------- 澄清反问
CLARIFY_HINT_RE = re.compile(r"(这个|那个|这|那|它|报告|结果|单子|怎么样|啥意思|怎么说|解释一下)")


def needs_clarify(ir, q, sess):
    """问得含糊（短句 + 指代/泛问）且规则没命中时，反问一次，而不是直接拒答。"""
    if sess.get("clarify_count", 0) >= 1:
        return False
    q = (q or "").strip()
    if not (2 <= len(q) <= 14):
        return False
    return bool(CLARIFY_HINT_RE.search(q))


def clarify(ir):
    if ir["product"]["class"] == "A":
        items = ["报告里的风险系数是什么意思", "我平时该注意些什么"]
    else:
        items = ["某种药为什么提示谨慎用药", "一共多少种药要谨慎使用"]
    return _env("clarify", [
        {"type": "one_line", "text": "我没太听明白，您是想问下面哪个？"},
        {"type": "action_list", "label": "您可以这样说", "items": [{"text": t} for t in items]},
        {"type": "followup_hint", "text": "说得具体一点，我就能答上来。"},
    ])


# ---------------------------------------------------------------- 会话更新
def update_session(sess, question, env):
    sess["turn"] = sess.get("turn", 0) + 1
    sess["history"].append({"q": question, "answer_type": env.get("answer_type")})
    sess["history"] = sess["history"][-12:]
    m = re.search(r"(rs\d+)", question)
    if m:
        sess["last_locus"] = m.group(1)
    drugs = _all_drugs_by_name(env, question)
    if drugs:
        sess["last_drug"] = drugs
    return sess


def _all_drugs_by_name(env, question):
    """从本轮问题/回答里更新"上次聊到的药"。"""
    for b in env.get("blocks", []):
        if b["type"] == "drug_detail_table" and b.get("drug"):
            return b["drug"]
        if b["type"] == "one_line" and b.get("text", "").endswith("。"):
            m = re.match(r"^([^：:]{2,8})：", b["text"])
            if m:
                return m.group(1)
    return None


# ---------------------------------------------------------------- 开场白
def opening_block(ir):
    if ir["product"]["class"] == "A":
        level = ir["a"]["risk"]["level"] or "未识别"
        # 分层干预表 G 列：报告首段须同时出现"不是诊断"与"需结合临床风险"
        note = "这不是诊断，需结合临床风险综合判断"
        if ir["product"]["code"] == "A_T2DM_CHD":
            note += "；冠心病的管理目标主要由临床病情决定"
        text = f"报告我看完了：心梗遗传风险是【{level}】。{note}。有不明白的地方，直接问我。"
    else:
        c = ir["b"]["counts"]
        text = (f"报告我看完了：共 {c['total']} 种药，其中 {c['H3']} 种提示谨慎用药。"
                f"想问哪种药，或者先看整体，都可以。")
    return {"type": "lead", "text": text}


def with_opening(env, ir):
    blocks = env.get("blocks") or []
    if blocks and blocks[0]["type"] == "lead":
        return env
    env["blocks"] = [opening_block(ir)] + blocks
    return env


# ---------------------------------------------------------------- 主入口
def converse(ir, sess, question):
    q = (question or "").strip()
    if not q:
        return ack(ir)

    handler = match_smalltalk(q)
    if handler:
        env = handler(ir)
        update_session(sess, q, env)
        return env

    parts = split_questions(ir, q)
    main = parts[0]
    extra = parts[1] if len(parts) > 1 else None

    q2, note = resolve_pronoun(ir, main, sess)

    preset_id = None
    # A 类：具体干预措施先走《分层干预表》补充（避免被泛化的预设误吞，如"吃阿司匹林"）
    env = None
    mods = engine.intervention_modules(ir, q2)
    if mods:
        env = engine.intervention_answer(ir, mods)
        env["trace"]["preset"] = "intervention"
        env["trace"]["preset_source"] = "rule"
        env["trace"]["canonical_question"] = q2
    if env is None:
        hit = presets.match(ir, q2)
        if hit:
            intent, slots, source = hit
            canonical = presets.canonical_question(ir, intent, slots)
            if canonical:
                preset_id = intent["id"]
                env = engine.answer(ir, canonical, context=q2)
                env["trace"]["preset"] = preset_id
                env["trace"]["preset_source"] = source
                env["trace"]["canonical_question"] = canonical
            else:
                env = engine.answer(ir, q2)
        else:
            env = engine.answer(ir, q2)

    # 含糊问句：没有命中任何预设、又落到兜底拒答 → 反问一次
    hit_rules = (env.get("safety") or {}).get("hit_rules") or []
    if preset_id is None and env.get("answer_type") == "refusal" and "R0" in hit_rules \
            and needs_clarify(ir, q2, sess):
        env = clarify(ir)
        sess["clarify_count"] = sess.get("clarify_count", 0) + 1

    env["trace"]["resolved_question"] = q2
    if note:
        env["trace"]["pronoun"] = note

    if note and env.get("answer_type") not in ("refusal", "emergency_redirect"):
        env["blocks"].insert(0, {"type": "lead", "text": f"您说的是{note}。"})

    if extra:
        env["blocks"] = list(env["blocks"])
        env["blocks"].insert(-1, {"type": "followup_hint",
                                  "text": f"您还问了「{extra[:18]}」，我们可以接着聊这个。"})

    env = polish(env, sess, ir, q2)
    update_session(sess, q2, env)
    return env
