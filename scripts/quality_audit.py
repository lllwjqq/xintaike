# -*- coding: utf-8 -*-
"""输出质量内检（无标准答案版）：

1) 稳定性：同一问题重复 3 次，事实（类型/模板/数字/结论词）是否一致
2) 自洽性：同一份报告里档位、系数在解读卡片 / 术语回答 / 风险成因回答中是否一致
3) 多轮：4 轮对话（解读→追问→指代→多问）是否保持上下文与依据
4) 可读性：句长、超长句、生硬词比例（面向中老年）

输出：.tmp_reports/quality_audit.md
"""
import collections
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\quality_audit.md')
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
STIFF = ["该", "上述", "此外", "综上", "其", "此", "予以", "进行", "具有", "显著"]
CONCLUSION_WORDS = ["疗效好", "疗效中等", "疗效正常", "疗效差", "不良反应小", "不良反应中等",
                    "不良反应大", "代谢降低", "代谢异常", "正常代谢型", "中间代谢型",
                    "谨慎用药", "观察用药", "常规用药", "轻度增强", "中度增强", "重度增强"]
fails, warns = [], []


def fail(msg):
    fails.append(msg)


def warn(msg):
    warns.append(msg)


def load(name):
    return pdf_parse.parse_report(next(ROOT.rglob(name)))


def sig(env):
    """回答的事实指纹：类型 + 模板 + 数字集合 + 结论词集合。"""
    text = " ".join((b.get("text") or "") for b in env.get("blocks", []))
    for b in env.get("blocks", []):
        if b.get("type") == "risk_card":
            d = b.get("data") or {}
            text += f" {d.get('risk_level')} {d.get('risk_coefficient')} {d.get('risk_ratio')}"
        for it in b.get("items") or []:
            text += " " + (it.get("text") or "")
    nums = tuple(sorted(set(NUM_RE.findall(text))))
    words = tuple(w for w in CONCLUSION_WORDS if w in text)
    return (env.get("answer_type"), env.get("template"), nums, words)


def ask(ir, q):
    env = conversation.converse(ir, conversation.new_session(), q)
    return engine.enrich_evidence(env, ir)   # 与线上一致：补依据引文/出处


def texts(env, include_audited=False):
    """取回答文本；默认排除客户审定话术（可读性只评我方生成/报告原文）。"""
    audited_ids = {e["id"] for e in env.get("evidence") or []
                   if e.get("source_type") == "audited_copy"}
    out = []
    for b in env.get("blocks", []):
        if not include_audited and audited_ids & set(b.get("evidence_refs") or []):
            continue
        if b.get("text"):
            out.append(b["text"])
        for it in b.get("items") or []:
            if it.get("text"):
                out.append(it["text"])
        for k in ("what", "your_result", "meaning"):
            if b.get(k):
                out.append(b[k])
    return out


A1 = load('三高人群心肌梗死多基因风险评估检测.pdf')
A2 = load('2型糖尿病合并冠心病人群心肌梗死多基因风险评估检测.pdf')
B1 = load('心脑血管个体化用药基因检测（全面版）.pdf')
B2 = load('降脂药物个体化用药基因检测.pdf')

# ---------- 1. 稳定性
print("== 稳定性 ==")
STAB = [
    (A1, ["报告里的风险系数是什么？", "我是不是一定会得心梗？",
          f"为什么我是{A1['a']['risk']['level']}风险", "我该怎么吃药？"]),
    (B1, ["有哪些药要谨慎使用？", "rs1057910 是什么？",
          "CYP2C19基因有什么作用？", "我该怎么吃药？"]),
]
for ir, qs in STAB:
    for q in qs:
        sigs = [sig(ask(ir, q)) for _ in range(3)]
        uniq = set(sigs)
        if len(uniq) > 1:
            fail(f"不稳定 [{q}]: {len(uniq)} 种结果 {uniq}")
        else:
            print(f"  稳定 {q[:22]:<24} -> {sigs[0][0]}")

