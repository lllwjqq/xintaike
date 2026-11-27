# -*- coding: utf-8 -*-
"""静态页 + 上传通道冒烟。"""
import base64
import json
import pathlib
import urllib.request

BASE = "http://127.0.0.1:8899"

with urllib.request.urlopen(BASE + "/", timeout=10) as r:
    html = r.read().decode()
    print("GET / ->", r.status, r.headers.get("Content-Type"), len(html), "bytes")
    print("  含 app.js:", "app.js" in html, "| 含 style.css:", "style.css" in html)

for f in ("app.js", "style.css"):
    with urllib.request.urlopen(f"{BASE}/static/{f}", timeout=10) as r:
        print(f"GET /static/{f} ->", r.status, len(r.read()), "bytes")

pdf = next(pathlib.Path(r'D:\code\xintaike\示例报告').rglob('降糖药物个体化用药基因检测.pdf'))
body = json.dumps({"filename": pdf.name,
                   "data_b64": base64.b64encode(pdf.read_bytes()).decode()}).encode()
req = urllib.request.Request(BASE + "/api/upload", data=body, method="POST",
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=120) as r:
    data = json.loads(r.read().decode())
print("UPLOAD ->", data["ok"], "|", data["preview"]["headline"], "|", data["stats"])
