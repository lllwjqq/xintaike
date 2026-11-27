# -*- coding: utf-8 -*-
"""端到端冒烟：通过 HTTP 走完整演示流程，记录耗时与关键输出。"""
import json
import pathlib
import time
import urllib.request

BASE = "http://127.0.0.1:8899"
out = []


def post(path, body):
    req = urllib.request.Request(BASE + path, method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode())
    return data, time.time() - t0


def summarize(env):
    types = [b["type"] for b in env["blocks"]]
    first = env["blocks"][0]
    txt = first.get("text") or first.get("item") or ""
    return f'{env["answer_type"]:<16} | {",".join(types)[:70]} | {txt[:40]}'


for code in ("A_SANGAO", "B_FULL"):
    r, dt = post("/api/load_sample", {"code": code})
    out.append(f'--- 样本 {code} 解析 {dt:.2f}s  {r["preview"]["headline"]}')
    rid = r["report_id"]

    env, dt = post("/api/interpret", {"report_id": rid})
    out.append(f'  解读 {dt:.2f}s  {summarize(env["envelope"])}')
    for b in env["envelope"]["blocks"]:
        if b["type"] == "explanation" and b.get("what"):
            out.append(f'    解释段: what={b["what"][:30]}')

    qs = (["报告里的风险系数是什么意思？", "我是不是一定会得心梗？", "我很害怕"]
          if code == "A_SANGAO" else
          ["报告说阿司匹林要谨慎，这是为什么？", "一共几种药要谨慎？",
           "报告说阿司匹林谨慎，那我还能吃吗？", "我胸口疼得厉害"])
    for q in qs:
        env, dt = post("/api/chat", {"report_id": rid, "question": q})
        out.append(f'  {dt:.2f}s  {q[:22]:<24} -> {summarize(env["envelope"])}')
    out.append("")

pathlib.Path(r'D:\code\xintaike\.tmp_reports\_e2e.txt').write_text("\n".join(out), encoding="utf-8")
print("done")
