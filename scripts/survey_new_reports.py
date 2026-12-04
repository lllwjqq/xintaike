# -*- coding: utf-8 -*-
"""新批次真实报告解析普查：通过率、字段完整度、数据库一致率。"""
import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\补充示例报告(2)')
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports\_newreports_survey.txt')

rows, fails = [], []
by_product = collections.Counter()
for p in sorted(ROOT.rglob('*.pdf')):
    rel = str(p.relative_to(ROOT))
    try:
        ir = pdf_parse.parse_report(p)
    except Exception as e:
        fails.append((rel, f"异常: {e}"))
        continue
    if not ir.get("ok"):
        fails.append((rel, ir.get("error", "解析失败")))
        continue
    code = ir["product"]["code"]
    by_product[code] += 1
    rec = {"file": rel, "code": code, "pages": ir["pages"]}
    if ir["product"]["class"] == "A":
        r = ir["a"]["risk"]
        rec.update({"level": r["level"], "coef": r["coefficient"], "snp": r["snp_count"],
                    "sections": len(ir["a"]["sections"])})
        if not (r["level"] and r["coefficient"]):
            fails.append((rel, f"A 类字段缺失: level={r['level']} coef={r['coefficient']}"))
    else:
        b = ir["b"]
        chk = ir.get("db_check") or {}
        rec.update({"drugs": b["counts"]["total"], "loci": b["loci_total"],
                    "mismatch": len(chk.get("mismatched") or []),
                    "warn": len(ir["warnings"])})
        if b["counts"]["total"] == 0 or b["loci_total"] == 0:
            fails.append((rel, "B 类未解析出药物/位点"))
    rows.append(rec)

lines = [f"总文件 {len(rows) + len(fails)} | 解析成功 {len(rows)} | 失败/异常 {len(fails)}", ""]
lines.append("按产品分布：" + json.dumps(dict(by_product), ensure_ascii=False))
lines.append("")
lines.append("=== 明细 ===")
for r in rows:
    if "drugs" in r:
        lines.append(f"{r['code']:<18} 页{r['pages']:>3} 药物{r['drugs']:>3} 位点{r['loci']:>4} "
                     f"冲突{r['mismatch']} 告警{r['warn']}  {r['file'][:60]}")
    else:
        lines.append(f"{r['code']:<18} 页{r['pages']:>3} 档位={r['level']} 系数={r['coef']} "
                     f"SNP={r['snp']} 分组={r['sections']}  {r['file'][:60]}")
lines.append("")
lines.append("=== 失败/异常 ===")
for rel, why in fails:
    lines.append(f"{why}  <-  {rel}")
OUT.write_text("\n".join(lines), encoding="utf-8")

print(f"ok={len(rows)} fail={len(fails)}")
print("按产品:", dict(by_product))
bm = [r for r in rows if "drugs" in r]
if bm:
    print("B 类药物数范围:", min(r["drugs"] for r in bm), "-", max(r["drugs"] for r in bm))
    print("B 类位点数范围:", min(r["loci"] for r in bm), "-", max(r["loci"] for r in bm))
am = [r for r in rows if "level" in r]
if am:
    print("A 类档位:", collections.Counter(r["level"] for r in am))
    print("A 类系数:", sorted({r["coef"] for r in am}))
print("失败样例:", fails[:5])
print("报告:", OUT)
