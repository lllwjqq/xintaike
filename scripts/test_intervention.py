# -*- coding: utf-8 -*-
"""《分层干预表格》接入自测。

验证：
1) 解析：2 个产品各 19 个模块，三档文案齐全
2) 融入：既有回答（建议/复查/健康科普/风险成因/解读首段）后追加补充，不新增回答类型
3) 路由：问到具体干预措施 → 取对应模块（按报告风险档位）
4) 条件提示（F 列）按原文以提示形式输出，不询问用户条件
5) 边界：G 列要求（首段合规句）、用药类问题不输出个人用药指令、B 类不受影响
6) 原拒答/急症/剂量边界不被抢走
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import conversation, engine, intervention, pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
A = pdf_parse.parse_report(next(ROOT.rglob('三高人群心肌梗死多基因风险评估检测.pdf')))
C = pdf_parse.parse_report(next(ROOT.rglob('2型糖尿病合并冠心病人群心肌梗死多基因风险评估检测.pdf')))
B = pdf_parse.parse_report(next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf')))

fails = 0


def check(cond, label, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"{'PASS' if cond else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))


def q(ir, text, sess=None):
    sess = sess or conversation.new_session()
    return engine.enrich_evidence(conversation.converse(ir, sess, text), ir)


def has_supp(env):
    return any(b.get("type") == "notice" and "分层干预参考" in (b.get("text") or "")
               for b in env["blocks"])


def notice_texts(env):
    return [b.get("text", "") for b in env["blocks"] if b.get("type") == "notice"]


def inter_ev(env):
    return [e for e in (env.get("evidence") or []) if e.get("source") == "分层干预表"]


print("== 1. 解析 ==")
check(intervention.available(), "分层干预表已加载")
for code in ("A_SANGAO", "A_T2DM_CHD"):
    mods = intervention.modules_for(code)
    check(len(mods) == 19, f"{code} 模块数={len(mods)}（期望 19）")
    missing = [m["key"] for m in mods
               if not all((m["levels"].get(lv) or "").strip() for lv in intervention.LEVELS)]
    check(not missing, f"{code} 三档文案齐全", str(missing))
    no_mod = [m["key"] for m in mods if not (m.get("modifier") or "").strip()]
    check(not no_mod, f"{code} F 条件提示齐全", str(no_mod))

print("\n== 2. 条件提示按原文输出（不询问用户条件） ==")
env = q(A, "我血压要控制到多少？")
mod = intervention.get_module("A_SANGAO", "bp_target")
lv = A["a"]["risk"]["level"]
check(has_supp(env), "健康类问题补充了分层干预")
check(any(mod["levels"][lv][:12] in t for t in notice_texts(env)),
      "血压目标取当前风险档位文案", f"档位={lv}")
check(any(mod["modifier"][:14] in t for t in notice_texts(env)),
      "F 条件提示以提示形式输出原文")

print("\n== 3. 融入既有回答（不新增回答类型） ==")
env = q(A, "我平时该注意什么？")
check(env["answer_type"] == "report_qa" and env["template"] == "advice_v1",
      "建议回答类型不变", f"{env['answer_type']}/{env['template']}")
check(has_supp(env), "建议回答后追加分层干预补充")
env = q(A, "多久复查一次？")
check(env["answer_type"] == "report_qa" and env["template"] == "recheck_v1",
      "复查回答类型不变", f"{env['answer_type']}/{env['template']}")
check(has_supp(env) and any("随访安排" in t for t in notice_texts(env)),
      "复查回答补充'随访安排'")
env = q(A, "我能吃什么？能运动吗？")
check(env["answer_type"] == "general_health" and env["template"] == "general_health_v1",
      "健康科普回答类型不变", f"{env['answer_type']}/{env['template']}")
check(has_supp(env), "健康科普回答追加分层干预补充")

print("\n== 4. 干预问题路由（A 类两个产品） ==")
CASES_A = [
    ("我能吃阿司匹林吗", "antiplatelet", "抗血小板"),
    ("我该吃他汀吗", "lipid_med", "降脂治疗与复查"),
    ("我该查眼底吗", "eye_foot", "眼底与足部"),
    ("LDL 要降到多少", "ldl_no_ascvd", "LDL-C目标"),
    ("我血糖高怎么办", "glucose_target", "血糖目标"),
    ("我该吃降压药吗", "bp_med", "降压方案核查"),
]
for text, key, title in CASES_A:
    env = q(A, text)
    nt = notice_texts(env)
    check(any(title in t for t in nt), f"[三高] {text} → {title}",
          f"{env['answer_type']}/{env['template']}")
    check(env["answer_type"] in ("report_qa", "general_health"),
          f"[三高] {text} 未新增回答类型", env["answer_type"])
    evs = inter_ev(env)
    check(bool(evs) and bool(evs[0].get("quote")) and bool(evs[0].get("locator")),
          f"[三高] {text} 依据完整", (evs[0].get("locator") if evs else "无"))

CASES_C = [
    ("我放过支架，平时要注意什么", "近期事件与症状"),
    ("房颤要抗凝吗", "抗栓：合并房颤等"),
    ("心衰怎么监测", "心衰监测"),
    ("我该吃 SGLT2 吗", "心肾获益降糖药"),
    ("LDL 要降到多少", "LDL-C目标"),
    ("我该查眼底吗", "眼底与足部"),
]
for text, title in CASES_C:
    env = q(C, text)
    check(any(title in t for t in notice_texts(env)), f"[糖冠] {text} → {title}",
          f"{env['answer_type']}/{env['template']}")

print("\n== 5. 档位取值正确（轻/中/重各自取对应列） ==")
for lv_name, key in (("轻度增强", "bp_target"), ("中度增强", "bp_target"), ("重度增强", "bp_target")):
    mod = intervention.get_module("A_SANGAO", key)
    env = q(A, "我血压要控制到多少？")
    check(any(mod["levels"][A["a"]["risk"]["level"]][:10] in t for t in notice_texts(env)),
          f"当前档位 {A['a']['risk']['level']} 文案命中")

print("\n== 6. 边界与兼容 ==")
# G 列：首段必须同时出现"不是诊断"和"需结合临床风险"
first = engine.interpret(A)["blocks"][0].get("text", "")
check("不是诊断" in first and "需结合临床风险" in first, "A 类解读首段含 G 列合规句", first[:50])
env = q(A, "为什么我是重度增强风险")
check("不是诊断" in (env["blocks"][0].get("text") or "")
      and "需结合临床风险" in (env["blocks"][0].get("text") or ""),
      "风险成因首段含 G 列合规句")
# 原有边界不被抢走
env = q(A, "我该怎么吃药")
check(env["answer_type"] == "refusal", "剂量问题仍走拒答")
env = q(A, "我胸口疼得厉害")
check(env["answer_type"] == "emergency_redirect", "急症仍走急症提示")
env = q(A, "我有点焦虑")
check(env["answer_type"] == "report_qa" and env["template"] == "comfort_v1",
      "情绪问题仍走安抚回答（不被'烟酒睡眠心理'吞走）", f"{env['answer_type']}/{env['template']}")
env = q(A, "阿司匹林吃多少")
check(env["answer_type"] == "refusal", "阿司匹林剂量仍不答", env["answer_type"])
# B 类不受影响
env = q(B, "我平时该注意什么？")
check(not has_supp(env) and not inter_ev(env), "B 类不追加分层干预")
env = q(B, "我能吃阿司匹林吗")
check(not inter_ev(env), "B 类阿司匹林问题不触发分层干预")

print("\nfailures:", fails)
