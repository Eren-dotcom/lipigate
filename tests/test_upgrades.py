"""Top-3 upgrades: static demo snapshot, MCP surface, real-catalog check."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from lipigate import cli, store
from lipigate.check import check
from lipigate.probes import ROOT

EXAMPLES = ROOT / "examples" / "real-catalog"


# --- real-catalog check ---------------------------------------------------

def _row(out, key, locale, sample):
    return next(r for r in out["rows"]
                if (r["key"], r["locale"], r["sample"]) == (key, locale, sample))


def test_check_catches_planted_defects():
    out = check(EXAMPLES, "android-inapp")
    assert out["summary"] == {"PASS": 82, "FAIL": 9, "WAIVED": 0,
                              "UNKNOWN": 7, "verdict": "BLOCKED"}
    # Marathi missing 'other'; Polish decimal trap; Arabic missing categories.
    assert _row(out, "cart.items", "mr", "2")["reason_code"] == "PLURAL_VARIANT_MISSING"
    assert _row(out, "cart.items", "mr", "1")["effective_status"] == "PASS"
    assert _row(out, "billing.credits", "pl", "1")["effective_status"] == "PASS"
    assert _row(out, "billing.credits", "pl", "1.0")["effective_status"] == "FAIL"
    for sample in ("0", "2", "11"):
        assert _row(out, "orders.units", "ar", sample)["effective_status"] == "FAIL"
    assert _row(out, "orders.units", "ar", "100")["effective_status"] == "PASS"
    # Nested select fails closed, never green.
    assert _row(out, "home.offer", "en", "2")["effective_status"] == "UNKNOWN"
    assert _row(out, "home.offer", "en", "2")["reason_code"] == "ICU_UNSUPPORTED"


def test_check_target_changes_glyph_verdict():
    kiosk = check(EXAMPLES, "linux-kiosk-min")
    assert _row(kiosk, "checkout.pay", "mr", "0")["reason_code"] == "GLYPH_CHAIN_GAP"
    desktop = check(EXAMPLES, "desktop-os-auto")
    assert _row(desktop, "checkout.pay", "mr", "0")["effective_status"] == "UNKNOWN"


def test_check_cli_exit_codes(capsys):
    assert cli.main(["check", str(EXAMPLES)]) == 1
    assert "PLURAL_VARIANT_MISSING" in capsys.readouterr().out
    assert cli.main(["check", str(EXAMPLES), "--target", "nope"]) == 2
    assert cli.main(["check", "/nonexistent-dir"]) == 2


def test_check_missing_key_and_bad_shape(tmp_path):
    (tmp_path / "en.json").write_text(json.dumps({"a.b": "Hello"}))
    (tmp_path / "mr.json").write_text(json.dumps({}))
    out = check(tmp_path)
    assert _row(out, "a.b", "mr", "0")["effective_status"] == "FAIL"
    (tmp_path / "pl.json").write_text(json.dumps({"a.b": {"nested": 1}}))
    with pytest.raises(ValueError):
        check(tmp_path)


# --- MCP stdio surface ------------------------------------------------------

def _mcp_session(db, messages):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run(
        [sys.executable, "-m", "lipigate.cli", "--db", str(db), "mcp"],
        input="\n".join(json.dumps(m) for m in messages) + "\n",
        capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, proc.stderr
    return [json.loads(line) for line in proc.stdout.splitlines()]


def test_mcp_stdio_end_to_end(tmp_path):
    db = tmp_path / "copy.rl"
    shutil.copy(store.DB, db)
    replies = _mcp_session(db, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "lipigate_gate", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "lipigate_explain",
                    "arguments": {"journey_id": "j-pl-1_0-web"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "lipigate_waivers", "arguments": {"now_unix": 1796923800}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
         "params": {"name": "lipigate_rehearse",
                    "arguments": {"fix_id": "FIX-add-mr-other"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
         "params": {"name": "lipigate_apply", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 8, "method": "nope"},
    ])
    by_id = {r["id"]: r for r in replies}
    assert by_id[1]["result"]["serverInfo"]["name"] == "lipigate"
    assert [t["name"] for t in by_id[2]["result"]["tools"]] == [
        "lipigate_gate", "lipigate_explain", "lipigate_waivers", "lipigate_rehearse"]
    gate = by_id[3]["result"]["structuredContent"]
    assert gate["summary"]["verdict"] == "BLOCKED" and len(gate["rows"]) == 29
    explain = by_id[4]["result"]["structuredContent"]
    assert explain["category"] == "other"
    assert explain["reason_code"] == "PLURAL_VARIANT_MISSING"
    waivers = {w["waiver_id"]: w["waiver_state"]
               for w in by_id[5]["result"]["structuredContent"]["waivers"]}
    assert waivers["W-mr-cart"] == "EXPIRED"
    receipt = by_id[6]["result"]["structuredContent"]
    assert receipt["decision"] == "VERIFIED_NO_REGRESSION"
    assert receipt["rolled_back"] is True and receipt["after_equals_before"] is True
    # No apply tool exists for agents; unknown method is a JSON-RPC error.
    assert by_id[7]["result"]["isError"] is True
    assert by_id[8]["error"]["code"] == -32601
    with store.open_store(db, read_only=True) as conn:
        assert store.counts(conn) == (207, 441)  # rehearsal left store untouched


# --- static demo snapshot ---------------------------------------------------

@pytest.fixture(scope="module")
def static_demo(tmp_path_factory):
    spec = importlib.util.spec_from_file_location(
        "build_static_demo", ROOT / "scripts" / "build_static_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = tmp_path_factory.mktemp("demo")
    stats = module.build(out)
    return out, stats


def test_static_demo_snapshot_complete(static_demo):
    out, stats = static_demo
    assert stats["contexts"] == 4 and stats["journeys_per_context"] == 29
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "LIVE" in html and "Static snapshot fallback" in html
    assert "vendor/relate-wasm/relate.js" in html  # live WASM, snapshot fallback
    assert (out / "seed.cypher").exists()
    assert "CREATE (:Journey" in (out / "seed.cypher").read_text()
    embedded = re.search(
        r'<script id="payload" type="application/json">(.*?)</script>',
        html, re.S).group(1)
    snap = json.loads(embedded)
    assert snap == json.loads((out / "snapshot.json").read_text(encoding="utf-8"))
    t0 = snap["contexts"]["0|rel-2026.12.10+4f9a2c1"]
    expiry = snap["contexts"]["3600|rel-2026.12.10+4f9a2c1"]
    alt = snap["contexts"]["0|rel-2026.12.10+9be11d0"]
    assert t0["summary"]["WAIVED"] == 1 and expiry["summary"]["WAIVED"] == 0
    assert {w["waiver_id"]: w["waiver_state"] for w in alt["waivers"]}[
        "W-mr-cart"] == "WRONG_BUILD"
    for ctx in snap["contexts"].values():
        assert len(ctx["rows"]) == len(ctx["explains"]) == 29
        assert ctx["fixes"][0]["receipt"]["decision"] == "VERIFIED_NO_REGRESSION"
        assert ctx["fixes"][-1]["receipt"]["decision"] == "REJECTED_REGRESSION"
    assert "MATCH" in snap["cypher"]["gate_journeys"]
    assert len(snap["fixes"]) == 8 and all(f["mutation"] for f in snap["fixes"])
    assert len(snap["presets"]) >= 3 and "CREATE" in snap["seed"]


# --- heal loop + live WASM verification -------------------------------------

def test_heal_reaches_zero_fail_and_leaves_original(tmp_path):
    import hashlib
    from lipigate.heal import heal
    from lipigate.probes import load_catalog
    before_hash = hashlib.sha256(store.DB.read_bytes()).hexdigest()
    report = heal(store.DB, load_catalog(), out_db=tmp_path / "healed.rl")
    assert report["before"]["FAIL"] == 7
    assert report["after"]["FAIL"] == 0
    assert report["after"]["PASS"] == 27 and report["after"]["UNKNOWN"] == 2
    assert len(report["applied"]) == 7
    assert all(f["regressions"] == [] for f in report["applied"])
    assert "## LipiGate heal report" in report["pr_comment"]
    assert "FIX-add-mr-other" in report["pr_comment"]
    assert hashlib.sha256(store.DB.read_bytes()).hexdigest() == before_hash
    assert cli.main(["heal"]) == 0


def test_wasm_demo_matches_python_gate(static_demo):
    import shutil as _shutil
    if not _shutil.which("node"):
        pytest.skip("node not available")
    out, _ = static_demo
    if not (out / "vendor/relate-wasm/relate_bg.wasm").exists():
        # Test build ran without vendored wasm; verify the committed demo.
        out = ROOT / "docs" / "demo"
    proc = subprocess.run(
        ["node", str(ROOT / "scripts/verify_wasm.mjs"), str(out)],
        capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "WASM DEMO VERIFIED" in proc.stdout
    assert "gate rows match Python: 29/29" in proc.stdout
