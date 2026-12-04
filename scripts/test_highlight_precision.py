# -*- coding: utf-8 -*-
"""依据高亮精度测试：一条依据只定位一个对象，且高亮命中文字必须就是锚点本身。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse
import pymupdf

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B_PDF = next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf'))
A_PDF = next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf'))
B = pdf_parse.parse_report(B_PDF)
A = pdf_parse.parse_report(A_PDF)
docs = {"B": (pymupdf.open(B_PDF), B.get("page_offset", 0)),
        "A": (pymupdf.open(A_PDF), A.get("page_offset", 0))}

fails = 0


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"{'PASS' if cond else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))


def evidence_of(ir, q, key):
    env = engine.interpret(ir) if q is None else conversation.converse(
        ir, conversation.new_session(), q)
    return engine.enrich_evidence(env, ir)["evidence"], key


CASES = [
    (B, None, "B", "B 类解读"),
    (B, "呋塞米为什么是谨慎用药", "B", "药物下钻"),
    (B, "有哪些药要谨慎使用", "B", "药物清单"),
    (B, "rs1057910 是什么", "B", "位点解释"),
    (B, "CYP2C19基因有什么作用", "B", "基因解释"),
    (A, None, "A", "A 类解读"),
    (A, "我平时该注意什么", "A", "A 类建议"),
]

for ir, q, key, name in CASES:
    evs, _ = evidence_of(ir, q, key)
    doc, off = docs[key]
    print(f"\n== {name} ==  依据 {len(evs)} 条")
    for e in evs:
        op = e.get("open") or {}
        page, anchors = op.get("page"), e.get("anchors") or []
        if not (page and anchors):
            continue
        idx = page + off - 1
        if not (0 <= idx < len(doc)):
            check(False, f"{e.get('id')} 页码越界", f"p{page}")
            continue
        pg = doc[idx]
        bad, found_any = [], False
        for a in anchors:
            hits = pg.search_for(a)
            if not hits:
                continue                    # 允许多锚点兜底：另一个锚点命中即可
            found_any = True
            for r in hits[:4]:
                txt = pg.get_text("text", clip=r).strip().replace("\n", " ")
                norm = "".join(ch for ch in txt if ch not in " \t，。、；：,.;:")
                if not norm.startswith(a):
                    bad.append(f"「{a}」命中到[{txt}]")
        if anchors and not found_any:
            bad.append("所有锚点在该页都找不到")
        check(not bad, f"{e.get('id')} 高亮精准（{anchors}）", "；".join(bad[:3]))
        # 锚点必须能在引文或出处里找到对应，避免"亮的东西没说"
        quote, locator = e.get("quote", ""), e.get("locator", "")
        for a in anchors:
            check(a in quote or a in locator, f"{e.get('id')} 锚点「{a}」与引文/出处对应")

# 汇总依据不应枚举多个药物（避免"引文提 N 个、只亮部分"）
evs, _ = evidence_of(B, None, "B")
summary = next((e for e in evs if "用药建议列" in e.get("locator", "")), None)
if summary:
    drugs = {d["name"] for c in B["b"]["categories"] for d in c["drugs"]}
    mentioned = [d for d in drugs if d in summary.get("quote", "")]
    check(len(mentioned) == 0, "汇总依据不枚举具体药物", f"提到 {mentioned}")
    check(summary.get("anchors") == ["用药建议"], "汇总依据锚点是列表头",
          str(summary.get("anchors")))
else:
    check(False, "找到汇总依据")

# 单药依据只锚定该药
evs, _ = evidence_of(B, "呋塞米为什么是谨慎用药", "B")
check(evs and evs[0].get("anchors") == ["呋塞米"], "单药依据只锚定该药名",
      str(evs[0].get("anchors") if evs else None))

for doc, _ in docs.values():
    doc.close()
print("\nfailures:", fails)
