# -*- coding: utf-8 -*-
"""评估候选追问按钮：现有能力下点下去会得到什么。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

A_CAND = [
    "这份报告的结论可靠吗？",
    "多久复查一次？",
    "报告里的症状预警是要我注意什么？",
    "我的结果会遗传给孩子吗？",
]
B_CAND = [
    "有哪些药要谨慎使用？",
    "阿司匹林要看哪些基因？",
    "证据等级是什么意思？",
    "谨慎用药是什么意思？",
    "观察用药和常规用药有什么区别？",
    "这些药能长期吃吗？",
    "哪种药对我最重要？",
]

for title, ir, cands in (("A 类", A, A_CAND), ("B 类", B, B_CAND)):
    print(f"\n===== {title} =====")
    for q in cands:
        env = conversation.converse(ir, conversation.new_session(), q)
        first = next((b for b in env["blocks"] if b.get("text")), {})
        print(f"  {q}")
        print(f"    -> {env['answer_type']}/{env['template']} | {first.get('text','')[:64]}")
