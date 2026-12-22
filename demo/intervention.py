# -*- coding: utf-8 -*-
"""心泰科《分层干预表格》读取与模块路由。

数据源：项目根目录 `分层干预表格201612.xlsx`（客户资料，已 gitignore，不入库）。
结构：每个 sheet 对应一个 A 类产品（04_三高 / 05_糖冠），每行一个干预模块：
  A 干预模块 | B 共同基础/临床规则 | C 轻度增强 | D 中度增强 | E 重度增强
  | F 年龄/条件修正 | G 智能体输出边界

使用原则（按甲方 2026-12-14 反馈）：
- 不新增回答类型：内容只作为现有回答的补充块（按报告的风险档位取 C/D/E 原文逐字展示）；
- 不询问用户条件：F 列"年龄/条件修正"以提示形式原样输出；
- G 列是给智能体的输出边界，用于护栏与测试，不整段展示给用户。
"""
import pathlib
import re
import threading

from openpyxl import load_workbook

try:
    from intervention_user_copy import USER_COPY
except Exception:  # 用户版文案缺失时退回表格原文
    USER_COPY = {}

_ROOT = pathlib.Path(__file__).parent.parent
_XLSX = _ROOT / "分层干预表格201612.xlsx"

_LOCK = threading.Lock()
_CACHE = {"loaded": False, "data": {}}

LEVELS = ("轻度增强", "中度增强", "重度增强")

# 模块标题（规范化后）→ 稳定 key
TITLE_KEYS = {
    "PRS解释": "prs",
    "总体临床风险": "clinical_risk",
    "随访安排": "followup",
    "基础检查": "basic_tests",
    "血压目标": "bp_target",
    "降压方案核查": "bp_med",
    "LDL-C目标:三高且无ASCVD": "ldl_no_ascvd",
    "LDL-C目标:三高且确诊ASCVD": "ldl_ascvd",
    "降脂治疗与复查": "lipid_med",
    "血糖目标": "glucose_target",
    "降糖方案核查": "glucose_med",
    "抗血小板": "antiplatelet",
    "肾脏管理": "kidney",
    "眼底与足部": "eye_foot",
    "影像与功能检查": "imaging",
    "体重与饮食": "weight_diet",
    "运动": "exercise",
    "烟酒睡眠心理": "lifestyle",
    "急性症状": "acute",
    "近期事件与症状": "recent_event",
    "LDL-C目标": "ldl_target",
    "降脂方案与复查": "lipid_med",
    "HbA1c目标": "hba1c",
    "心肾获益降糖药": "cardiorenal_glucose",
    "降压药与心率": "bp_med_hr",
    "抗栓:无抗凝指征": "antithrombotic_no_ac",
    "抗栓:合并房颤等": "antithrombotic_af",
    "肾脏与血钾": "kidney_k",
    "心衰监测": "hf",
    "β受体阻滞剂/MRA": "beta_mra",
    "影像复查:非PCI/稳定": "imaging_non_pci",
    "影像复查:PCI": "imaging_pci",
    "心脏康复与运动": "rehab",
    "营养体重与睡眠": "nutrition",
    "急性症状与出血": "acute_bleed",
}

