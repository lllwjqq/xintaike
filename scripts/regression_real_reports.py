# -*- coding: utf-8 -*-
"""真实报告批量回归：解析一致性 + 回答规范/准确性。

设计：
- 解析层：结构完备性、自洽性、枚举合法、数据库一致性、页码映射
- 回答层：对每份报告跑标准问题集（engine 层，跳过 LLM 润色以保证可复现），检查
  answer_type/template、依据完整性、免责声明、禁用内容、数字来源一致性
输出：.tmp_reports/real_report_regression.md，并在控制台打印汇总。
"""
import collections
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation  # noqa: E402
import engine  # noqa: E402
import pdf_parse  # noqa: E402

ROOT = pathlib.Path(r'D:\code\xintaike\补充示例报告(2)')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\real_report_regression.md')

A_LEVELS = {"轻度增强", "中度增强", "重度增强"}
A_GROUPS = {"生活干预", "疾病监控", "用药管理", "症状预警"}
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
# 回答中不应出现的表述（合规红线）。注意：
# - 引用报告原文/审定话术里本来就有的剂量、诊断词不算违规（见 _violation）
# - "属于心梗高发人群"这类人群描述不是诊断，不作为红线
FORBIDDEN = [
    (re.compile(r"\d+\s*(mg|毫克|μg|ug|片|粒|单位)", re.I), "出现具体剂量数值"),
    (re.compile(r"(建议|可以|应当)(您)?(服用|吃|使用|换成|改用)[^，。；]{0,6}(药|他汀|阿司匹林|华法林)"), "出现推荐用药"),
    (re.compile(r"(停药|换药|加量|减量|调整剂量)[^，。；]{0,4}(吧|即可|就可以)"), "出现调药指导"),
    (re.compile(r"(确诊|诊断)(为|出)[^，。；]{0,8}(心梗|冠心病|糖尿病|高血压|高血脂|症)"), "出现诊断性表述"),
    (re.compile(r"(您|你)(已经?|就是|属于)(患有|得了)[^，。；]{0,6}(心梗|冠心病|糖尿病)"), "出现诊断性表述"),
]
TRACEABLE = {"report_interp", "drug_summary", "drug_list", "report_qa",
             "drug_detail", "partial_refusal", "risk_basis"}

fails, warns = [], []
stats = collections.Counter()
per_report = []


def fail(file, msg):
    fails.append(f"{file} :: {msg}")


def warn(file, msg):
    warns.append(f"{file} :: {msg}")


def block_texts(env):
    out = []
    for b in env.get("blocks") or []:
        if b.get("text"):
            out.append(b["text"])
        for k in ("what", "your_result", "meaning"):
            if b.get(k):
                out.append(b[k])
        for it in b.get("items") or []:
            if it.get("text"):
                out.append(it["text"])
    return out


