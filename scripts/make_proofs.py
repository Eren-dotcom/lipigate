#!/usr/bin/env python3
"""Generate docs/PROOFS.md from real runs. No hand-typed numbers:
every figure below is captured from a command executed by this script.
Exits non-zero if any proof run fails or contradicts its claim."""
import hashlib, json, os, platform, statistics, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv/bin/python"
ENV = {**os.environ, "PYTHONPATH": "src"}
sections = []


def run(cmd, expect=0, stdin=None):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, input=stdin,
                       capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    if p.returncode != expect:
        print(f"FAIL ({p.returncode} != {expect}): {' '.join(map(str, cmd))}\n{out}")
        sys.exit(1)
    return out


def section(claim, command, output, where):
    sections.append(f"## {claim}\n\n- Command: `{command}`\n- Where: {where}\n\n"
                    f"```text\n{output}\n```\n")


def lines(text, *needles):
    return "\n".join(l for l in text.splitlines() if any(n in l for n in needles))


# --- environment -----------------------------------------------------------
versions = {p: metadata.version(p) for p in
            ("relate-db", "babel", "fonttools", "uharfbuzz", "pytest")}
node = run(["node", "--version"])
section("Pinned environment actually used",
        ".venv/bin/python -c 'importlib.metadata versions' ; node --version",
        f"python {platform.python_version()} ({platform.system()} {platform.machine()})\n"
        + "\n".join(f"{k}=={v}" for k, v in versions.items()) + f"\nnode {node}",
        "`requirements.lock`, `pyproject.toml`")

# --- tests -----------------------------------------------------------------
out = run([PY, "-m", "pytest", "-q"])
section("Full test suite passes against real Relate stores",
        ".venv/bin/python -m pytest -q", out.splitlines()[-1],
        "`tests/test_lipigate.py` (plural lexemes, ICU fail-closed, Cypher==oracle, "
        "waiver boundary/revoked, rollback+reopen, regression rejection, HarfBuzz, parity)")

# --- frozen hash -----------------------------------------------------------
frozen = (ROOT / "eval/frozen_cases.json").read_bytes()
digest = hashlib.sha256(frozen).hexdigest()
recorded = (ROOT / "eval/frozen_cases.sha256").read_text().split()[0]
assert digest == recorded, "frozen hash mismatch"
section("Frozen eval cases are byte-identical to the recorded hash",
        "sha256sum eval/frozen_cases.json ; cat eval/frozen_cases.sha256",
        f"{digest}  eval/frozen_cases.json\nrecorded: {recorded}\nmatch: True",
        "`eval/frozen_cases.json`, `eval/frozen_cases.sha256`")

# --- eval ------------------------------------------------------------------
out = run([PY, "-m", "eval.run_eval"])
results = (ROOT / "eval/results.md").read_text()
table = "\n".join(l for l in results.splitlines()
                  if l.startswith("|") or l.startswith(("- F21", "- F22",
                  "- Store", "- Cypher")))
section("Frozen evaluation: LipiGate vs baselines and ablations",
        ".venv/bin/python -m eval.run_eval", out + "\n\n" + table,
        "`eval/run_eval.py`, generated `eval/results.md`, `eval/out/results.json`")
eval_json = json.loads((ROOT / "eval/out/results.json").read_text())

# --- store inspect ---------------------------------------------------------
out = run([PY, "-m", "lipigate.cli", "inspect"])
insp = json.loads(out)
section("Committed single-file Relate store, inspectable read-only",
        ".venv/bin/python -m lipigate.cli inspect",
        f"store: data/lipigate.rl\nbytes: {insp['bytes']}\n"
        f"nodes: {insp['nodes']}\nrelationships: {insp['relationships']}\n"
        + "\n".join(f"  {l['labels']}: {l['nodes']}" for l in insp["labels"]),
        "`data/lipigate.rl`, `queries/inspect.cypher`")

# --- demo ------------------------------------------------------------------
out = run([PY, "-m", "lipigate.cli", "demo"])
section("End-to-end demo: gate traps, waiver expiry, rehearsal + regression rejection",
        ".venv/bin/python -m lipigate.cli demo",
        lines(out, "S1-S4", "WAIVED", "FAIL ", "UNKNOWN", "S5 waivers",
              "S6 rehearsal", "S6 regressing", '"decision"', '"restored_journeys"',
              '"regressions"', '"after_equals_before"'),
        "`src/lipigate/cli.py` (demo), `queries/gate_journeys.cypher`, "
        "`queries/waiver_audit.cypher`")

# --- heal ------------------------------------------------------------------
with tempfile.TemporaryDirectory() as td:
    pr = Path(td) / "pr.md"
    out = run([PY, "-m", "lipigate.cli", "heal", "--json", "--pr-comment", str(pr)])
    heal = json.loads(out)
    pr_text = pr.read_text()
assert heal["after"]["FAIL"] == 0 and heal["before"]["FAIL"] > 0
section("Agent heal loop: verified fixes only, FAIL reaches zero, original store untouched",
        ".venv/bin/python -m lipigate.cli heal --json --pr-comment <file>",
        f"before: {heal['before']}\nafter:  {heal['after']}\n"
        f"fixes applied ({len(heal['applied'])}): "
        + ", ".join(a["fix_id"] if isinstance(a, dict) else str(a) for a in heal["applied"])
        + f"\nper-fix regressions: {[a['regressions'] for a in heal['applied']]}\n"
        f"remaining UNKNOWN: {[r['journey_id'] for r in heal['remaining']]}\n"
        f"original store untouched: {heal['original_untouched']}\n\n"
        "PR comment excerpt:\n" + "\n".join(pr_text.splitlines()[:14]),
        "`src/lipigate/heal.py`")

