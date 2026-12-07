# -*- coding: utf-8 -*-
"""本地 Demo 服务：零第三方依赖（stdlib http.server），前端为静态页。"""
import base64
import json
import pathlib
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import conversation  # noqa: E402
import engine  # noqa: E402
import llm  # noqa: E402
import pdf_parse  # noqa: E402

ROOT = pathlib.Path(__file__).parent
STATIC = ROOT / "static"
SAMPLES_DIR = ROOT.parent / "示例报告"
PORT = 8899

REPORTS = {}
LOCK = threading.Lock()

SAMPLE_KEYS = [
    ("A_SANGAO", "三高人群心肌梗死"),
    ("A_T2DM_CHD", "2型糖尿病合并冠心病"),
    ("B_FULL", "全面版"),
    ("B_CORE", "核心版"),
    ("B_BP", "降压"),
    ("B_GLU", "降糖"),
    ("B_LIPID", "降脂"),
    ("B_ANTITHROMBOTIC", "抗栓"),
]
DEMO_CODES = ["A_SANGAO", "A_T2DM_CHD", "B_FULL", "B_BP"]


def find_sample(code):
    for c, kw in SAMPLE_KEYS:
        if c != code:
            continue
        if not SAMPLES_DIR.exists():
            return None
        for p in sorted(SAMPLES_DIR.rglob("*.pdf")):
            if kw in p.name:
                return p
    return None


def load_report(ir, name, pdf_path=None):
    rid = uuid.uuid4().hex[:12]
    with LOCK:
        REPORTS[rid] = {"ir": ir, "name": name, "pdf": str(pdf_path) if pdf_path else None,
                        "session": conversation.new_session()}
    return rid


