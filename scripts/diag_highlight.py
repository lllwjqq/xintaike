# -*- coding: utf-8 -*-
"""诊断高亮精度：每条依据的引文 vs 实际高亮的坐标/文字。"""
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import engine, pdf_parse, conversation
import pymupdf

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))
pdf = next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf'))
offset = B.get("page_offset", 0)

CASES = [("B 类解读", None), ("药物下钻-呋塞米", "呋塞米为什么是谨慎用药"),
         ("药物清单", "有哪些药要谨慎使用")]
for name, q in CASES:
    env = conversation.converse(B, conversation.new_session(), q) if q else engine.interpret(B)
    env = engine.enrich_evidence(env, B)
    print(f"\n===== {name} =====")
    for e in env["evidence"]:
        op = e.get("open") or {}
        print(f"  [{e.get('id')}] {e.get('locator')} | page={op.get('page')} anchors={e.get('anchors')}")
        print(f"      引文: {e.get('quote','')[:90]}")
        # 实际高亮命中
        if op.get("page") and e.get("anchors"):
            doc = pymupdf.open(pdf)
            idx = op["page"] + offset - 1
            page = doc[idx]
            hits = []
            for a in e["anchors"]:
                for r in page.search_for(a)[:4]:
                    txt = page.get_text("text", clip=r).strip().replace("\n", " ")
                    hits.append(f"「{a}」→ 命中文字[{txt[:16]}] at ({r.x0:.0f},{r.y0:.0f})")
            print("      实际会高亮: " + " ; ".join(hits[:6]))
            doc.close()
