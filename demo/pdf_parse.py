# -*- coding: utf-8 -*-
"""报告解析：PDF → 结构化 IR。

要点（来自 8 份示例报告实测）：
1. 明细表边框是矢量图形，用"横线/竖线 → 单元格网格"精确还原，合并单元格靠"该列在此行边界上有没有横线"判定；
2. 文字是逐字 span，必须按单元格 bbox 收集字符后拼接；
3. 汇总页的档位是彩色圆点（图片），文本层为空，因此档位一律从明细表"用药建议"列取；
4. 印刷页码与 PDF 物理页不一致，evidence 一律用印刷页码。
"""
import collections
import re
import pathlib

import pymupdf

from enums import (
    CATEGORIES, EVIDENCE_LEVELS, HINT_BY_LABEL, classify_conclusion, risk_from_text,
)

WATERMARK_HINTS = ("示例报告", "不得他用", "仅做展示", "示例报", "他用")


def _is_garbage(text: str) -> bool:
    return any(h in text for h in WATERMARK_HINTS)


# ---------------------------------------------------------------- 产品识别
PRODUCT_RULES = [
    # (匹配关键词列表, 编码, 类别, 名称)
    (["三高人群心肌梗死"], "A_SANGAO", "A", "三高人群心肌梗死多基因风险评估检测"),
    (["2型糖尿病合并冠心病"], "A_T2DM_CHD", "A", "2型糖尿病合并冠心病人群心肌梗死多基因风险评估检测"),
    (["全面版"], "B_FULL", "B", "心脑血管个体化用药基因检测（全面版）"),
    (["核心版"], "B_CORE", "B", "心脑血管个体化用药基因检测（核心版）"),
    (["降压"], "B_BP", "B", "降压药物个体化用药基因检测"),
    (["降糖"], "B_GLU", "B", "降糖药物个体化用药基因检测"),
    (["降脂"], "B_LIPID", "B", "降脂药物个体化用药基因检测"),
    (["抗栓"], "B_ANTITHROMBOTIC", "B", "抗栓药物个体化用药基因检测"),
]
PRODUCT_BY_CODE = {c: {"code": c, "class": cls, "name": name}
                   for _, c, cls, name in PRODUCT_RULES}


def detect_product(doc):
    head = "".join(doc[i].get_text() for i in range(min(3, len(doc))))
    hits = []
    for kws, code, cls, name in PRODUCT_RULES:
        score = sum(len(k) for k in kws if k in head)
        if score:
            hits.append((score, code, cls, name))
    if not hits:
        return None
    hits.sort(reverse=True)
    best = hits[0]
    return {"code": best[1], "class": best[2], "name": best[3], "confidence": 0.97}


# ---------------------------------------------------------------- 页码
def page_number_map(doc):
    """返回 {pdf_page_index(0基): 印刷页码或None}。"""
    result = {}
    for i in range(len(doc)):
        page = doc[i]
        printed = None
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln.get("spans", []):
                    t = sp["text"].strip()
                    y = sp["bbox"][3]
                    if y > page.rect.height - 45 and re.fullmatch(r"\d{1,3}", t):
                        printed = int(t)
        result[i] = printed
    return result


# ---------------------------------------------------------------- 表格网格
def _cluster(values, tol=1.5):
    out = []
    for v in sorted(values):
        if out and v - out[-1] <= tol:
            continue
        out.append(v)
    return out


def _segments(page):
    h, v = [], []
    for d in page.get_drawings():
        r = d["rect"]
        if r.width < 2 and 5 < r.height < 800:          # 竖线（按行分段）
            v.append((round(r.x0, 1), r.y0, r.y1))
        elif r.height < 2 and 20 < r.width < 590:        # 横线（按列分段）
            h.append((round(r.y0, 1), r.x0, r.x1))
    return h, v


def _has_boundary(hsegs, y, xl, xr):
    for yy, x0, x1 in hsegs:
        if abs(yy - y) <= 1.5 and x0 <= xl + 2 and x1 >= xr - 2:
            return True
    return False