def json_body(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    return json.loads(raw.decode("utf-8"))


class Handler(BaseHTTPRequestHandler):
    server_version = "XintaikeDemo/0.1"

    def log_message(self, fmt, *args):  # 安静一点
        pass

    # ---------- 响应工具
    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path, ctype=None):
        if not path.exists() or not path.is_file():
            self.send_json({"ok": False, "error": "NOT_FOUND"}, 404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or _ctype(path))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    # ---------- 路由
    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            self.send_file(STATIC / "index.html", "text/html; charset=utf-8")
        elif p.startswith("/static/"):
            self.send_file(STATIC / p[len("/static/"):])
        elif p == "/api/report_pdf":
            return self.handle_report_pdf()
        elif p == "/api/population_record":
            return self.handle_population_record()
        elif p == "/api/health":
            self.send_json({"ok": True, "llm": llm.status(),
                            "db": _db_stats(),
                            "samples": [{"code": c, "name": pdf_parse.PRODUCT_BY_CODE[c]["name"]}
                                        for c in DEMO_CODES]})
        else:
            self.send_json({"ok": False, "error": "NOT_FOUND"}, 404)

    def do_POST(self):
        p = self.path.split("?")[0]
        try:
            if p == "/api/load_sample":
                return self.handle_load_sample()
            if p == "/api/upload":
                return self.handle_upload()
            if p == "/api/interpret":
                return self.handle_interpret()
            if p == "/api/chat":
                return self.handle_chat()
            if p == "/api/population_check":
                return self.handle_population_check()
            if p == "/api/population":
                return self.handle_population_submit()
            self.send_json({"ok": False, "error": "NOT_FOUND"}, 404)
        except Exception as exc:  # 演示环境：把错误也返回给前端，便于排查
            self.send_json({"ok": False, "error": "SERVER_ERROR", "detail": str(exc)}, 500)

    # ---------- 业务
    def handle_load_sample(self):
        body = json_body(self)
        code = body.get("code", "")
        path = find_sample(code)
        if not path:
            return self.send_json({"ok": False, "error": "SAMPLE_NOT_FOUND"}, 404)
        ir = pdf_parse.parse_report(path)
        if not ir.get("ok"):
            return self.send_json({"ok": False, "error": ir.get("error")}, 400)
        rid = load_report(ir, path.name, path)
        self.send_json({"ok": True, "report_id": rid, "preview": ir["preview"],
                        "product": ir["product"], "warnings": ir["warnings"],
                        "need_population": bool(engine.population_required(ir)),
                        "stats": _stats(ir)})

    def handle_upload(self):
        body = json_body(self)
        name = body.get("filename") or "report.pdf"
        b64 = body.get("data_b64") or ""
        if not b64:
            return self.send_json({"ok": False, "error": "EMPTY_FILE"}, 400)
        raw = base64.b64decode(b64)
        tmp = ROOT / ".uploads"
        tmp.mkdir(exist_ok=True)
        path = tmp / f"{uuid.uuid4().hex}.pdf"
        path.write_bytes(raw)
        ir = pdf_parse.parse_report(path)
        if not ir.get("ok"):
            return self.send_json({"ok": False, "error": ir.get("error"),
                                   "message": ir.get("message")}, 400)
        ir["file"] = name
        rid = load_report(ir, name, path)
        self.send_json({"ok": True, "report_id": rid, "preview": ir["preview"],
                        "product": ir["product"], "warnings": ir["warnings"],
                        "need_population": bool(engine.population_required(ir)),
                        "stats": _stats(ir)})

    def handle_population_check(self):
        """返回 A 类产品的"适用人群确认"卡片（B 类不校验）。"""
        body = json_body(self)
        rec = REPORTS.get(body.get("report_id"))
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        env = engine.population_check(rec["ir"])
        if not env:
            return self.send_json({"ok": True, "need_population": False})
        self.send_json({"ok": True, "need_population": True, "envelope": env})

    def handle_population_submit(self):
        """记录用户申报，判定是否属于适用人群；不适用返回官方通用回复。"""
        body = json_body(self)
        rec = REPORTS.get(body.get("report_id"))
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        ir = rec["ir"]
        required = engine.population_required(ir)
        if not required:
            return self.send_json({"ok": True, "path": "interpret",
                                   "need_population": False})
        allowed = set(required) | {"uncertain"}
        selected = [s for s in (body.get("conditions") or []) if s in allowed]
        applicable = engine.population_applicable(ir, selected)
        record = {
            "required": required,
            "selected": selected,
            "result": "applicable" if applicable else "mismatch",
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        pop = rec.setdefault("population", {"history": []})
        pop["history"].append(record)
        pop["result"] = record["result"]
        if applicable:
            return self.send_json({"ok": True, "path": "interpret",
                                   "record": record})
        env = engine.enrich_evidence(engine.population_mismatch(ir), ir)
        self.send_json({"ok": True, "path": "mismatch", "envelope": env,
                        "record": record})

    def handle_interpret(self):
        body = json_body(self)
        rec = REPORTS.get(body.get("report_id"))
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        # A 类产品必须先通过适用人群确认（2026-12-04 客户反馈）
        if engine.population_required(rec["ir"]):
            if (rec.get("population") or {}).get("result") != "applicable":
                return self.send_json(
                    {"ok": False, "error": "POPULATION_NOT_CONFIRMED",
                     "message": "请先确认是否属于本产品的适用人群。"}, 409)
        env = conversation.with_opening(engine.interpret(rec["ir"]), rec["ir"])
        env = engine.enrich_evidence(env, rec["ir"])
        env["trace"]["llm"] = llm.status()
        self.send_json({"ok": True, "envelope": env,
                        "chips": engine.chips_for(rec["ir"])})

    def handle_population_record(self):
        """审计用：返回该报告的适用人群申报记录（时间/勾选/结果）。"""
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(self.path).query)
        rid = (qs.get("report_id") or [""])[0]
        rec = REPORTS.get(rid)
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        self.send_json({"ok": True, "population": rec.get("population") or {}})

    def handle_report_pdf(self):
        """返回报告 PDF；带 anchors 时生成"已高亮依据"的副本，便于在长页面定位。"""
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(self.path).query)
        rid = (qs.get("report_id") or [""])[0]
        rec = REPORTS.get(rid)
        if not rec or not rec.get("pdf"):
            return self.send_json({"ok": False, "error": "PDF_NOT_FOUND"}, 404)
        src = pathlib.Path(rec["pdf"])
        if not src.exists():
            return self.send_json({"ok": False, "error": "PDF_NOT_FOUND"}, 404)
        page_s = (qs.get("page") or [""])[0]
        anchors = [a for a in (qs.get("anchors") or [""])[0].split("|") if a.strip()][:3]
        target = None
        if page_s.isdigit() and anchors:
            target = _highlighted_pdf(src, int(page_s), anchors, rec["ir"])
        self.send_file(target or src, "application/pdf")

    def handle_chat(self):
        body = json_body(self)
        rec = REPORTS.get(body.get("report_id"))
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        # 不适用人群：只读终止，不再回答任何追问
        if (rec.get("population") or {}).get("result") == "mismatch":
            return self.send_json(
                {"ok": False, "error": "POPULATION_MISMATCH",
                 "message": "本报告不适用于您，解读已终止。"}, 409)
        q = (body.get("question") or "").strip()
        if not q:
            return self.send_json({"ok": False, "error": "EMPTY_QUESTION"}, 400)
        env = conversation.converse(rec["ir"], rec["session"], q)
        env = engine.enrich_evidence(env, rec["ir"])
        env["trace"]["llm"] = llm.status()
        self.send_json({"ok": True, "envelope": env})


