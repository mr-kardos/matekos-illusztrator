"""A stand-in for the Supabase endpoints the app uses: the PostgREST table and Storage objects."""
import json, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROWS, FILES, LOG = {}, {}, []
OLD_TABLE = {"on": False}
DELAY = {"s": 0.0}                   # simulated network delay per request            # play a table created before the score / benchmark columns
KEY = "service-test-key"          # like a legacy service_role key
NEW_KEY = "sb_secret_test_key"    # like a new secret key

class H(BaseHTTPRequestHandler):
    def _auth(self):
        key = self.headers.get("apikey")
        if key == NEW_KEY:                     # new secret key: apikey header only, a bearer copy is refused
            return self.headers.get("Authorization") is None
        return key == KEY and self.headers.get("Authorization") == f"Bearer {KEY}"
    def _send(self, code, body=b"", ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        LOG.append(("GET", self.path))
        if DELAY["s"]:
            import time; time.sleep(DELAY["s"])
        if not self._auth(): return self._send(401, b'{"message":"no key"}')
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/rest/v1/figures":
            if OLD_TABLE["on"] and "score" in q.get("select", ""):
                return self._send(400, b'{"message":"column figures.score does not exist"}')
            rows = sorted(ROWS.values(), key=lambda r: r["folder"], reverse=True)
            for k in ("user_name", "folder"):
                if k in q: rows = [r for r in rows if r[k] == q[k][3:]]
            cols = q.get("select", "*").split(",")
            rows = [{c: r.get(c) for c in cols} if cols != ["*"] else r for r in rows][: int(q.get("limit", 1000))]
            return self._send(200, json.dumps(rows).encode())
        if u.path.startswith("/storage/v1/object/figures/"):
            key = urllib.parse.unquote(u.path[len("/storage/v1/object/figures/"):])
            return self._send(200, FILES[key], "application/octet-stream") if key in FILES else self._send(404, b"{}")
        self._send(404, b"{}")
    def do_POST(self):
        LOG.append(("POST", self.path))
        if not self._auth(): return self._send(401, b'{"message":"no key"}')
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        u = urllib.parse.urlparse(self.path)
        if u.path == "/rest/v1/figures":
            row = json.loads(data)
            if OLD_TABLE["on"] and "score" in row:
                return self._send(400, b'{"message":"Could not find the score column of figures"}')
            ROWS[row["folder"]] = {**ROWS.get(row["folder"], {}), **row}
            return self._send(201)
        if u.path.startswith("/storage/v1/object/figures/"):
            FILES[urllib.parse.unquote(u.path[len("/storage/v1/object/figures/"):])] = data
            return self._send(200, b'{"Key":"ok"}')
        if u.path == "/storage/v1/object/list/figures":    # one level: files, and sub-folders with id null
            body = json.loads(data); prefix = body.get("prefix", "")
            seen, items = set(), []
            for key, val in sorted(FILES.items()):
                if not key.startswith(prefix):
                    continue
                rest = key[len(prefix):]
                if "/" in rest:
                    sub = rest.split("/", 1)[0]
                    if sub not in seen:
                        seen.add(sub); items.append({"name": sub, "id": None, "metadata": None})
                else:
                    items.append({"name": rest, "id": "x", "metadata": {"size": len(val)}})
            return self._send(200, json.dumps(items).encode())
        self._send(404, b"{}")
    def do_DELETE(self):
        LOG.append(("DELETE", self.path))
        if not self._auth(): return self._send(401, b'{"message":"no key"}')
        n = int(self.headers.get("Content-Length", 0) or 0)
        data = json.loads(self.rfile.read(n)) if n else {}
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/storage/v1/object/figures":
            for p in data.get("prefixes", []):
                FILES.pop(p, None)
            return self._send(200, b"[]")
        if u.path == "/rest/v1/figures" and q.get("folder", "").startswith("eq."):
            ROWS.pop(q["folder"][3:], None)
            return self._send(204)
        self._send(404, b"{}")

    def do_PATCH(self):
        LOG.append(("PATCH", self.path))
        if not self._auth(): return self._send(401, b'{"message":"no key"}')
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/rest/v1/figures" and q.get("folder", "").startswith("eq."):
            key = q["folder"][3:]
            if key in ROWS:
                ROWS[key].update(data)
            return self._send(204)
        self._send(404, b"{}")
    def log_message(self, *a): pass

def start(port=8790):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
