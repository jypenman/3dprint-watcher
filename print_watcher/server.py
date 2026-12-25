"""Tiny local web server for the live review page: http://127.0.0.1:8765/ (this Mac only).
It saves your categories, groups and review answers into the watcher's database."""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .report import build_page, write_review

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def make_handler(state, cfg):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _host_ok(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ALLOWED_HOSTS          # blocks DNS-rebinding tricks from websites

        def _send(self, code, body: bytes, ctype="text/html; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, b"forbidden")
            if self.path in ("/", "/index.html"):
                return self._send(200, build_page(state, cfg, live=True).encode())
            if self.path.startswith("/img/"):
                name = os.path.basename(self.path[5:])
                p = os.path.join(cfg.review_dir, "img", name)
                if name.endswith(".png") and os.path.isfile(p):
                    with open(p, "rb") as f:
                        return self._send(200, f.read(), "image/png")
            if self.path == "/api/data":
                from .report import page_data
                return self._send(200, json.dumps(page_data(state, cfg, True), default=str).encode(), "application/json")
            self._send(404, b"not found")

        def do_POST(self):
            # custom header + JSON body: a web page elsewhere can't send this without a preflight we refuse
            if not self._host_ok() or self.headers.get("X-PW") != "1" or \
                    "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._send(403, b"forbidden")
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 100_000)
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/meta" and isinstance(body.get("sha"), str) and len(body["sha"]) == 64:
                    state.set_user_meta(body["sha"], **{k: body[k] for k in ("category", "group_name", "decision", "note") if k in body})
                elif self.path == "/api/ui" and "key" in body:
                    state.set_ui(body["key"], body.get("value"))
                else:
                    return self._send(400, b"bad request")
            except Exception:
                return self._send(400, b"bad request")
            try:
                write_review(state, cfg)    # keep the file copy and review.json in step
            except Exception:
                pass
            self._send(200, b'{"ok":true}', "application/json")

    return H


def start_server(state, cfg, background=True):
    srv = ThreadingHTTPServer(("127.0.0.1", cfg.review_port), make_handler(state, cfg))
    print(f"Review page: http://127.0.0.1:{cfg.review_port}/")
    if background:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
    srv.serve_forever()
