"""Real-Relate tests: probes, Cypher==oracle, waivers, rehearsal, parity."""
import shutil

import pytest
import relate

from lipigate import oracle, store
from lipigate.probes import (ROOT, catalog_categories, load_catalog,
                             parse_variants, plural_category, probe_fonts,
                             shaping_notdef)


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


@pytest.fixture(scope="module")
def facts(catalog):
    return probe_fonts(catalog)


@pytest.fixture(scope="module")
def db(tmp_path_factory, catalog):
    path = tmp_path_factory.mktemp("store") / "lipigate.rl"
    store.seed(path, catalog)
    return path


def copy_db(db, tmp_path):
    dst = tmp_path / "copy.rl"
    shutil.copy(db, dst)
    return dst


# --- probes ---------------------------------------------------------------

@pytest.mark.parametrize("locale,lexeme,expected", [
    ("pl", "1", "one"), ("pl", "1.0", "other"), ("pl", "2", "few"),
    ("pl", "5", "many"), ("pl", "11", "many"), ("pl", "1.5", "other"),
    ("hi", "0", "one"), ("mr", "0", "other"), ("mr", "1", "one"),
    ("mr", "2", "other"), ("en", "1", "one"), ("en", "2", "other"),
    ("ar", "0", "zero"), ("ar", "1", "one"), ("ar", "2", "two"),
    ("ar", "3", "few"), ("ar", "11", "many"), ("ar", "100", "other"),
])
def test_plural_lexemes(locale, lexeme, expected):
    assert plural_category(locale, lexeme) == expected


def test_catalog_categories_add_other_back():
    assert set(catalog_categories("ar")) == {"zero", "one", "two", "few", "many", "other"}
    assert set(catalog_categories("pl")) == {"one", "few", "many", "other"}


@pytest.mark.parametrize("pattern", [
    "{count, plural, one {{gender, select, female {x} other {y}}} other {z}}",
    "{count, plural, =0 {none} other {#}}",
    "{count, plural, offset:1 one {#} other {#}}",
    "{count, plural, one {#} one {#} other {#}}",
    "{count, selectordinal, one {#st} other {#th}}",
])
def test_icu_fail_closed(pattern):
    assert all(status == "UNSUPPORTED" for _, _, status in parse_variants(pattern))


def test_icu_supported_subset():
    variants = parse_variants("{count, plural, one {# item} other {# items}}")
    assert [(c, s) for c, _, s in variants] == [("one", "OK"), ("other", "OK")]
    assert parse_variants("Pay now") == [("simple", "Pay now", "OK")]
    assert parse_variants("") == [("simple", "", "OK")]


def test_harfbuzz_notdef():
    text = "वस्तू निवडली"
    assert shaping_notdef(ROOT / "fonts/generated/TinyLatin.ttf", text) is True
    assert shaping_notdef(ROOT / "fonts/NotoSansDevanagari[wdth,wght].ttf", text) is False
    assert shaping_notdef(ROOT / "fonts/generated/TinyLatin.ttf", "Pay now") is False


# --- Cypher gate vs oracle --------------------------------------------------

def test_cypher_equals_oracle_grid(db, catalog, facts):
    rel = catalog["release"]
    with store.open_store(db, read_only=True) as conn:
        for offset in (0, 3599, 3600, 86400):
            for build in (rel["build_sha"], "rel-2026.12.10+9be11d0"):
                rows, _ = store.gate_rows(conn, catalog, rel["now_unix"] + offset, build)
                expected = oracle.gate(catalog, facts, rel["now_unix"] + offset, build)
                assert store._comparable(rows) == store._comparable(expected), (offset, build)


def test_unwind_preserves_missing_and_empty_rows(db, catalog):
    with store.open_store(db, read_only=True) as conn:
        rows, _ = store.gate_rows(conn, catalog)
    by_id = {r["journey_id"]: r for r in rows}
    assert len(rows) == len(catalog["journeys"]) == 29
    assert by_id["j-en-empty-web"]["effective_status"] == "PASS"  # empty text, [null] guard
    assert by_id["j-mr-2-android"]["raw_status"] == "FAIL"        # missing variant row kept
    assert by_id["j-mr-offer-2-android"]["effective_status"] == "UNKNOWN"