# 模块路由：按顺序匹配，命中即返回（LDL 双分支见 MULTI）
ROUTES = {
    "A_SANGAO": [
        ("antiplatelet", ["阿司匹林", "抗血小板", "氯吡格雷", "一级预防", "预防用药"]),
        ("lipid_med", ["他汀", "降脂药", "降脂治疗", "降脂方案", "降脂针", "PCSK9", "血脂药"]),
        ("ldl", ["LDL", "低密度", "血脂目标", "血脂控制", "血脂要", "胆固醇",
                 "血脂降到", "血脂多少", "血脂", "甘油三酯"]),
        ("glucose_med", ["降糖药", "降糖方案", "降糖治疗", "二甲双胍", "胰岛素", "阿卡波糖"]),
        ("glucose_target", ["血糖", "糖化", "HbA1c"]),
        ("bp_med", ["降压药", "降压方案", "降压治疗", "血压药"]),
        ("bp_target", ["血压"]),
        ("kidney", ["肾", "尿蛋白", "尿微量", "UACR", "eGFR", "肌酐", "蛋白尿"]),
        ("eye_foot", ["眼底", "眼睛", "视网膜", "足部", "脚", "糖尿病足", "神经病变", "视力"]),
        ("imaging", ["CTA", "冠脉CT", "冠脉造影", "造影", "颈动脉", "超声", "心电图",
                     "负荷", "影像", "冠脉检查", "彩超"]),
        ("basic_tests", ["基础检查", "体检", "检查项目", "检查什么", "查什么",
                         "肝肾功能", "尿常规", "血常规", "查哪些", "该查什么"]),
        ("weight_diet", ["体重", "饮食", "减肥", "腰围", "BMI", "肥胖", "忌口",
                         "吃盐", "盐", "吃什么", "怎么吃"]),
        ("exercise", ["运动", "锻炼", "散步", "跑步", "久坐", "有氧", "游泳", "健身"]),
        ("lifestyle", ["烟", "酒", "睡眠", "睡不好", "焦虑", "打鼾", "情绪", "熬夜", "心理", "失眠"]),
        ("clinical_risk", ["总体风险", "临床风险", "China-PAR", "ASCVD",
                           "10年风险", "心血管风险", "整体风险", "风险有多高"]),
    ],
    "A_T2DM_CHD": [
        ("antithrombotic_af", ["房颤", "抗凝", "华法林", "利伐沙班", "达比加群",
                               "阿哌沙班", "抗凝药"]),
        ("antithrombotic_no_ac", ["阿司匹林", "抗血小板", "氯吡格雷", "替格瑞洛",
                                  "DAPT", "双抗", "抗栓"]),
        ("beta_mra", ["MRA", "螺内酯", "依普利酮", "β受体阻滞剂", "β阻滞剂",
                      "倍他乐克", "美托洛尔", "比索洛尔"]),
        ("cardiorenal_glucose", ["SGLT2", "GLP-1", "心肾获益", "列净", "司美格鲁肽",
                                 "利拉鲁肽", "达格列净", "恩格列净"]),
        ("glucose_med", ["降糖药", "降糖方案", "降糖治疗", "二甲双胍", "胰岛素"]),
        ("hba1c", ["糖化", "HbA1c", "血糖目标", "血糖控制", "血糖"]),
        ("lipid_med", ["他汀", "降脂药", "降脂治疗", "降脂方案", "降脂针", "PCSK9", "血脂药"]),
        ("ldl_target", ["LDL", "低密度", "血脂目标", "血脂控制", "血脂要", "胆固醇",
                        "血脂", "甘油三酯"]),
        ("bp_med_hr", ["降压药", "降压方案", "降压治疗", "血压药", "心率"]),
        ("bp_target", ["血压"]),
        ("hf", ["心衰", "心功能", "水肿", "脚肿", "憋气", "体重增加", "BNP", "NT-proBNP"]),
        ("kidney_k", ["肾", "血钾", "肌酐", "eGFR", "UACR", "尿蛋白", "尿微量"]),
        ("recent_event", ["心梗后", "心梗史", "放过支架", "再梗", "放支架",
                          "搭桥", "CABG", "出院"]),
        ("imaging_pci", ["PCI", "支架", "术后复查", "冠脉影像"]),
        ("imaging_non_pci", ["CTA", "冠脉CT", "冠脉造影", "造影", "颈动脉", "超声",
                             "心电图", "负荷", "影像", "冠脉检查", "彩超"]),
        ("rehab", ["康复", "运动", "锻炼"]),
        ("nutrition", ["体重", "睡眠", "睡不好", "饮食", "烟", "酒", "减肥", "营养", "打鼾"]),
        ("clinical_risk", ["总体风险", "临床风险", "China-PAR", "ASCVD",
                           "10年风险", "心血管风险", "整体风险"]),
        # 糖冠表未单列"眼底与足部""基础检查"，命中时回退用三高表的同模块（见 _lookup）
        ("eye_foot", ["眼底", "眼睛", "视网膜", "足部", "脚", "糖尿病足", "神经病变", "视力"]),
        ("basic_tests", ["基础检查", "体检", "检查项目", "检查什么", "查什么",
                         "肝肾功能", "尿常规", "血常规", "查哪些", "该查什么"]),
    ],
}

# 同一关键词命中多个模块（三高 LDL 两个分支，按是否有 ASCVD 区分；不询问用户，两条都展示）
MULTI = {("A_SANGAO", "ldl"): ["ldl_no_ascvd", "ldl_ascvd"]}

# 干预建议里不应被当成"用药指令"的模块（仍展示原文，但收尾提示更强调遵医嘱）
MED_KEYS = {"antiplatelet", "lipid_med", "glucose_med", "bp_med", "bp_med_hr",
            "beta_mra", "cardiorenal_glucose", "antithrombotic_no_ac",
            "antithrombotic_af", "bp_med", "glucose_med"}