CACHE_DIR = ROOT / ".cache"
CACHE_VERSION = "v4-anchor"           # 渲染方式/锚点策略变更时必须升，避免命中旧副本
CACHE_MAX_FILES = 40                 # 最多保留的高亮副本数
CACHE_MAX_BYTES = 150 * 1024 * 1024  # 或 150 MB，先到为准


def _enforce_cache_limit():
    """LRU 淘汰：按最后访问/生成时间，超量删最旧的副本。"""
    try:
        files = sorted(CACHE_DIR.glob("*.pdf"), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        while files and (len(files) > CACHE_MAX_FILES or total > CACHE_MAX_BYTES):
            f = files.pop(0)
            total -= f.stat().st_size
            f.unlink(missing_ok=True)
    except Exception:
        pass


def _highlighted_pdf(src, printed_page, anchors, ir):
    """生成"该页已高亮依据"的 PDF 副本；找不到锚点则返回 None（回退原文件）。

    高亮是**直接画进页面内容流**的半透明色块（不是 PDF 批注），
    因此浏览器/系统阅读器都能显示，不依赖批注渲染能力。
    """
    import hashlib
    import pymupdf
    try:
        offset = int(ir.get("page_offset") or 0)
        idx = printed_page + offset - 1
        doc = pymupdf.open(src)
        if not (0 <= idx < len(doc)):
            doc.close()
            return None
        page = doc[idx]
        rects, used = [], ""
        for anchor in anchors:
            anchor = anchor.strip()
            found = []
            for cand in (anchor, anchor[:6] if len(anchor) > 6 else "",
                         anchor[:4] if len(anchor) > 4 else ""):
                if not cand:
                    continue
                found = page.search_for(cand)
                if found:
                    used = used or cand
                    break
            if found:                       # 多个锚点都高亮，便于定位
                rects.extend(found[:6])
            if len(rects) >= 10:
                break
        if not rects:
            doc.close()
            return None
        for r in rects[:10]:
            try:
                # 半透明黄色色块 + 细边：任何查看器都会渲染
                page.draw_rect(r, color=(1, 0.55, 0), fill=(1, 0.92, 0.35),
                               fill_opacity=0.5, width=0.8, overlay=True)
            except Exception:
                pass
        CACHE_DIR.mkdir(exist_ok=True)
        st = src.stat()
        key = hashlib.md5(
            f"{CACHE_VERSION}|{src.name}|{st.st_size}|{st.st_mtime}|{printed_page}"
            f"|{'|'.join(anchors)}".encode()).hexdigest()[:10]
        out = CACHE_DIR / f"{src.stem}_{printed_page}_{key}.pdf"
        if not out.exists():
            doc.save(out, garbage=3, deflate=True)
        doc.close()
        _enforce_cache_limit()
        return out
    except Exception:
        return None


def _db_stats():
    try:
        from drug_gene_db import get_db
        db = get_db()
        return db.stats() if db.loaded else {"rows": 0}
    except Exception:
        return {"rows": 0}


def _stats(ir):
    if ir["product"]["class"] == "A":
        return {"class": "A", "pages": ir["pages"]}
    b = ir["b"]
    return {"class": "B", "pages": ir["pages"], "drugs": b["counts"]["total"],
            "loci": b["loci_total"], "categories": len(b["categories"])}


def _ctype(path):
    import mimetypes
    ctype, _ = mimetypes.guess_type(str(path))
    if path.suffix in (".js", ".css", ".html"):
        return {"js": "application/javascript", "css": "text/css",
                "html": "text/html"}[path.suffix[1:]] + "; charset=utf-8"
    return ctype or "application/octet-stream"


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"心泰科 Demo 已启动: http://127.0.0.1:{PORT}")
    print(f"模型: {llm.status()}  （无 key 时自动使用确定性模板）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
