"""A deliberately leaky local website for tests and the local demo. Fake values only, built at runtime."""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _b64(d: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


FAKE_STRIPE = "sk_" + "live_" + "51Hx" + "FAKE" * 6
FAKE_SUPABASE = ".".join([_b64({"alg": "HS256", "typ": "JWT"}), _b64({"iss": "supabase", "role": "service_role"}), "c2lnbmF0dXJlLWZha2U"])
FAKE_ANON = ".".join([_b64({"alg": "HS256", "typ": "JWT"}), _b64({"iss": "supabase", "role": "anon"}), "c2lnbmF0dXJlLWZha2U"])
ENV_FILE = f"DATABASE_URL=postgres://admin:hunter2@db/prod\nSTRIPE_SECRET_KEY={FAKE_STRIPE}\n"
HTML = ('<!doctype html><html><head><title>Shop</title><script src="/static/app.js"></script>'
        '<script src="https://cdn.example.com/lib.js"></script></head><body>Shop</body></html>')
APP_JS = (f'const supabase = createClient("https://x.supabase.co", "{FAKE_ANON}");\n'
          f'const admin = createClient("https://x.supabase.co", "{FAKE_SUPABASE}");\n'
          f'fetch("/pay", {{headers: {{Authorization: "Bearer {FAKE_STRIPE}"}}}});\n'
          "//# sourceMappingURL=app.js.map\n")


def make_handler(token: str | None, soft404: bool, safe: bool):
    class H(BaseHTTPRequestHandler):
        def _send(self, code: int, body: str | bytes, ctype: str = "text/html", extra: dict | None = None):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if safe:
                for k, v in {"X-Frame-Options": "DENY", "Content-Security-Policy": "default-src 'self'",
                             "X-Content-Type-Options": "nosniff"}.items():
                    self.send_header(k, v)
            else:
                self.send_header("X-Powered-By", "Express 4.17.1")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            p = self.path.split("?")[0]
            origin = self.headers.get("Origin")
            tok = token() if callable(token) else token
            if p == "/.well-known/attestra-verification.txt" and tok:
                return self._send(200, tok, "text/plain")
            if safe:
                return self._send(200 if p == "/" else 404, "<html><body>ok</body></html>" if p == "/" else "not found")
            if p == "/":
                extra = {"Set-Cookie": "session_id=abc123; Path=/"}
                if origin:
                    extra |= {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true"}
                return self._send(200, HTML, extra=extra)
            if soft404:  # SPA-style: every path returns the app shell with 200
                return self._send(200, HTML)
            files = {"/static/app.js": (APP_JS, "application/javascript"),
                     "/static/app.js.map": ('{"version":3,"sources":["src/app.ts"],"mappings":""}', "application/json"),
                     "/.env": (ENV_FILE, "text/plain"), "/.git/HEAD": ("ref: refs/heads/main\n", "text/plain")}
            if p in files:
                return self._send(200, files[p][0], files[p][1])
            return self._send(404, "not found", "text/plain")

        def log_message(self, *a):
            pass
    return H


class LeakySite:
    def __init__(self, token: str | None = None, soft404: bool = False, safe: bool = False, port: int = 0):
        self.server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(token, soft404, safe))
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":  # local demo: python -m tests.leaky_site <port> <token-file>
    import sys
    from pathlib import Path
    tf = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    s = LeakySite(token=(lambda: tf.read_text().strip() if tf and tf.exists() else None),
                  port=int(sys.argv[1]) if len(sys.argv) > 1 else 4600)
    print("leaky demo site on", s.url, flush=True)
    threading.Event().wait()
