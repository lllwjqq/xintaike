# -*- coding: utf-8 -*-
"""v0.2 端到端验证：chips 下发 + 审定文案 + 结构变动。"""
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


for code, expect_types in (
    ("A_SANGAO", ["report_qa", "report_qa", "report_qa", "report_qa", "emergency_redirect", "risk_basis"]),
    ("B_FULL", ["drug_detail", "drug_summary", "report_qa", "partial_refusal", "refusal"]),
):
    r = post("/api/load_sample", {"code": code})
    rid = r["report_id"]
    interp = post("/api/interpret", {"report_id": rid})
    chips = interp.get("chips") or []
    out.append(f"\n===== {code} =====")
    out.append("chips: " + " | ".join(chips))
    check(len(chips) == len(expect_types), f"chips 数量 {len(chips)}")
    check(not any("胸口" in c for c in chips) or code.startswith("A"), "B 类不露出急症按钮")

    for chip, expect in zip(chips, expect_types):
        env = post("/api/chat", {"report_id": rid, "question": chip})["envelope"]
        got = env["answer_type"]
        check(got == expect, f"{chip[:24]} -> {got} (期望 {expect})",
              f"首句：{first_text(env)[:80]}")

# 结构断言
r = post("/api/load_sample", {"code": "B_FULL"})
rid = r["report_id"]
interp = post("/api/interpret", {"report_id": rid})["envelope"]
exps = [b for b in interp["blocks"] if b["type"] == "explanation"]
check(bool(exps) and all(b["meaning"] and "相关位点" not in b["meaning"] for b in exps),
      "B 类重点解释的“意味着”已改为结论摘要",
      " / ".join(f'{b["item"]}={b["meaning"]}' for b in exps))

det = post("/api/chat", {"report_id": rid, "question": "报告说呋塞米要谨慎使用，这是为什么？"})["envelope"]
types = [b["type"] for b in det["blocks"]]
check("explanation" not in types, "drug_detail 已删除 explanation 块", f"blocks={types}")
check("本报告仅从基因层面提示疗效差" in json.dumps(
    post("/api/chat", {"report_id": rid, "question": "报告提示呋塞米要谨慎使用，那我还能吃吗？"})["envelope"],
    ensure_ascii=False), "拆问法使用审定文案且注入“疗效差”")

out.append(f"\n合计失败: {fails}")
pathlib.Path(r'D:\code\xintaike\.tmp_reports\_e2e_v02.txt').write_text("\n".join(out), encoding="utf-8")
print("failures:", fails)
