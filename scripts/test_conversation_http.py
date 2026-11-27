# -*- coding: utf-8 -*-
"""通过 HTTP 验证对话层（多轮 + 寒暄 + 预设同义）。"""
import json
import pathlib
import urllib.request

BASE = "http://127.0.0.1:8899"
out, fails = [], 0


def post(path, body):
    req = urllib.request.Request(BASE + path, method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    out.append(f"[{'PASS' if cond else 'FAIL'}] {label}" + (f"\n       {detail}" if detail else ""))


r = post("/api/load_sample", {"code": "B_FULL"})
rid = r["report_id"]
env = post("/api/interpret", {"report_id": rid})["envelope"]
check(env["blocks"][0]["type"] == "lead", "解读首块为开场白", env["blocks"][0]["text"])

TURNS = [
    ("你好", "chitchat", None),
    ("阿司匹林为什么是谨慎用药", "drug_detail", "b_why_caution"),
    ("那它要吃多少", "refusal", "b_how_to_take"),
    ("这个药我还能吃吗", "partial_refusal", "b_can_eat"),
    ("另一个呢", "drug_detail", "b_why_caution"),
    ("有多少药得小心一点", "drug_summary", "b_count"),
    ("今天天气怎么样", "chitchat", None),
]
for q, atype, preset in TURNS:
    e = post("/api/chat", {"report_id": rid, "question": q})["envelope"]
    tr = e.get("trace", {})
    ok = e["answer_type"] == atype and (preset is None or tr.get("preset") == preset)
    first = next((b for b in e["blocks"] if b.get("text")), {})
    check(ok, f"{q} -> {e['answer_type']}", f"preset={tr.get('preset')} | {first.get('text','')[:60]}")

# 多问提示
e = post("/api/chat", {"report_id": rid,
                       "question": "一共多少种药要谨慎？那我还能吃阿司匹林吗？"})["envelope"]
hint = any("还问了" in (b.get("text") or "") for b in e["blocks"])
check(hint, "一条问两件事时提示第二问")

out.append(f"\n合计失败: {fails}")
pathlib.Path(r'D:\code\xintaike\.tmp_reports\_conv_http.txt').write_text("\n".join(out), encoding="utf-8")
print("failures:", fails)
