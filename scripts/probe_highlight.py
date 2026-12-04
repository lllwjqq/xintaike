# -*- coding: utf-8 -*-
import collections, pathlib, re
import pymupdf

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
pdf = next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf'))
doc = pymupdf.open(pdf)


def printed(i):
    lines = [x.strip() for x in doc[i].get_text().split('\n') if x.strip()]
    for ln in reversed(lines[-8:]):
        if re.fullmatch(r'\d{1,2}', ln):
            return int(ln)
    return None


offset = collections.Counter((i + 1) - printed(i) for i in range(len(doc))
                             if printed(i)).most_common(1)[0][0]
TESTS = {
    1: ['检测说明', '仅提示遗传风险', '不能代替', '本报告结果只对本次送检样品负责'],
    2: ['项目介绍', '多基因风险评分', '位点', '839'],
    3: ['生活干预', '疾病监控', '临床干预', '结果解读', 'PRS评估结果', '评估结果'],
    4: ['用药管理', '症状预警', '用药管理', '严禁自行购药'],
}
for pp, anchors in TESTS.items():
    idx = pp + offset - 1
    page = doc[idx]
    print(f'--- 印刷第 {pp} 页 (PDF {idx+1}) ---')
    for a in anchors:
        print(f'  「{a}」 {len(page.search_for(a))}')
