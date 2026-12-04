# -*- coding: utf-8 -*-
"""可溯源率报告：批量跑问题集，统计"依据覆盖率"与缺口清单。

判定口径：
  应有关依据的回答（报告/数据库/审定话术/术语类）
    合格 = 至少 1 条 evidence，且每条都有 quote（原文摘录）+ locator（出处）
    report 类还必须能跳到页码
  无依据类（拒答/寒暄/澄清）
    合格 = 没有 evidence，且有 basis_note（用户能看懂的说明）
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\traceability_report.txt')

A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

# (问题, 报告, 是否应有关依据)
CASES = [
    ("报告里的风险系数是什么？", A, True),
    ("我是不是一定会得心梗？", A, True),
    ("我平时该注意什么？", A, True),
    ("我很害怕", A, True),
    ("为什么我是重度增强风险", A, True),
    ("这份报告的结论可靠吗？", A, True),
    ("多久复查一次？", A, True),
    ("报告说呋塞米要谨慎使用，这是为什么？", B, True),
    ("一共多少种药要谨慎使用？", B, True),
    ("有哪些药要谨慎使用？", B, True),
    ("报告提示呋塞米要谨慎使用，那我还能吃吗？", B, True),
    ("CYP2C19基因有什么作用？", B, True),
    ("rs1057910 是什么？", B, True),
    ("谨慎用药是什么意思？", B, True),
    ("呋塞米要看哪些基因？", B, True),
    ("我能吃什么？能运动吗？", A, True),   # A 类报告有生活方式建议章节
    ("我能吃什么？能运动吗？", B, False),  # B 类报告没有该章节，只能给通用常识
    ("我该怎么吃药？", B, False),
    ("我是不是要心梗了", B, False),
    ("我的结果会遗传给孩子吗", B, False),
    ("这些药能长期吃吗", B, False),
    ("你好", B, False),
    ("这个怎么样", B, False),
]

lines, ok_n, bad_n = [], 0, 0
by_source = {}
for q, ir, need in CASES:
    env = conversation.converse(ir, conversation.new_session(), q)
    env = engine.enrich_evidence(env, ir)
    ev = env.get("evidence") or []
    problems = []
    if need:
        if not ev:
            problems.append("缺少依据")
        for e in ev:
            by_source[e.get("source")] = by_source.get(e.get("source"), 0) + 1
            if not (e.get("quote") or "").strip():
                problems.append(f'{e.get("id")} 无原文引用')
            if not (e.get("locator") or "").strip():
                problems.append(f'{e.get("id")} 无出处')
            if e.get("kind") == "report" and not (e.get("open") or {}).get("page"):
                problems.append(f'{e.get("id")} 无跳转页码')
    else:
        if ev:
            problems.append(f"应无依据却有 {len(ev)} 条")
        if not env.get("basis_note"):
            problems.append("无依据但缺少说明")
    if problems:
        bad_n += 1
    else:
        ok_n += 1
    status = "OK  " if not problems else "缺口"
    lines.append(f"[{status}] {q[:26]:<28} {env['answer_type']:<16} 依据 {len(ev)}"
                 + ("  · " + "；".join(problems) if problems else ""))

total = ok_n + bad_n
lines.append("")
lines.append(f"可溯源合格率：{ok_n}/{total} = {ok_n / total:.0%}")
lines.append(f"依据来源分布：{json.dumps(by_source, ensure_ascii=False)}")
OUT.write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines[-4:]))
print("报告：", OUT)
print("failures:", bad_n)
