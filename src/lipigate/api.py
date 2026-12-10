"""Local one-page UI + JSON API on stdlib http.server. No new deps, no CDN.

Every request opens a short-lived Relate handle (writer locks the .rl file,
connections are thread-bound), so nothing is cached on the server object
except verified fix-rehearsal rankings keyed by store mtime + clock/build.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import store
from .probes import ROOT

WEB = Path(__file__).parent / "web" / "index.html"
_fixes_cache = {}


def _int(params, name):
    raw = params.get(name, [None])[0]
    return int(raw) if raw not in (None, "") else None


def make_handler(db, catalog):
    rel = catalog["release"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, obj, status=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _ctx(self, params):
            return _int(params, "now_unix"), params.get("build_sha", [None])[0] or None

        def do_GET(self):
            url = urlparse(self.path)
            params = parse_qs(url.query)
            now, build = self._ctx(params)
            try:
                if url.path == "/":
                    body = WEB.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif url.path == "/api/gate":
                    with store.open_store(db, read_only=True) as conn:
                        rows, ms = store.gate_rows(conn, catalog, now, build)
                    self._json({"release": rel, "now_unix": now or rel["now_unix"],
                                "build_sha": build or rel["build_sha"],
                                "summary": store.summary(rows),
                                "elapsed_ms": round(ms, 2), "rows": rows,
                                "pass_scope": "PASS = CLDR plural + target cmap; "
                                              "visual layout UNKNOWN"})
                elif url.path.startswith("/api/explain/"):
                    jid = unquote(url.path[len("/api/explain/"):])
                    with store.open_store(db, read_only=True) as conn:
                        out = store.explain(conn, catalog, jid, now, build)
                        waivers = store.waivers(conn, catalog, now, build)
                    if out is None:
                        self._json({"error": "unknown journey"}, 404)
                    else:
                        out["waivers"] = waivers
                        self._json(out)
                elif url.path == "/api/waivers":
                    with store.open_store(db, read_only=True) as conn:
                        self._json({"waivers": store.waivers(conn, catalog, now, build)})
                elif url.path == "/api/fixes":
                    self._json({"fixes": self._ranked_fixes(now, build)})
                elif url.path == "/api/cypher":
                    self._json({name: (ROOT / "queries" / f"{name}.cypher").read_text(
                        encoding="utf-8") for name in ("gate_journeys", "waiver_audit")})
                else:
                    self._json({"error": "not found"}, 404)
            except Exception as exc:  # surface, never fake a result
                self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

        def _ranked_fixes(self, now, build):
            key = (Path(db).stat().st_mtime_ns, now, build)
            if key not in _fixes_cache:
                ranked = []
                for fix in catalog["fixes"]:
                    if fix["fix_class"] != "DEFECT_FIX":
                        continue
                    r = store.rehearse(db, catalog, fix["id"], now, build)
                    ranked.append({"fix_id": fix["id"], "kind": fix["kind"],
                                   "cost": fix["cost"], "decision": r["decision"],
                                   "restored_journeys": r["restored_journeys"],
                                   "regressions": r["regressions"],
                                   "oracle_match": r["oracle_match"],
                                   "elapsed_ms": r["elapsed_ms"]})
                ranked.sort(key=lambda r: (bool(r["regressions"]),
                                           -len(r["restored_journeys"]),
                                           r["cost"], r["fix_id"]))
                _fixes_cache.clear()
                _fixes_cache[key] = ranked
            return _fixes_cache[key]

        def do_POST(self):
            url = urlparse(self.path)
            if url.path != "/api/rehearse":
                self._json({"error": "not found"}, 404)
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                receipt = store.rehearse(db, catalog, payload["fix_id"],
                                         payload.get("now_unix"),
                                         payload.get("build_sha"))
                self._json(receipt)
            except KeyError:
                self._json({"error": "fix_id required"}, 400)
            except StopIteration:
                self._json({"error": "unknown fix"}, 404)
            except Exception as exc:
                self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    return Handler


def serve(db, catalog, port=8765):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(db, catalog))
    print(f"LipiGate UI at http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