# 默认补充：用户问"平时该注意什么"时附带的模块（按产品取本表自己的模块）
ADVICE_MODULES = ["weight_diet", "exercise", "lifestyle", "followup"]
ADVICE_BY_PRODUCT = {
    "A_SANGAO": ["weight_diet", "exercise", "lifestyle", "followup"],
    # 糖冠表对应模块：营养体重与睡眠 / 心脏康复与运动 / 随访安排
    "A_T2DM_CHD": ["nutrition", "rehab", "followup"],
}


def advice_modules(code):
    """「我平时该注意什么」默认补充的模块（按产品选本表模块，避免跨表回退）。"""
    return ADVICE_BY_PRODUCT.get(code, ADVICE_MODULES)


def _norm_title(title):
    t = re.sub(r"\s+", "", str(title or ""))
    return t.replace("：", ":")


def _load():
    if _CACHE["loaded"]:
        return _CACHE["data"]
    with _LOCK:
        if _CACHE["loaded"]:
            return _CACHE["data"]
        data = {}
        if _XLSX.exists():
            try:
                wb = load_workbook(_XLSX, data_only=True)
                for ws in wb.worksheets:
                    code = None
                    if "三高" in ws.title:
                        code = "A_SANGAO"
                    elif "糖冠" in ws.title:
                        code = "A_T2DM_CHD"
                    if not code:
                        continue
                    modules = []
                    for row in ws.iter_rows(min_row=2, values_only=True):
                        cells = [("" if c is None else str(c).strip()) for c in row]
                        if len(cells) < 7:
                            cells += [""] * (7 - len(cells))
                        title = cells[0]
                        if not title:
                            continue
                        key = TITLE_KEYS.get(_norm_title(title)) or re.sub(r"[^0-9A-Za-z]+", "_", title)
                        modules.append({
                            "key": key,
                            "title": title,
                            "product": code,
                            "sheet": ws.title,
                            "base": cells[1],
                            "levels": {"轻度增强": cells[2], "中度增强": cells[3],
                                       "重度增强": cells[4]},
                            "modifier": cells[5],
                            "boundary": cells[6],
                            "med": key in MED_KEYS,
                        })
                    data[code] = {"sheet": ws.title, "modules": modules,
                                  "by_key": {m["key"]: m for m in modules}}
            except Exception:
                data = {}
        _CACHE["data"] = data
        _CACHE["loaded"] = True
        return data


def available():
    return bool(_load())


def sheet_title(code):
    d = _load().get(code)
    return d["sheet"] if d else "分层干预表"


def modules_for(code):
    d = _load().get(code)
    return d["modules"] if d else []


def get_module(code, key):
    d = _load().get(code)
    if not d:
        return None
    return d["by_key"].get(key)


def _lookup(code, key):
    """先在本产品表找模块；缺模块时回退到另一个 A 类产品表（如糖冠缺"眼底与足部"）。"""
    d = _load().get(code)
    if d and key in d["by_key"]:
        return d["by_key"][key]
    for other, od in _load().items():
        if other != code and key in od["by_key"]:
            return od["by_key"][key]
    return None


def find_modules(code, question):
    """按问题关键词选模块（按 ROUTES 优先级，命中即返回）。"""
    d = _load().get(code)
    if not d or not question:
        return []
    text = question.strip()
    low = text.lower()
    for route_key, kws in ROUTES.get(code, []):
        if any(kw.lower() in low for kw in kws):
            keys = MULTI.get((code, route_key), [route_key])
            mods = [m for m in (_lookup(code, k) for k in keys) if m]
            if mods:
                return mods
    return []


def module_text(code, key, level):
    mod = get_module(code, key)
    if not mod:
        return ""
    return (mod.get("levels") or {}).get(level, "")


def fixed_modules(code, keys):
    d = _load().get(code)
    if not d:
        return []
    return [m for m in (_lookup(code, k) for k in keys) if m]


def user_view(code, key, level):
    """返回面向用户的口语版：{title, text, hint}；无改写时退回表格原文。"""
    mod = get_module(code, key)
    if not mod:
        return {"title": key, "text": "", "hint": ""}
    copy = USER_COPY.get((code, key))
    if copy:
        lv = copy.get("levels") or {}
        return {"title": copy.get("title") or mod["title"],
                "text": lv.get(level) or (mod.get("levels") or {}).get(level, ""),
                "hint": copy.get("hint") or mod.get("modifier") or ""}
    return {"title": mod["title"],
            "text": (mod.get("levels") or {}).get(level, ""),
            "hint": mod.get("modifier") or ""}
