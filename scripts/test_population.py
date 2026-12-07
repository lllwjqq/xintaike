# -*- coding: utf-8 -*-
"""适用人群确认自测（HTTP）：A 类 8 种组合 + B 类直通 + 网关 + 审计记录。"""
import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8899"
fails = 0


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"{'PASS' if cond else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))


def post(path, body):
    req = urllib.request.Request(BASE + path, method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode()), r.status
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode()), e.code


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read().decode())


def load(code):
    r, _ = post("/api/load_sample", {"code": code})
    return r["report_id"]


def submit(rid, conditions):
    return post("/api/population", {"report_id": rid, "conditions": conditions})


# ---------- A 类：三高（需 3 项全具备）
rid = load("A_SANGAO")
r, _ = post("/api/population_check", {"report_id": rid})
env = r.get("envelope") or {}
form = next((b for b in env.get("blocks", []) if b.get("type") == "population_form"), None)
check(bool(form), "三高产品返回适用人群确认卡片")
labels = [c["key"] for c in (form or {}).get("data", {}).get("conditions", [])]
check(labels == ["bp", "glu", "lipid"], "条件为 高血压/高血糖/高血脂", str(labels))
check((form or {}).get("data", {}).get("uncertain", {}).get("key") == "uncertain",
      "含「我不确定」选项")

# 未确认时解读被拒绝
r2, code = post("/api/interpret", {"report_id": rid})
check(code == 409 and r2.get("error") == "POPULATION_NOT_CONFIRMED",
      "未确认前拒绝生成解读", f"{code} {r2.get('error')}")

# 缺一项 → 不适用
r3, _ = submit(rid, ["bp", "glu"])
check(r3.get("path") == "mismatch", "三高缺一项 → 不适用", str(r3.get("path")))
menv = r3.get("envelope") or {}
text = " ".join(b.get("text", "") for b in menv.get("blocks", []))
check("抱歉，本报告暂不适用于您" in text, "通用回复含官方开头")
check("高血压、高血糖、高血脂" in text, "通用回复说明适用人群")
check("建议携带报告咨询临床医生" in text, "通用回复含就医建议")
check("本检测报告仅对本次送检样本" in text, "通用回复引用报告《检测说明》")
check("科普参考" in text, "通用回复含免责声明")
ev = menv.get("evidence") or []
check(bool(ev and ev[0].get("quote")), "通用回复带可溯源依据",
      (ev[0].get("quote", "")[:40] if ev else "无"))
check(bool(ev and (ev[0].get("open") or {}).get("pdf_page")), "依据可跳转报告页")

# 终止后追问被拒
r4, code = post("/api/chat", {"report_id": rid, "question": "风险系数是什么？"})
check(code == 409 and r4.get("error") == "POPULATION_MISMATCH",
      "不适用后追问被拒绝（只读终止）", f"{code} {r4.get('error')}")

# 「我不确定」→ 不适用
rid = load("A_SANGAO")
r5, _ = submit(rid, ["bp", "glu", "lipid", "uncertain"])
check(r5.get("path") == "mismatch", "勾选「我不确定」→ 不适用")

# 全具备 → 可解读
rid = load("A_SANGAO")
r6, _ = submit(rid, ["bp", "glu", "lipid"])
check(r6.get("path") == "interpret", "三高条件全具备 → 通过")
r7, _ = post("/api/interpret", {"report_id": rid})
check(r7.get("ok") and r7.get("envelope", {}).get("answer_type") == "report_interp",
      "通过后可正常生成解读")
rec = get(f"/api/population_record?report_id={rid}")["population"]
check(len(rec.get("history") or []) >= 1 and rec.get("result") == "applicable",
      "申报记录已保留", json.dumps(rec, ensure_ascii=False)[:80])

# ---------- A 类：糖冠（需 2 项全具备）
rid = load("A_T2DM_CHD")
r8, _ = submit(rid, ["t2dm"])
check(r8.get("path") == "mismatch", "糖冠缺冠心病 → 不适用")
text2 = " ".join(b.get("text", "") for b in (r8.get("envelope") or {}).get("blocks", []))
check("2 型糖尿病合并冠心病人群" in text2, "糖冠产品话术正确")
rid = load("A_T2DM_CHD")
r9, _ = submit(rid, ["t2dm", "chd"])
check(r9.get("path") == "interpret", "糖冠两项全具备 → 通过")
rec2 = get(f"/api/population_record?report_id={rid}")["population"]
check((rec2.get("history") or [{}])[-1].get("selected") == ["t2dm", "chd"],
      "记录勾选项正确")

# 部分满足但非全部（三高只勾两项）已覆盖；再验证 4/8 组合中的空选
rid = load("A_SANGAO")
r10, _ = submit(rid, [])
check(r10.get("path") == "mismatch", "全不勾 → 不适用")

# ---------- B 类：不校验
rid = load("B_FULL")
r11, _ = post("/api/population_check", {"report_id": rid})
check(r11.get("need_population") is False, "B 类产品无需适用人群确认")
r12, _ = post("/api/interpret", {"report_id": rid})
check(r12.get("ok"), "B 类不确认也可直接解读")
r13, _ = submit(rid, [])
check(r13.get("path") == "interpret", "B 类提交为空时直接放行")

print("\nfailures:", fails)
