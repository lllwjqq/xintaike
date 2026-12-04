# -*- coding: utf-8 -*-
"""依据高亮定位自测：跳页准确 + 高亮真的画进页面 + 缓存有上限。"""
import collections
import json
import pathlib
import re
import sys
import tempfile
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import pymupdf

BASE = "http://127.0.0.1:8899"
OUT = pathlib.Path(r'D:\code\xintaike\.tmp_reports')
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
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def page_offset(doc):
    offs = []
    for i in range(len(doc)):
        lines = [x.strip() for x in doc[i].get_text().split('\n') if x.strip()]
        for ln in reversed(lines[-8:]):
            if re.fullmatch(r'\d{1,2}', ln):
                offs.append((i + 1) - int(ln))
                break
    return collections.Counter(offs).most_common(1)[0][0] if offs else 0


def yellow_ratio(path, page_idx):
    """统计页面里"亮黄"像素数（逐像素，确认高亮确实画进了页面）。"""
    doc = pymupdf.open(path)
    pix = doc[page_idx].get_pixmap(dpi=72)
    n, step = 0, pix.n
    s = pix.samples
    for i in range(0, len(s) - 2, step):
        r, g, b = s[i], s[i + 1], s[i + 2]
        if r > 235 and g > 205 and 120 < b < 210:
            n += 1
    doc.close()
    return n


r = post("/api/load_sample", {"code": "B_FULL"})
rid = r["report_id"]
env = post("/api/interpret", {"report_id": rid})["envelope"]

target = next((e for e in env["evidence"]
               if (e.get("open") or {}).get("page") and e.get("anchors")), None)
check(bool(target), "解读依据带 anchors", str(target.get("anchors") if target else ""))
if target:
    op = target["open"]
    check(op.get("pdf_page") == op.get("page") + 2,
          "跳页用 PDF 物理页（印刷页 + 偏移）",
          f"印刷 {op.get('page')} → PDF {op.get('pdf_page')}")

if target:
    page = target["open"]["page"]
    anchors = "|".join(target["anchors"])
    original = OUT / "_hl_original.pdf"
    original.write_bytes(fetch(f"{BASE}/api/report_pdf?report_id={rid}"))
    hl_path = OUT / "_hl_highlighted.pdf"
    hl_path.write_bytes(fetch(
        f"{BASE}/api/report_pdf?report_id={rid}&page={page}"
        f"&anchors={urllib.parse.quote(anchors)}"))

    doc = pymupdf.open(original)
    idx = page + page_offset(doc) - 1
    doc.close()

    base = yellow_ratio(original, idx)
    hl = yellow_ratio(hl_path, idx)
    check(hl - base > 100, f"印刷第 {page} 页（PDF 第 {idx + 1} 页）出现可见黄色高亮",
          f"原图 {base} → 高亮后 {hl} 个黄色像素")

# 锚点不存在 → 回退原 PDF
data = fetch(f"{BASE}/api/report_pdf?report_id={rid}&page=1&anchors="
             + urllib.parse.quote("不存在的锚点XYZ"))
check(len(data) > 1000, "锚点不存在时回退原 PDF", f"{len(data)} bytes")

# 缓存上限（LRU）：用临时目录单测
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'demo'))
import server as srv  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp())
old_dir, old_max = srv.CACHE_DIR, srv.CACHE_MAX_FILES
try:
    srv.CACHE_DIR = tmp
    srv.CACHE_MAX_FILES = 3
    for i in range(6):
        (tmp / f"f{i}.pdf").write_bytes(b"x" * 10)
        import time
        time.sleep(0.01)
    srv._enforce_cache_limit()
    left = sorted(p.name for p in tmp.glob("*.pdf"))
    check(len(left) == 3 and "f5.pdf" in left and "f0.pdf" not in left,
          "缓存超限按最旧淘汰", f"剩余 {left}")
finally:
    srv.CACHE_DIR, srv.CACHE_MAX_FILES = old_dir, old_max
    for p in tmp.glob("*"):
        p.unlink()

print("failures:", fails)
