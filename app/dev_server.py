"""Mode navigateur (tests) : python -m app.dev_server puis http://127.0.0.1:8765/?dev"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .api import Api
from .paths import ui_dir

API = Api()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0].lstrip("/") or "index.html"
        f = (ui_dir() / path).resolve()
        if ui_dir().resolve() in f.parents and f.is_file():
            ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                     ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml"
                     }.get(f.suffix, "application/octet-stream")
            self._send(200, f.read_bytes(), ctype)
        else:
            self._send(404, b"", "text/plain")

    def do_POST(self):
        name = self.path.rsplit("/", 1)[-1]
        args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "[]")
        fn = getattr(API, name, None)
        if name.startswith("_") or not callable(fn):
            res = {"ok": False, "error": f"méthode inconnue : {name}"}
        else:
            res = fn(*args)
        self._send(200, json.dumps(res).encode(), "application/json")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"http://127.0.0.1:{port}/?dev")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