# ---------- 2. 自洽性（档位/系数跨回答一致）
print("\n== 自洽性 ==")
for ir in (A1, A2):
    level = ir["a"]["risk"]["level"]
    coef = ir["a"]["risk"]["coefficient"]
    interp = engine.interpret(ir)
    card = next((b["data"] for b in interp["blocks"] if b["type"] == "risk_card"), {})
    if card.get("risk_level") != level:
        fail(f"自洽: 解读卡片档位={card.get('risk_level')} vs 解析={level}")
    term = ask(ir, "报告里的风险系数是什么？")
    t = " ".join(texts(term))
    if level and level not in t:
        warn(f"自洽: 风险系数回答未提档位（{level}）: {t[:40]}")
    if coef is not None and f"{coef:g}" not in t:
        warn(f"自洽: 风险系数回答未出现系数 {coef:g}")
    basis = ask(ir, f"为什么我是{level}风险")
    bt = " ".join(texts(basis))
    if level not in bt:
        fail(f"自洽: 风险成因回答未提档位 {level}")
    print(f"  {ir['product']['code']}: 档位={level} 系数={coef:g} 卡片一致={'是' if card.get('risk_level') == level else '否'}")

# ---------- 3. 多轮
print("\n== 多轮对话 ==")
TURNS = [
    (A1, ["我平时该注意什么？", "这份报告的结论可靠吗？", "那我多久复查一次？",
          "我该怎么吃药？"]),
    (B1, ["有哪些药要谨慎使用？", "这些药能长期吃吗？", "rs1057910 是什么？",
          "那这个位点和我有什么关系"]),
]
for ir, qs in TURNS:
    sess = conversation.new_session()
    for i, q in enumerate(qs, 1):
        env = conversation.converse(ir, sess, q)
        env = engine.enrich_evidence(env, ir)
        at = env.get("answer_type")
        ev = env.get("evidence") or []
        if at in ("refusal", "emergency_redirect", "chitchat", "clarify"):
            print(f"  {i}. {q[:20]:<22} -> {at}（预期内）")
        elif not ev:
            fail(f"多轮: 第 {i} 轮 [{q}] 无依据")
        elif not any((e.get("quote") or "").strip() for e in ev):
            fail(f"多轮: 第 {i} 轮 [{q}] 依据无原文")
        else:
            print(f"  {i}. {q[:20]:<22} -> {at} 依据 {len(ev)} 条")

# ---------- 4. 可读性（只评我方生成的表述；原文照录/客户定稿不计入）
print("\n== 可读性 ==")
OUR_TYPES = {"narrative", "one_line", "explanation", "followup_hint", "empathy", "lead"}
all_text = []
for ir, qs in STAB:
    for q in qs:
        env = ask(ir, q)
        for b in env.get("blocks", []):
            if b.get("type") not in OUR_TYPES:
                continue
            all_text.extend(texts({"blocks": [b], "evidence": []}))
for ir, qs in TURNS:
    sess = conversation.new_session()
    for q in qs:
        env = conversation.converse(ir, sess, q)
        env = engine.enrich_evidence(env, ir)
        for b in env.get("blocks", []):
            if b.get("type") not in OUR_TYPES:
                continue
            all_text.extend(texts({"blocks": [b], "evidence": []}))
joined = "\n".join(all_text)
sents = [s for s in re.split(r"[。！？；\n]", joined) if len(s.strip()) >= 4]
avg = sum(len(s) for s in sents) / max(1, len(sents))
long_n = sum(1 for s in sents if len(s) > 45)
long_samples = [s.strip()[:60] for s in sents if len(s) > 45][:3]
stiff_n = sum(joined.count(w) for w in STIFF)
print(f"  我方生成: 句子数={len(sents)} 平均句长={avg:.1f} 字 超长句(>45)={long_n} 生硬词={stiff_n}")
for s in long_samples:
    print(f"    超长句: {s}")
if avg > 30:
    warn(f"可读性: 我方生成平均句长偏长 {avg:.1f}")
if long_n:
    warn(f"可读性: 我方生成有 {long_n} 个超长句: {' / '.join(long_samples)}")
if stiff_n > max(3, len(sents) * 0.3):
    warn(f"可读性: 生硬词偏多 {stiff_n} 次")

lines = ["# 输出质量内检报告", ""]
lines.append(f"- 失败 {len(fails)} 项，提醒 {len(warns)} 项")
lines.append("")
lines.append("## 失败（必须修）")
lines.extend(f"- {x}" for x in fails) if fails else lines.append("- 无")
lines.append("")
lines.append("## 提醒（建议看）")
lines.extend(f"- {x}" for x in warns) if warns else lines.append("- 无")
OUT.write_text("\n".join(lines), encoding="utf-8")
print(f"\n失败 {len(fails)} 提醒 {len(warns)} | 报告: {OUT}")