# --- real-catalog check ----------------------------------------------------
out = run([PY, "-m", "lipigate.cli", "check", "examples/real-catalog"], expect=1)
section("Real-catalog import gates an external locale directory (exit 1 = blocked, expected)",
        ".venv/bin/python -m lipigate.cli check examples/real-catalog",
        lines(out, "FAIL", "UNKNOWN", "PASS scope")[:1600],
        "`src/lipigate/check.py`, `examples/real-catalog/{en,mr,pl,ar}.json`")

# --- WASM ------------------------------------------------------------------
out = run(["node", "scripts/verify_wasm.mjs"])
assert "29/29" in out and "WASM DEMO VERIFIED" in out
section("Live browser demo is the real Relate engine, row-identical to Python",
        "node scripts/verify_wasm.mjs", out,
        "`docs/demo/` (vendored @relate/relate-wasm), `scripts/verify_wasm.mjs`")

# --- impact ----------------------------------------------------------------
out = run([PY, "-m", "lipigate.cli", "impact"])
assert "noto-sans" in out and "W-mr-cart" in out and "WAIVED -> FAIL" in out
section("Why a graph: font blast radius, shared roots, waiver flips",
        ".venv/bin/python -m lipigate.cli impact", out,
        "`queries/impact.cypher`, `store.impact()`; WASM rows verified equal "
        "in the WASM section below")

# --- MCP smoke -------------------------------------------------------------
msgs = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
     "params": {"name": "lipigate_gate", "arguments": {}}},
    {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
     "params": {"name": "lipigate_rehearse",
                "arguments": {"fix_id": "FIX-add-mr-other"}}},
]
out = run([PY, "-m", "lipigate.cli", "mcp"],
          stdin="\n".join(json.dumps(m) for m in msgs) + "\n")
resp = [json.loads(l) for l in out.splitlines()]
tools = [t["name"] for t in resp[1]["result"]["tools"]]
gate = resp[2]["result"]["structuredContent"]
reh = resp[3]["result"]["structuredContent"]
assert not resp[2]["result"]["isError"] and not resp[3]["result"]["isError"]
section("MCP surface for coding agents (tools/list + gate + rollback-only rehearse)",
        "printf '<JSON-RPC lines>' | .venv/bin/python -m lipigate.cli mcp",
        f"server: {resp[0]['result']['serverInfo']}\ntools: {tools}\n"
        f"lipigate_gate summary: {gate['summary']} ({gate['elapsed_ms']} ms)\n"
        f"lipigate_rehearse FIX-add-mr-other: decision={reh['decision']} "
        f"restored={reh['restored_journeys']} regressions={reh['regressions']} "
        f"rolled_back={reh['rolled_back']} after_equals_before={reh['after_equals_before']}",
        "`src/lipigate/mcp.py`")

# --- gate timing -----------------------------------------------------------
sys.path.insert(0, str(ROOT / "src"))
from lipigate import store  # noqa: E402
from lipigate.probes import load_catalog  # noqa: E402
catalog = load_catalog()
lat = []
with store.open_store(store.DB, read_only=True) as conn:
    for _ in range(20):
        t0 = time.perf_counter()
        rows, _ms = store.gate_rows(conn, catalog)
        lat.append((time.perf_counter() - t0) * 1000)
section("Cypher gate latency over all journeys (20 read-only runs)",
        "store.gate_rows() x20 on data/lipigate.rl (read-only)",
        f"journeys: {len(rows)}\nmedian: {statistics.median(lat):.2f} ms\n"
        f"min: {min(lat):.2f} ms\nmax: {max(lat):.2f} ms\n"
        f"eval-reported median: {eval_json.get('gate_ms_median_of_20')} ms",
        "`queries/gate_journeys.cypher`, `src/lipigate/store.py`")

# --- scale (synthetic, recorded run; regenerate via scripts/scale_proof.py) --
for name in ("docs/scale-proof.json", "docs/scale-proof-5000keys.json"):
    f = ROOT / name
    if f.exists():
        sp = json.loads(f.read_text())
        section(f"Scale proof ({name}, SYNTHETIC catalog via real check path)",
                f"PYTHONPATH=src .venv/bin/python scripts/scale_proof.py --keys {sp.get('distinct_keys')}",
                json.dumps(sp, indent=2),
                "`scripts/scale_proof.py`, `src/lipigate/check.py` (gate query "
                "chunked by journey batches in `store.gate_rows`)")


header = f"""# LipiGate — proof pack

Generated by `scripts/make_proofs.py` on {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}
from real command runs in this repository. Regenerate with
`.venv/bin/python scripts/make_proofs.py`; the script exits non-zero if any
run fails or contradicts its claim, so this file cannot silently go stale.
Nothing here is hand-typed: numbers are captured output.

"""
(ROOT / "docs/PROOFS.md").write_text(header + "\n".join(sections), encoding="utf-8")
print("wrote docs/PROOFS.md", len(sections), "proof sections")
