# -*- coding: utf-8 -*-
"""调试措辞层：看 LLM 实际返回什么、为什么被过滤。"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, pdf_parse, llm

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

for q in ["报告说呋塞米要谨慎使用，这是为什么？", "一共多少种药要谨慎使用？"]:
    env = engine.answer(B, q)
    print(f"\n问题：{q}")
    print("  原 blocks:", [b["type"] for b in env["blocks"]])
    exps = [b for b in env["blocks"] if b["type"] == "explanation"]
    items = [{"i": i, "what": b.get("what", ""), "your_result": b.get("your_result", ""),
              "meaning": b.get("meaning", "")} for i, b in enumerate(exps[:2])]
    user = f"用户问题：{q}\n上一次聊到：无\n对话轮次：1\n待润色内容（JSON，可能为空）：{items}"
    out = llm.chat_json(conversation.POLISH_SYSTEM, user, timeout=20)
    print("  LLM 返回:", out)
    sess = conversation.new_session()
    env2 = conversation.polish(engine.answer(B, q), sess, B, q)
    print("  polish 后:", [b["type"] for b in env2["blocks"]])
