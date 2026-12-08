# -*- coding: utf-8 -*-
"""量化 A 类建议条目是否被 [:4] 截断（新批次 11-13 页报告）。"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\补充示例报告(2)')
ITEM_RE = re.compile(r"^[（(]\d+[)）]\s*")
HEAD_RE = re.compile(r"^([1-4])[\.．、]\s*(生活干预|疾病监控|用药管理|症状预警)")


def raw_counts(path):
    ir = pdf_parse.parse_report(path)
    doc = __import__('pymupdf').open(path)
    pnum = pdf_parse.page_number_map(doc)
    page_texts = [(pnum.get(i) or (i + 1), doc[i].get_text()) for i in range(len(doc))]
    doc.close()
    groups, cur = {}, None
    for printed, pt in page_texts:
        for ln in [x.strip() for x in pt.split("\n") if x.strip()]:
            m = HEAD_RE.match(ln)
            if m:
                cur = m.group(2)
                groups.setdefault(cur, [])
                continue
            if cur and ITEM_RE.match(ln):
                item = ITEM_RE.sub("", ln).strip()
                if 4 <= len(item) <= 120:
                    groups[cur].append(item)
    return ir, groups


for p in sorted(ROOT.rglob('*.pdf')):
    if not any(k in p.name for k in ('三高', '2型糖尿病')):
        continue
    ir, groups = raw_counts(p)
    stored = {s["group"]: len(s["items"]) for s in ir["a"]["sections"]}
    raw = {k: len(v) for k, v in groups.items()}
    lost = {k: raw.get(k, 0) - stored.get(k, 0) for k in stored}
    total_raw = sum(raw.values())
    total_stored = sum(stored.values())
    print(f"{p.name[:38]:<40} 存储={stored} 原始={raw} 丢失={lost} 合计 {total_stored}/{total_raw}")
    if total_raw > total_stored:
        for k, v in groups.items():
            if stored.get(k, 0) < len(v):
                print(f"    未入库示例[{k}]: " + " | ".join(x[:30] for x in v[stored.get(k, 0):][:3]))
