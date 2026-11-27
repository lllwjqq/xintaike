# -*- coding: utf-8 -*-
"""诊断：哪些回答被硬套成"是什么/您的结果/意味着"三点。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

QS = [
    ("谨慎用药是什么意思？", B),
    ("CYP2C19基因有什么作用？", B),
    ("rs1057910 是什么？", B),
    ("呋塞米要看哪些基因？", B),
    ("为什么我是重度增强风险", A),
    ("我是不是一定会得心梗？", A),
]
for q, ir in QS:
    env = conversation.converse(ir, conversation.new_session(), q)
    print(f"\n{'='*66}\nQ: {q}   ->  {env['answer_type']}/{env['template']}")
    for b in env["blocks"]:
        if b["type"] == "lead":
            print(f"  [承接] {b['text']}")
        elif b["type"] == "one_line":
            print(f"  [结论] {b['text']}")
        elif b["type"] == "narrative":
            facts = " | ".join(f'{f["label"]}:{f["value"]}' for f in b.get("facts") or [])
            print(f"  [自然段] {b['text']}")
            if facts:
                print(f"           facts: {facts}")
        elif b["type"] == "explanation":
            print(f"  [三点] 条目={b.get('item')}")
            print(f"         是什么: {b.get('what')}")
            print(f"         您的结果: {b.get('your_result')}")
            print(f"         意味着: {b.get('meaning')}")
        elif b["type"] == "notice":
            print(f"  [说明] {b['text'][:90]}")
        elif b["type"] == "action_list":
            print(f"  [列表] {b.get('label')} -> {[i['text'][:22] for i in b.get('items', [])]}")