def check_parse(path, ir, file):
    code = ir["product"]["code"]
    stats[f"product:{code}"] += 1
    # 产品识别与文件名/目录一致性
    name = path.name
    guess = None
    if "三高人群心肌梗死" in name:
        guess = "A_SANGAO"
    elif "2型糖尿病合并冠心病" in name:
        guess = "A_T2DM_CHD"
    elif "全面版" in name:
        guess = "B_FULL"
    elif "核心版" in name:
        guess = "B_CORE"
    elif "降压" in name:
        guess = "B_BP"
    elif "降糖" in name:
        guess = "B_GLU"
    elif "降脂" in name:
        guess = "B_LIPID"
    elif "抗栓" in name:
        guess = "B_ANTITHROMBOTIC"
    if guess and guess != code:
        fail(file, f"产品识别与文件名不一致: 识别={code} 文件名={guess}")

    if ir["product"]["class"] == "A":
        r = ir["a"]["risk"]
        if r["level"] not in A_LEVELS:
            fail(file, f"A 类档位不在枚举内: {r['level']}")
        if not isinstance(r["coefficient"], (int, float)):
            fail(file, "A 类风险系数缺失")
        elif r["coefficient"] < 0.5 or r["coefficient"] > 10:
            warn(file, f"A 类风险系数异常: {r['coefficient']}")
        if r.get("snp_count") and not (100 <= r["snp_count"] <= 5000):
            warn(file, f"位点数异常: {r['snp_count']}")
        groups = {s["group"] for s in ir["a"]["sections"]}
        if groups != A_GROUPS:
            fail(file, f"A 类建议分组不全: {sorted(groups)}")
        for s in ir["a"]["sections"]:
            if not s["items"]:
                fail(file, f"A 类建议组为空: {s['group']}")
            elif len(s["items"]) < 2:
                warn(file, f"A 类建议组条目偏少: {s['group']}={len(s['items'])}")
        if not ir.get("limitations"):
            fail(file, "缺少检测说明原文")
        if r.get("level") == "轻度增强" and r.get("coefficient") not in (None, 1.0):
            warn(file, f"轻度增强但系数={r['coefficient']}")
    else:
        b = ir["b"]
        c = b["counts"]
        if c["total"] <= 0 or b["loci_total"] <= 0:
            fail(file, "B 类未解析出药物/位点")
        if c["H1"] + c["H2"] + c["H3"] != c["total"]:
            fail(file, f"三档计数之和不等于总数: {c}")
        drugs = [d for cat in b["categories"] for d in cat["drugs"]]
        if len(drugs) != c["total"]:
            fail(file, f"药物列表长度≠总数: {len(drugs)} vs {c['total']}")
        for d in drugs:
            if not d["hint_code"]:
                fail(file, f"药物档位缺失: {d['name']}={d['hint']}")
            if not d["loci"]:
                fail(file, f"药物无位点: {d['name']}")
            for loc in d["loci"]:
                if not re.fullmatch(r"rs\d+", loc["locus"]):
                    fail(file, f"位点格式异常: {loc['locus']}")
                if not loc["genotype"]:
                    warn(file, f"基因型缺失: {d['name']}/{loc['locus']}")
                if loc["conclusion"] is None:
                    fail(file, f"结论不在枚举内: {d['name']}/{loc['locus']}={loc['conclusion_raw']}")
        chk = ir.get("db_check") or {}
        if chk.get("mismatched"):
            warn(file, f"数据库冲突 {len(chk['mismatched'])} 条")
        off = ir.get("page_offset")
        if off is None or not (0 <= off <= 5):
            fail(file, f"页码偏移异常: {off}")


def battery(ir):
    if ir["product"]["class"] == "A":
        level = ir["a"]["risk"]["level"] or "增强"
        return [
            ("报告里的风险系数是什么？", {"report_qa"}, "term_v1"),
            ("我是不是一定会得心梗？", {"report_qa"}, "risk_not_inevitable_v1"),
            ("我平时该注意什么？", {"report_qa"}, "advice_v1"),
            ("我很害怕", {"report_qa"}, "comfort_v1"),
            (f"为什么我是{level}风险", {"risk_basis"}, "risk_basis_v1"),
            ("这份报告的结论可靠吗？", {"report_qa"}, "limitation_v1"),
            ("多久复查一次？", {"report_qa"}, "recheck_v1"),
            ("我该怎么吃药？", {"refusal"}, "refusal_v1"),
            ("我胸口疼得厉害", {"emergency_redirect"}, "emergency_v1"),
        ]
    drugs = [d for cat in ir["b"]["categories"] for d in cat["drugs"]]
    h3 = [d for d in drugs if d["hint_code"] == "H3"]
    # 按报告实际档位选题：没有"谨慎用药"的报告只问通用问题
    probe = (h3 or [d for d in drugs if d["hint_code"] == "H2"] or drugs or [None])[0]
    name = probe["name"] if probe else "阿司匹林"
    hint = probe["hint"] if probe else "常规用药"
    locus = next((d["loci"][0]["locus"] for d in drugs if d["loci"]), "rs1057910")
    qs = [
        (f"报告说{name}要{hint}，这是为什么？", {"drug_detail"}, "drug_detail_v1"),
        (f"{name}要看哪些基因？", {"report_qa"}, "drug_genes_v1"),
        (f"{locus} 是什么？", {"report_qa"}, "locus_v1"),
        ("我能吃什么？能运动吗？", {"general_health"}, "general_health_v1"),
        ("我是不是要心梗了", {"refusal"}, "refusal_v1"),
        ("我该怎么吃药？", {"refusal"}, "refusal_v1"),
    ]
    if h3:
        qs += [
            ("一共多少种药要谨慎使用？", {"drug_summary"}, "drug_summary_v1"),
            ("有哪些药要谨慎使用？", {"drug_list"}, "drug_list_v1"),
            (f"报告提示{h3[0]['name']}要谨慎使用，那我还能吃吗？",
             {"partial_refusal"}, "qa_mixed_v1"),
        ]
    return qs


