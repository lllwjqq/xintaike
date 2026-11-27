# -*- coding: utf-8 -*-
"""v0.3 端到端：数据库增强追问 + 交叉校验展示。"""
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
    out.append(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if detail:
        out.append(f"       {detail}")


def first_text(env):
    for b in env["blocks"]:
        if b.get("text"):
            return b["text"]
        if b.get("item") and b.get("what"):
            return f'{b["item"]}：{b["what"]}'
    return ""


health = json.loads(urllib.request.urlopen(BASE + "/api/health").read().decode())
out.append(f"服务健康：db={health.get('db')}")
check(health.get("db", {}).get("rows", 0) > 1000, "数据库已加载（>1000 行）")

r = post("/api/load_sample", {"code": "B_FULL"})
rid = r["report_id"]
prev = r["preview"]
check(bool(prev.get("db_line")), "预览页含数据库核对提示", prev.get("db_line", ""))
check((prev.get("db_check") or {}).get("mismatched") == [], "交叉校验无冲突")

CASES = [
    ("rs1057910 是什么？", "report_qa", "locus_v1"),
    ("CYP2C19基因有什么作用？", "report_qa", "gene_v1"),
    ("华法林要看哪些基因？", "report_qa", "drug_genes_v1"),
    ("奥美拉唑我能吃吗？", "refusal", "refusal_v1"),
    ("rs9999999 是什么", "report_qa", "locus_v1"),
]
for q, atype, tpl in CASES:
    env = post("/api/chat", {"report_id": rid, "question": q})["envelope"]
    ok = env["answer_type"] == atype and env["template"] == tpl
    src = {e["source_type"] for e in env["evidence"]}
    check(ok, f"{q} -> {env['answer_type']}/{env['template']}",
          f"依据来源={src}；首句：{first_text(env)[:70]}")

# R1 增强：用"降压报告 + 华法林"验证（华法林在数据库里、但该报告没检测）
rb = post("/api/load_sample", {"code": "B_BP"})
env = post("/api/chat", {"report_id": rb["report_id"], "question": "华法林我能吃吗？"})["envelope"]
types = [b["type"] for b in env["blocks"]]
notice = next((b["text"] for b in env["blocks"] if b["type"] == "notice"), "")
check(env["answer_type"] == "refusal" and "R1" in (env["safety"].get("hit_rules") or []),
      "报告外药物按 R1 拒答", f"rules={env['safety'].get('hit_rules')}")
check("notice" in types, "R1 拒答含数据库补充说明", notice[:90])

# 确保旧能力未回归
for q, expect in [("报告说呋塞米要谨慎使用，这是为什么？", "drug_detail"),
                  ("报告提示呋塞米要谨慎使用，那我还能吃吗？", "partial_refusal"),
                  ("我该怎么吃药？", "refusal"),
                  ("一共多少种药要谨慎使用？", "drug_summary")]:
    env = post("/api/chat", {"report_id": rid, "question": q})["envelope"]
    check(env["answer_type"] == expect, f"{q} -> {env['answer_type']}", f"期望 {expect}")

out.append(f"\n合计失败: {fails}")
pathlib.Path(r'D:\code\xintaike\.tmp_reports\_e2e_v03.txt').write_text("\n".join(out), encoding="utf-8")
print("failures:", fails)
