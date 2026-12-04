# -*- coding: utf-8 -*-
"""盘点当前每类回答的 evidence 结构，找出可溯源缺口。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

CASES = [
    ("A 类解读", A, None),
    ("风险系数", A, "报告里的风险系数是什么？"),
    ("我很害怕", A, "我很害怕"),
    ("B 类解读", B, None),
    ("药物下钻", B, "呋塞米为什么是谨慎用药"),
    ("药物清单", B, "有哪些药要谨慎使用"),
    ("位点解释", B, "rs1057910 是什么"),
    ("基因解释", B, "CYP2C19基因有什么作用"),
    ("报告可靠吗", A, "这份报告的结论可靠吗"),
    ("剂量拒答", B, "我该怎么吃药"),
    ("寒暄", B, "你好"),
]
for name, ir, q in CASES:
    env = engine.interpret(ir) if q is None else conversation.converse(ir, conversation.new_session(), q)
    ev = env.get("evidence") or []
    print(f"\n== {name} ==  {env['answer_type']}/{env['template']}  evidence={len(ev)}")
    for e in ev:
        print(f"   {e.get('id')} | {e.get('source_type')} | level={e.get('level')} | ref={e.get('ref')}")
        extra = set(e.keys()) - {'id', 'source_type', 'level', 'ref'}
        if extra:
            print(f"        附加字段: {extra}")
    if not ev:
        print("   （无依据）")