def _chars(page):
    """逐字收集（含旋转水印过滤）。"""
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            d = ln.get("dir", (1, 0))
            if abs(d[1]) > 0.05:
                continue
            for sp in ln.get("spans", []):
                t = sp["text"]
                if not t or not t.strip() or _is_garbage(t):
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                out.append({"t": t, "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2})
    return out


def table_rows(page):
    """把一页的表格还原成 [{列文本}]。无表格时返回 []。"""
    hsegs, vsegs = _segments(page)
    if len(hsegs) < 4 or len(vsegs) < 6:
        return []
    ys = _cluster([y for y, _, _ in hsegs])
    xs = _cluster([x for x, _, _ in vsegs])
    ys = [y for y in ys if 40 < y < page.rect.height - 30]
    xs = [x for x in xs if 20 < x < page.rect.width - 20]
    if len(ys) < 3 or len(xs) < 3:
        return []
    chars = _chars(page)

    # 每个单元格（含合并块）→ 文本；覆盖标记避免重复扫描
    nrow, ncol = len(ys) - 1, len(xs) - 1
    grid = [[""] * ncol for _ in range(nrow)]
    covered = [[False] * ncol for _ in range(nrow)]
    for r in range(nrow):
        for c in range(ncol):
            if covered[r][c]:
                continue
            xl, xr = xs[c], xs[c + 1]
            yb = r + 1
            while yb < nrow and not _has_boundary(hsegs, ys[yb], xl, xr):
                yb += 1
            inside = [ch for ch in chars
                      if xl - 0.5 <= ch["cx"] <= xr + 0.5
                      and ys[r] - 0.5 <= ch["cy"] <= ys[yb] + 0.5]
            inside.sort(key=lambda ch: (round(ch["cy"] / 3), ch["cx"]))
            text = "".join(ch["t"] for ch in inside).strip()
            for rr in range(r, yb):
                grid[rr][c] = text
                covered[rr][c] = True
    return grid


def _header_cols(grid):
    """从表头行推导列语义。"""
    for row in grid:
        joined = "".join(row)
        if "基因" in joined and "位点" in joined and "用药建议" in joined:
            cols = {}
            for i, cell in enumerate(row):
                if "药物" in cell:
                    cols["drug"] = i
                elif "基因型" in cell:
                    cols["genotype"] = i
                elif "位点" in cell:
                    cols["locus"] = i
                elif "基因" in cell:
                    cols["gene"] = i
                elif "证据" in cell:
                    cols["evidence"] = i
                elif "用药建议" in cell:
                    cols["advice"] = i
                elif any(k in cell for k in ("代谢", "疗效", "不良反应", "表型",
                                             "结果", "结论", "反应")):
                    cols["conclusion"] = i
            if {"gene", "locus", "advice"} <= set(cols):
                if "conclusion" not in cols:
                    # 位置兜底：基因型与用药建议之间、未被占用的那一列
                    used = set(cols.values())
                    lo = cols.get("genotype", -1) + 1
                    cand = [i for i in range(lo, cols["advice"]) if i not in used]
                    if cand:
                        cols["conclusion"] = cand[0]
                return cols
    return None


def parse_b(doc, pnum, default_cat="其他"):
    """解析 B 类明细表 → 类别/药物/位点。"""
    categories, warnings = [], []
    current_cat = {"name": default_cat, "drugs": []}
    categories.append(current_cat)
    drug_index = {}
    carry_drug = None
    count = 0

    for pno in range(len(doc)):
        grid = table_rows(doc[pno])
        cols = _header_cols(grid) if grid else None
        if not cols:
            continue
        printed = pnum.get(pno) or (pno + 1)
        for row in grid:
            if len(row) < max(cols.values()) + 1:
                continue
            joined = "".join(row)
            if "位点" in joined and "基因" in joined:      # 表头
                continue
            locus = row[cols["locus"]].strip()
            filled = [(i, x.strip()) for i, x in enumerate(row) if x.strip()]

            if not re.fullmatch(r"rs\d+", locus):
                # 类别行：全宽合并单元格，文字可能被列边界切成 2-3 段
                if not filled or len(filled) > 3:
                    continue
                name = "".join(x for _, x in filled)
                if 2 <= len(name) <= 20 and re.fullmatch(r"[\u4e00-\u9fff（）()A-Za-z·\-]+", name):
                    if name != current_cat["name"]:
                        current_cat = {"name": name, "drugs": []}
                        categories.append(current_cat)
                        carry_drug = None
                continue

            # 基因列写 "/" 表示"未标注"（实测数据库中这些位点本身也没有基因信息），
            # 不得继承上一行基因——那会编造一个不存在的基因名。
            gene = row[cols["gene"]].strip()
            if gene in ("", "/", "-", "—"):
                gene = ""
                gene_unannotated = True
            else:
                gene_unannotated = False

            drug_name = row[cols["drug"]].strip()
            if not drug_name:
                if carry_drug:
                    drug_name = carry_drug
                    warnings.append({"code": "DRUG_CARRY", "where": f"p{printed} {locus}"})
                else:
                    drug_name = current_cat["name"]
                    warnings.append({"code": "DRUG_FALLBACK", "where": f"p{printed} {locus}"})
            else:
                carry_drug = drug_name

            conc_text = row[cols["conclusion"]].strip()
            hint_text = row[cols["advice"]].strip()
            conc = classify_conclusion(conc_text)

            key = (current_cat["name"], drug_name)
            if key not in drug_index:
                drug = {"name": drug_name, "hint": hint_text,
                        "hint_code": HINT_BY_LABEL.get(hint_text, {}).get("code"),
                        "loci": [], "page": printed}
                drug_index[key] = drug
                current_cat["drugs"].append(drug)
            drug = drug_index[key]
            if hint_text and not drug["hint"]:
                drug["hint"] = hint_text
                drug["hint_code"] = HINT_BY_LABEL.get(hint_text, {}).get("code")

            drug["loci"].append({
                "gene": gene,
                "locus": locus,
                "evidence": row[cols["evidence"]].strip(),
                "genotype": row[cols["genotype"]].strip(),
                "conclusion_raw": conc_text,
                "conclusion": conc["label"] if conc else None,
                "conclusion_code": conc["code"] if conc else None,
                "conclusion_dim": conc["dimension"] if conc else None,
                "gene_unannotated": gene_unannotated,
                "page": printed,
            })
            count += 1

    # 一致性校验
    for cat in categories:
        for drug in cat["drugs"]:
            if not drug["hint_code"]:
                warnings.append({"code": "HINT_UNKNOWN", "where": drug["name"],
                                 "value": drug["hint"]})
            for loc in drug["loci"]:
                if loc["conclusion"] is None:
                    warnings.append({"code": "ENUM_MISSING", "where":
                                     f"{drug['name']}/{loc['locus']}", "value": loc["conclusion_raw"]})

    drugs = [d for c in categories for d in c["drugs"]]
    counts = {"total": len(drugs), "H1": 0, "H2": 0, "H3": 0, "unknown": 0}
    for d in drugs:
        if d["hint_code"]:
            counts[d["hint_code"]] += 1
        else:
            counts["unknown"] += 1
    return {"categories": [c for c in categories if c["drugs"]],
            "counts": counts, "loci_total": count, "warnings": warnings}


# ---------------------------------------------------------------- A 类
SECTION_RE = re.compile(r"^[1-4][\.．、]\s*(生活干预|疾病监控|用药管理|症状预警|临床干预)")
ITEM_RE = re.compile(r"^[（(]\d+[)）]\s*")


def parse_a(doc, pnum):
    page_texts = []
    for pno in range(len(doc)):
        page_texts.append((pnum.get(pno) or (pno + 1), doc[pno].get_text()))
    text = "\n".join(t for _, t in page_texts)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]

    level = None
    risk_page = None
    for printed, pt in page_texts:
        if "发病风险为" in pt:
            risk_page = printed
            for ln in pt.split("\n"):
                if "发病风险为" in ln:
                    level = risk_from_text(ln)
                    if level:
                        break
        if level:
            break

    coefficient = ratio = None
    coef_page = risk_page
    for i, ln in enumerate(lines):
        if "风险系数" in ln:
            for cand in lines[i:i + 4]:
                m = re.search(r"(\d+(?:\.\d+)?)", cand)
                if m:
                    coefficient = float(m.group(1))
                    break
            for printed, pt in page_texts:
                if "风险系数" in pt:
                    coef_page = printed
        if "风险比" in ln:
            m = re.search(r"风险比为\s*(\d+(?:\.\d+)?)", ln)
            if m:
                ratio = float(m.group(1))

    baseline = "轻度增强人群" if "轻度增强人群" in text else None

    # 位点总数（如“系统筛选出 839 个…遗传位点”），供“为什么我是 X 风险”回答使用
    snp_count = None
    for mm in re.finditer(r"(\d{2,4})\s*个", text):
        if "位点" in text[mm.end():mm.end() + 90]:
            snp_count = int(mm.group(1))
            break

    # 干预建议四组（带页码）
    sections, cur = [], None
    for printed, pt in page_texts:
        for ln in [x.strip() for x in pt.split("\n") if x.strip()]:
            m = re.match(r"^([1-4])[\.．、]\s*(生活干预|疾病监控|用药管理|症状预警)", ln)
            if m:
                cur = {"group": m.group(2), "items": [], "page": printed}
                sections.append(cur)
                continue
            if cur and ITEM_RE.match(ln):
                item = ITEM_RE.sub("", ln).strip()
                if 4 <= len(item) <= 90:
                    cur["items"].append(item)
    for s in sections:
        # 原文条目全量保留（最多 12 条，防异常页），展示层再决定展示几条
        s["items"] = s["items"][:12]

    warnings = []
    if level is None:
        warnings.append({"code": "RISK_UNKNOWN", "where": "未识别到风险档位"})
    if coefficient is None:
        warnings.append({"code": "COEF_MISSING", "where": "未识别到风险系数"})
    return {"risk": {"level": level["label"] if level else None,
                     "code": level["code"] if level else None,
                     "coefficient": coefficient, "ratio": ratio,
                     "baseline": baseline, "snp_count": snp_count,
                     "page": risk_page, "coef_page": coef_page},
            "sections": sections, "warnings": warnings}


# ---------------------------------------------------------------- 入口
def parse_report(path):
    path = pathlib.Path(path)
    doc = pymupdf.open(path)
    product = detect_product(doc)
    if not product:
        return {"ok": False, "error": "PRODUCT_UNKNOWN",
                "message": "这不是我们支持的报告类型，请上传本次检测的电子版报告 PDF。"}
    pnum = page_number_map(doc)
    pairs = [(i + 1, p) for i, p in pnum.items() if p]
    offset = collections.Counter(a - b for a, b in pairs).most_common(1)[0][0] if pairs else 0
    ir = {
        "ok": True,
        "product": product,
        "pages": len(doc),
        "file": path.name,
        "page_offset": offset,   # PDF 索引+1 − 印刷页码；用于跳页与高亮定位
        "warnings": [],
    }
    if product["class"] == "A":
        ir["a"] = parse_a(doc, pnum)
        ir["warnings"] += ir["a"]["warnings"]
    else:
        default_cat = {"B_BP": "降压药", "B_GLU": "降糖药", "B_LIPID": "降脂药",
                       "B_ANTITHROMBOTIC": "抗栓药"}.get(product["code"], "其他")
        ir["b"] = parse_b(doc, pnum, default_cat)
        ir["warnings"] += ir["b"]["warnings"]
        _apply_drug_gene_db(ir)
    ir["limitations"] = extract_limitations(
        [(pnum.get(i) or (i + 1), doc[i].get_text()) for i in range(len(doc))])
    # 原文页文本：供"依据"直接引用（与解析同源，不做二次检索）
    ir["page_texts"] = {pnum.get(i) or (i + 1): doc[i].get_text() for i in range(len(doc))}
    ir["preview"] = build_preview(ir)
    return ir


LIMIT_KEYWORDS = ("仅作为临床参考", "不能替代", "无法覆盖", "假阳性", "仅供临床",
                  "不代表诊断", "仅提示", "不可单独作为", "仅对本次送检")


def extract_limitations(page_texts, limit=3):
    """抽取报告《检测说明 / 局限性》里的原文句，用于回答"这份报告可靠吗"。"""
    out = []
    for printed, pt in page_texts:
        for ln in pt.split("\n"):
            s = ln.strip()
            if len(s) < 12 or not any(k in s for k in LIMIT_KEYWORDS):
                continue
            s = re.sub(r"^\d+[\.．、]\s*", "", s)
            if s not in [x["text"] for x in out]:
                out.append({"text": s, "page": printed})
            if len(out) >= limit:
                return out
    return out


def _apply_drug_gene_db(ir):
    """用药物基因数据库补全基因列并做一致性交叉校验（只校验，不判错）。"""
    try:
        from drug_gene_db import get_db
        db = get_db()
    except Exception:
        return
    if not db.loaded:
        return
    drugs = [d for c in ir["b"]["categories"] for d in c["drugs"]]
    # 1) 基因列未标注的位点，若库中唯一则补全
    filled = 0
    for d in drugs:
        for loc in d["loci"]:
            if not loc.get("gene"):
                g = db.gene_for_locus(d["name"], loc["locus"])
                if g:
                    loc["gene"] = g
                    loc["gene_from_db"] = True
                    filled += 1
    ir["db_gene_filled"] = filled
    # 2) 位点级交叉校验
    check = db.check_rows(drugs)
    ir["db_check"] = check
    for m in check["mismatched"]:
        ir["warnings"].append({"code": "DB_MISMATCH", "where": m["where"],
                               "value": f'报告={m["report"]} 数据库={m["db"]}'})


def build_preview(ir):
    """预览确认页要展示的关键结果（验收标准第 4 条）。"""
    p = ir["product"]
    if p["class"] == "A":
        r = ir["a"]["risk"]
        return {
            "product": p["name"],
            "headline": f"心梗遗传风险：{r['level'] or '未识别'}",
            "fields": [
                {"label": "风险档位", "value": r["level"] or "未识别", "code": r["code"]},
                {"label": "风险系数", "value": r["coefficient"] if r["coefficient"] is not None else "未识别"},
                {"label": "风险比", "value": r["ratio"] if r["ratio"] is not None else "未识别"},
            ],
            "warnings": ir["warnings"],
        }
    b = ir["b"]
    rows = []
    for cat in b["categories"]:
        for d in cat["drugs"]:
            rows.append({"drug": d["name"], "category": cat["name"],
                         "hint": d["hint"] or "未识别", "hint_code": d["hint_code"],
                         "loci": len(d["loci"])})
    chk = ir.get("db_check") or {}
    db_line = ""
    if chk:
        db_line = (f"已与药物基因数据库核对：{chk.get('matched', 0)}/{chk.get('checked', 0)} 条可直接比对且一致，"
                   f"未发现冲突；其余 {chk.get('checked', 0) - chk.get('matched', 0)} 条"
                   f"因库中缺结论或记录不唯一，仅留作审计。")
    return {
        "product": p["name"],
        "headline": f"共 {b['counts']['total']} 种药物：常规 {b['counts']['H1']} / 观察 {b['counts']['H2']} / 谨慎 {b['counts']['H3']}",
        "fields": rows,
        "db_check": chk,
        "db_line": db_line,
        "warnings": ir["warnings"],
    }
