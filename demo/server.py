# -*- coding: utf-8 -*-
"""本地 Demo 服务：零第三方依赖（stdlib http.server），前端为静态页。"""
import base64
import json
import pathlib
import sys
import threading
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


def load_report(ir, name):
    rid = uuid.uuid4().hex[:12]
    with LOCK:
        REPORTS[rid] = {"ir": ir, "name": name, "session": conversation.new_session()}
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
        rid = load_report(ir, path.name)
        self.send_json({"ok": True, "report_id": rid, "preview": ir["preview"],
                        "product": ir["product"], "warnings": ir["warnings"],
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
        rid = load_report(ir, name)
        self.send_json({"ok": True, "report_id": rid, "preview": ir["preview"],
                        "product": ir["product"], "warnings": ir["warnings"],
                        "stats": _stats(ir)})

    def handle_interpret(self):
        body = json_body(self)
        rec = REPORTS.get(body.get("report_id"))
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        env = conversation.with_opening(engine.interpret(rec["ir"]), rec["ir"])
        env["trace"]["llm"] = llm.status()
        self.send_json({"ok": True, "envelope": env,
                        "chips": engine.chips_for(rec["ir"])})

    def handle_chat(self):
        body = json_body(self)
        rec = REPORTS.get(body.get("report_id"))
        if not rec:
            return self.send_json({"ok": False, "error": "REPORT_NOT_FOUND"}, 404)
        q = (body.get("question") or "").strip()
        if not q:
            return self.send_json({"ok": False, "error": "EMPTY_QUESTION"}, 400)
        env = conversation.converse(rec["ir"], rec["session"], q)
        env["trace"]["llm"] = llm.status()
        self.send_json({"ok": True, "envelope": env})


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
