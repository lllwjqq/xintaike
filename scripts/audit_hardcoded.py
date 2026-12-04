# -*- coding: utf-8 -*-
"""审计：哪些是真实解析出来的，哪些是硬编码的配置/模板。"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import pdf_parse

ROOT = pathlib.Path(r'D:\code\xintaike\示例报告')
DEMO = pathlib.Path(r'D:\code\xintaike\demo')

print("=" * 70)
print("一、同一问题在不同报告上是否得到不同结果（真实解析的最直接证据）")
print("=" * 70)
pairs = [
    ("三高人群心肌梗死多基因风险评估检测.pdf", "A_SANGAO"),
    ("2型糖尿病合并冠心病人群心肌梗死多基因风险评估检测.pdf", "A_T2DM_CHD"),
    ("心脑血管个体化用药基因检测（全面版）.pdf", "B_FULL"),
    ("降压药物个体化用药基因检测.pdf", "B_BP"),
    ("降糖药物个体化用药基因检测.pdf", "B_GLU"),
]
for name, code in pairs:
    p = next(ROOT.rglob(name))
    ir = pdf_parse.parse_report(p)
    if ir["product"]["class"] == "A":
        r = ir["a"]["risk"]
        print(f"  {code:<12} 档位={r['level']} 系数={r['coefficient']} 风险比={r['ratio']} SNP={r['snp_count']}")
    else:
        c = ir["b"]["counts"]
        print(f"  {code:<12} 药物={c['total']} 常规={c['H1']} 观察={c['H2']} 谨慎={c['H3']} 位点={ir['b']['loci_total']}")

print()
print("=" * 70)
print("二、依赖文件名吗？（把报告复制成随机文件名，看是否仍能识别）")
print("=" * 70)
import shutil
import tempfile
src = next(ROOT.rglob('心脑血管个体化用药基因检测（全面版）.pdf'))
tmp = pathlib.Path(tempfile.mkdtemp()) / "random_8f3a2b.pdf"
shutil.copy(src, tmp)
ir = pdf_parse.parse_report(tmp)
print(f"  随机文件名解析结果: ok={ir['ok']} 产品={ir['product']['code']} 药物数={ir['b']['counts']['total']}")

print()
print("=" * 70)
print("三、代码里搜『具体报告数值』，看是否被写死")
print("=" * 70)
# 只查 demo 代码（不含测试脚本），找典型"某份报告的数值"
suspicious = []
for f in DEMO.glob("*.py"):
    text = f.read_text(encoding="utf-8")
    for pat, why in [
        (r'"呋塞米"', "具体药名"), (r'"阿司匹林"', "具体药名"),
        (r'"重度增强"', "具体档位"), (r"'重度增强'", "具体档位"),
        (r'"118/173"', "交叉校验数字"), (r'"29 种"', "药物数"),
        (r'"B_FULL"', "产品编码"), (r'"A_SANGAO"', "产品编码"),
    ]:
        for m in re.finditer(pat, text):
            line = text[:m.start()].count("\n") + 1
            suspicious.append(f"{f.name}:{line} {m.group(0)} ({why})")
print(f"  命中 {len(suspicious)} 处：")
for s in suspicious[:20]:
    print("   ", s)
