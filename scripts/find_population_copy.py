# -*- coding: utf-8 -*-
"""在示例报告里找可复用的"适用人群/参考价值有限"官方话术。"""
import pathlib
import re
import pymupdf

ROOTS = [pathlib.Path(r'D:\code\xintaike\示例报告'),
         pathlib.Path(r'D:\code\xintaike\补充示例报告(2)')]
KEYS = ['适用人群', '参考价值', '不属于', '建议携带', '咨询临床', '本产品', '适用', '人群',
        '限制', '说明', '不适用', '仅适用']
seen = set()
for root in ROOTS:
    for p in sorted(root.rglob('*.pdf'))[:40]:
        try:
            doc = pymupdf.open(p)
        except Exception:
            continue
        text = '\n'.join(pg.get_text() for pg in doc)
        doc.close()
        hits = []
        for k in KEYS:
            for m in re.finditer(k, text):
                s = max(0, m.start() - 60)
                snippet = text[s:m.end() + 80].replace('\n', ' ')
                snippet = re.sub(r'\s+', ' ', snippet).strip()
                if snippet in seen:
                    continue
                seen.add(snippet)
                hits.append(snippet)
        if hits:
            print(f"\n### {root.name} / {p.name[:44]}")
            for h in hits[:6]:
                print("   ", h[:150])
