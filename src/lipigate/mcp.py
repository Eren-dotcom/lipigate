"""Minimal MCP stdio server: a coding agent asks LipiGate before merging
a localization PR. JSON-RPC 2.0, one message per line, no new deps.

Tools are read-only except lipigate_rehearse, which always rolls back.
There is deliberately no apply tool: an agent can prove a fix, a human
commits it.
"""
import json
import sys

from . import store

_CTX = {"now_unix": {"type": "integer",
                     "description": "Gate clock (unix seconds). Default: release T0."},
        "build_sha": {"type": "string",
                      "description": "Build the waiver must match. Default: release build."}}

TOOLS = [
    {"name": "lipigate_gate",
     "description": "Run the connected release gate over all journeys: "
                    "PASS/FAIL/UNKNOWN/WAIVED per screen/key/locale/sample/target, "
                    "with the failing hop as reason_code. Call before merging "
                    "a localization change.",
     "inputSchema": {"type": "object", "properties": _CTX}},
    {"name": "lipigate_explain",
     "description": "Path receipt for one journey: screen -> key -> selected "
                    "CLDR variant -> font fallback chain, uncovered codepoints, "
                    "waiver states.",
     "inputSchema": {"type": "object",
                     "properties": {"journey_id": {"type": "string"}, **_CTX},
                     "required": ["journey_id"]}},
    {"name": "lipigate_waivers",
     "description": "Waiver audit at a clock/build: ACTIVE, EXPIRING_SOON, "
                    "EXPIRED, WRONG_BUILD or REVOKED per waiver.",
     "inputSchema": {"type": "object", "properties": _CTX}},
    {"name": "lipigate_rehearse",
     "description": "Rehearse a candidate fix inside a Relate transaction, "
                    "re-run the gate plus independent oracle, require zero "
                    "regressions, then ALWAYS roll back. Returns the receipt; "
                    "never mutates the store.",
     "inputSchema": {"type": "object",
                     "properties": {"fix_id": {"type": "string"}, **_CTX},
                     "required": ["fix_id"]}},
]


def _call(db, catalog, name, args):
    now, build = args.get("now_unix"), args.get("build_sha")
    if name == "lipigate_rehearse":
        return store.rehearse(db, catalog, args["fix_id"], now, build)
    with store.open_store(db, read_only=True) as conn:
        if name == "lipigate_gate":
            rows, ms = store.gate_rows(conn, catalog, now, build)
            return {"summary": store.summary(rows), "elapsed_ms": round(ms, 2),
                    "pass_scope": "PASS = CLDR plural + target cmap; visual UNKNOWN",
                    "rows": rows}
        if name == "lipigate_explain":
            out = store.explain(conn, catalog, args["journey_id"], now, build)
            if out is None:
                raise ValueError(f"unknown journey {args['journey_id']!r}")
            out["waivers"] = store.waivers(conn, catalog, now, build)
            return out
        if name == "lipigate_waivers":
            return {"waivers": store.waivers(conn, catalog, now, build)}
    raise ValueError(f"unknown tool {name!r}")


def handle(db, catalog, msg):
    """One JSON-RPC message -> response dict, or None for notifications."""
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None
    try:
        if method == "initialize":
            result = {"protocolVersion": (msg.get("params") or {}).get(
                          "protocolVersion", "2024-11-05"),
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "lipigate", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            try:
                out = _call(db, catalog, params.get("name"),
                            params.get("arguments") or {})
                result = {"content": [{"type": "text",
                                       "text": json.dumps(out, ensure_ascii=False)}],
                          "structuredContent": out, "isError": False}
            except Exception as exc:  # tool errors are results, not crashes
                result = {"content": [{"type": "text",
                                       "text": f"{type(exc).__name__}: {exc}"}],
                          "isError": True}
        else:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32601, "message": f"unknown method {method}"}}
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve_stdio(db, catalog, stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": str(exc)}}
        else:
            resp = handle(db, catalog, msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
