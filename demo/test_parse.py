# -*- coding: utf-8 -*-
"""解析自测：8 份示例报告全部跑一遍，打印关键结果。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import pdf_parse  # noqa: E402

root = pathlib.Path(r'D:\code\xintaike\示例报告')
pdfs = sorted(root.rglob('*.pdf'))
print(f'共 {len(pdfs)} 份\n')
for p in pdfs:
    ir = pdf_parse.parse_report(p)
    if not ir['ok']:
        print('FAIL', p.name, ir['error'])
        continue
    pv = ir['preview']
    print(f"[{ir['product']['code']:<18}] {p.stem[:26]:<28} {pv['headline']}")
    if ir['product']['class'] == 'A':
        secs = ' / '.join(f"{s['group']}({len(s['items'])})" for s in ir['a']['sections'])
        print(f"    建议分组: {secs}")
    else:
        b = ir['b']
        ncat = len(b['categories'])
        print(f"    类别 {ncat} / 药物 {b['counts']['total']} / 位点 {b['loci_total']}"
              f" / warn {len(b['warnings'])}")
        if b['categories']:
            d = b['categories'][0]['drugs'][0]
            print(f"    样例: {b['categories'][0]['name']} > {d['name']} > "
                  f"{d['hint']} ({len(d['loci'])} 位点) e.g. "
                  f"{d['loci'][0]['gene']}/{d['loci'][0]['locus']}/{d['loci'][0]['conclusion']}")
    if ir['warnings']:
        codes = {}
        for w in ir['warnings']:
            codes[w['code']] = codes.get(w['code'], 0) + 1
        print(f'    warnings: {codes}')