def test_gate_summary_and_waiver_states(db, catalog):
    rel = catalog["release"]
    with store.open_store(db, read_only=True) as conn:
        rows, _ = store.gate_rows(conn, catalog)
        assert store.summary(rows) == {"PASS": 19, "FAIL": 7, "WAIVED": 1,
                                       "UNKNOWN": 2, "verdict": "BLOCKED"}
        at_t0 = {w["waiver_id"]: w["waiver_state"] for w in store.waivers(conn, catalog)}
        at_expiry = {w["waiver_id"]: w["waiver_state"] for w in
                     store.waivers(conn, catalog, rel["now_unix"] + 3600)}
    assert at_t0 == {"W-ar-units": "EXPIRED", "W-mr-cart": "EXPIRING_SOON",
                     "W-pl-credits": "WRONG_BUILD"}
    assert at_expiry["W-mr-cart"] == "EXPIRED"  # expires_at_unix == now is expired


def test_revoked_waiver_returns_blocker(db, catalog, tmp_path):
    path = copy_db(db, tmp_path)
    with store.open_store(path) as conn:
        conn.execute("MATCH (w:Waiver {id:'W-mr-cart'}) SET w.revoked=true")
        rows, _ = store.gate_rows(conn, catalog)
        states = {w["waiver_id"]: w["waiver_state"] for w in store.waivers(conn, catalog)}
    row = next(r for r in rows if r["journey_id"] == "j-mr-2-android")
    assert (row["raw_status"], row["effective_status"]) == ("FAIL", "FAIL")
    assert states["W-mr-cart"] == "REVOKED"


def test_duplicate_logical_id_rejected(db, tmp_path):
    path = copy_db(db, tmp_path)
    with store.open_store(path) as conn:
        with pytest.raises(relate.IntegrityError):
            conn.execute("CREATE (:Locale {id:'mr'})")


def test_explain_receipt(db, catalog):
    with store.open_store(db, read_only=True) as conn:
        out = store.explain(conn, catalog, "j-mr-notif-2-kiosk")
    assert out["reason_code"] == "GLYPH_CHAIN_GAP"
    assert out["screen"] == "home" and out["key"] == "home.notifications"
    assert [f["font"] for f in out["font_chain"]] == ["tiny-latin", "tiny-symbols"]
    assert out["uncovered"] and all(u["hex"].startswith("U+") for u in out["uncovered"])
    assert out["variant_text"]


# --- rehearsal --------------------------------------------------------------

def test_rehearse_rollback_and_reopen(db, catalog, tmp_path):
    path = copy_db(db, tmp_path)
    receipt = store.rehearse(path, catalog, "FIX-add-mr-other")
    assert receipt["decision"] == "VERIFIED_NO_REGRESSION"
    assert receipt["restored_journeys"] == ["j-mr-0-android", "j-mr-2-android"]
    assert receipt["regressions"] == [] and receipt["oracle_match"] is True
    assert receipt["rolled_back"] is True and receipt["after_equals_before"] is True
    assert receipt["counts_before"] == receipt["counts_after"]
    with store.open_store(path, read_only=True) as conn:  # reopen: still rolled back
        assert store.counts(conn) == tuple(receipt["counts_before"])
        rows, _ = store.gate_rows(conn, catalog)
    row = next(r for r in rows if r["journey_id"] == "j-mr-2-android")
    assert row["effective_status"] == "WAIVED"


def test_regressing_fix_rejected(db, catalog, tmp_path):
    receipt = store.rehearse(copy_db(db, tmp_path), catalog,
                             "FIX-primary-notosans-checkout")
    assert receipt["decision"] == "REJECTED_REGRESSION"
    assert receipt["regressions"] == ["j-ar-pay-android"]
    assert receipt["after_equals_before"] is True


def test_apply_commits_only_after_verification(db, catalog, tmp_path):
    path = copy_db(db, tmp_path)
    receipt = store.rehearse(path, catalog, "FIX-add-pl-other", apply=True)
    assert receipt["applied"] is True and receipt["rolled_back"] is False
    with store.open_store(path, read_only=True) as conn:
        rows, _ = store.gate_rows(conn, catalog)
    row = next(r for r in rows if r["journey_id"] == "j-pl-1_0-web")
    assert row["effective_status"] == "PASS"


def test_risk_deferral_is_not_a_defect_fix(db, catalog, tmp_path):
    receipt = store.rehearse(copy_db(db, tmp_path), catalog, "FIX-extend-waiver",
                             now_unix=catalog["release"]["now_unix"] + 3600)
    assert receipt["fix_class"] == "RISK_DEFERRAL"
    assert receipt["restored_journeys"] == []  # FAIL -> WAIVED is not restored


# --- store parity -----------------------------------------------------------

def test_canonical_dump_parity_rebuilt_vs_committed(db):
    assert store.canonical_dump(db) == store.canonical_dump(store.DB)
