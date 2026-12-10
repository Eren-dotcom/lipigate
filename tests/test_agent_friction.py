"""4-AI agent-test friction fixes: demo completeness, heal banner,
gate exit footer, eval write-if-changed."""
import importlib.util
from pathlib import Path

from lipigate import cli, store
from lipigate.heal import pr_comment
from lipigate.probes import load_catalog

ROOT = Path(__file__).resolve().parents[1]


def test_demo_prints_every_problem_journey(capsys):
    assert cli.demo(store.DB, load_catalog()) == 0
    out = capsys.readouterr().out
    with store.open_store(store.DB, read_only=True) as conn:
        rows, _ = store.gate_rows(conn, load_catalog())
    problems = [r["journey_id"] for r in rows if r["effective_status"] != "PASS"]
    assert len(problems) == 10  # 7 FAIL + 1 WAIVED + 2 UNKNOWN
    for jid in problems:
        assert jid in out
    assert "all 10 problem journeys" in out


def test_heal_banner_on_top():
    report = {
        "before": {"verdict": "BLOCKED", "PASS": 19, "FAIL": 7,
                   "WAIVED": 1, "UNKNOWN": 2},
        "after": {"verdict": "REVIEW", "PASS": 27, "FAIL": 0,
                  "WAIVED": 0, "UNKNOWN": 2},
        "applied": [], "patch_diff": "", "remaining": [],
    }
    text = pr_comment(report, [])
    assert text.index("Original store NOT modified") < text.index("Gate before")
    assert "2 UNKNOWN remain: human decision required, do not merge" in text
    assert text.index("do not merge") < text.index("Gate after")


def test_gate_footer_explains_exit_1(capsys):
    assert cli.main(["gate"]) == 1
    assert "exit 1 = BLOCKED" in capsys.readouterr().out


def test_eval_write_if_changed(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "run_eval", ROOT / "eval" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    f = tmp_path / "out.txt"
    assert mod.write_if_changed(f, "same\n") is True
    mtime = f.stat().st_mtime_ns
    assert mod.write_if_changed(f, "same\n") is False
    assert f.stat().st_mtime_ns == mtime
    assert mod.write_if_changed(f, "changed\n") is True


def test_rehearse_no_effect_hint_names_unreachable_from_font():
    # Standalone, noto-deva is unreachable on linux-kiosk-min, so the
    # arabic edge is a no-op — the receipt must explain, not just reject.
    receipt = store.rehearse(store.DB, load_catalog(),
                             "FIX-add-arabic-fallback-kiosk")
    assert receipt["decision"] == "REJECTED_NO_EFFECT"
    assert "from-font 'noto-deva' is unreachable on target 'linux-kiosk-min'" \
        in receipt["hint"]
    assert "apply FIX-add-deva-fallback-kiosk first" in receipt["hint"]
    assert "verified in sequence, not standalone" in receipt["hint"]


def test_heal_annotates_order_dependent_fix(tmp_path):
    from lipigate.heal import heal
    report = heal(store.DB, load_catalog(), out_db=tmp_path / "healed.rl")
    by_id = {f["fix_id"]: f for f in report["applied"]}
    arabic = by_id["FIX-add-arabic-fallback-kiosk"]
    assert arabic["requires"] == "FIX-add-deva-fallback-kiosk"
    assert by_id["FIX-add-deva-fallback-kiosk"]["requires"] is None
    assert ("requires FIX-add-deva-fallback-kiosk first "
            "(verified in sequence, not standalone)") in report["pr_comment"]