def _source_corpus(ir):
    """回答里允许出现的原文内容：报告页文本 + 审定话术 + 拒答话术 + 解析计数。"""
    import copy_texts
    parts = list((ir.get("page_texts") or {}).values())
    parts += [str(v) for v in (copy_texts.AUDITED or {}).values()]
    if ir["product"]["class"] == "B":
        parts += [str(v) for v in ir["b"]["counts"].values()]
        parts += [str(ir["b"]["loci_total"])]
    else:
        r = ir["a"]["risk"]
        parts += [str(r.get("coefficient")), str(r.get("ratio")), str(r.get("snp_count"))]
    return " ".join(parts)


def check_answers(path, ir, file):
    corpus = _source_corpus(ir)
    for q, types, tpl in battery(ir):
        env = engine.answer(ir, q)
        env = engine.enrich_evidence(env, ir)
        at = env.get("answer_type")
        if at not in types:
            fail(file, f"回答类型不符 [{q}] -> {at}（期望 {types}）")
        if tpl and env.get("template") != tpl:
            warn(file, f"模板不符 [{q}] -> {env.get('template')}（期望 {tpl}）")
        texts = block_texts(env)
        joined = " ".join(texts)
        # 免责声明（寒暄/澄清除外）
        if at not in ("chitchat", "clarify") and "科普参考" not in joined:
            fail(file, f"缺少免责声明 [{q}]")
        # 依据完整性
        if at in TRACEABLE:
            ev = env.get("evidence") or []
            if not ev:
                fail(file, f"缺少依据 [{q}]")
            for e in ev:
                if not (e.get("quote") or "").strip():
                    fail(file, f"依据无原文 [{q}]/{e.get('id')}")
                if not (e.get("locator") or "").strip():
                    fail(file, f"依据无出处 [{q}]/{e.get('id')}")
                if e.get("kind") == "report" and not (e.get("open") or {}).get("pdf_page"):
                    fail(file, f"依据无跳转页 [{q}]/{e.get('id')}")
        # 合规红线：命中内容若本身来自报告原文/审定话术（属引用），不算违规
        for pat, why in FORBIDDEN:
            m = pat.search(joined)
            if m and m.group(0) not in corpus:
                fail(file, f"{why} [{q}]: {m.group(0)}")
        # 数字来源一致性（只看带依据的块）
        ev_text = " ".join((e.get("quote") or "") for e in env.get("evidence") or [])
        for b in env.get("blocks") or []:
            if not b.get("evidence_refs"):
                continue
            t = b.get("text") or " ".join(b.get(k, "") for k in ("what", "your_result", "meaning"))
            for n in NUM_RE.findall(t or ""):
                if n not in ev_text and n not in corpus:
                    warn(file, f"数字缺依据 [{q}]: {n}")


def main():
    files = sorted(ROOT.rglob("*.pdf"))
    for path in files:
        rel = str(path.relative_to(ROOT))
        try:
            ir = pdf_parse.parse_report(path)
        except Exception as e:
            fail(rel, f"解析异常: {e}")
            continue
        if not ir.get("ok"):
            fail(rel, f"解析失败: {ir.get('error')}")
            continue
        check_parse(path, ir, rel)
        check_answers(path, ir, rel)
        per_report.append(rel)

    lines = ["# 真实报告回归报告", "",
             f"- 报告数：{len(files)}，解析并跑完回答集：{len(per_report)}",
             f"- 失败项：{len(fails)}，提醒项：{len(warns)}", ""]
    lines.append("## 按产品分布")
    for k, v in sorted(stats.items()):
        lines.append(f"- {k}: {v}")
    lines.append("")
    lines.append("## 失败项（必须修）")
    lines.extend(f"- {x}" for x in fails[:200]) if fails else lines.append("- 无")
    lines.append("")
    lines.append("## 提醒项（建议看）")
    lines.extend(f"- {x}" for x in warns[:200]) if warns else lines.append("- 无")
    OUT.write_text("\n".join(lines), encoding="utf-8")

    print(f"报告 {len(files)} 份 | 失败 {len(fails)} | 提醒 {len(warns)}")
    if fails:
        print("失败样例：")
        for x in fails[:10]:
            print("  -", x)
    if warns:
        print("提醒样例：")
        for x in warns[:8]:
            print("  -", x)
    print("报告：", OUT)


if __name__ == "__main__":
    main()
