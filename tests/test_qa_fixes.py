"""Regression tests for arena.ai QA findings B1-B12 (verified in code first)."""
import copy
import shutil

import pytest

from lipigate import oracle, store
from lipigate.probes import (MAX_FALLBACK_HOPS, is_plural_pattern,
                             load_catalog, parse_variants, probe_fonts)


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


@pytest.fixture(scope="module")
def facts(catalog):
    return probe_fonts(catalog)


@pytest.fixture(scope="module")
def db(tmp_path_factory, catalog):
    path = tmp_path_factory.mktemp("qa") / "lipigate.rl"
    store.seed(path, catalog)
    return path


def copy_db(db, tmp_path):
    dst = tmp_path / "copy.rl"
    shutil.copy(db, dst)
    return dst


def row(rows, jid):
    return next(r for r in rows if r["journey_id"] == jid)


# B1: exception mid-rehearsal rolls back; B10: rejected apply flags.
def test_b1_exception_rolls_back(db, catalog, tmp_path, monkeypatch):
    path = copy_db(db, tmp_path)
    with store.open_store(path, read_only=True) as conn:
        before_counts = store.counts(conn)
    monkeypatch.setattr(store.oracle, "gate",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        store.rehearse(path, catalog, "FIX-add-mr-other")
    monkeypatch.undo()
    with store.open_store(path, read_only=True) as conn:  # reopen: nothing landed
        assert store.counts(conn) == before_counts
        rows, _ = store.gate_rows(conn, catalog)
    assert row(rows, "j-mr-2-android")["effective_status"] == "WAIVED"


def test_b10_rejected_apply_rolled_back_flags(db, catalog, tmp_path):
    receipt = store.rehearse(copy_db(db, tmp_path), catalog,
                             "FIX-primary-notosans-checkout", apply=True)
    assert receipt["decision"] == "REJECTED_REGRESSION"
    assert receipt["applied"] is False and receipt["rolled_back"] is True
    assert receipt["after_equals_before"] is True


# B2: Cypher fail-closed on parse_status / NULL codepoints.
def test_b2_parse_status_and_null_codepoints_unknown(db, catalog, tmp_path):
    path = copy_db(db, tmp_path)
    with store.open_store(path) as conn:
        rows, _ = store.gate_rows(conn, catalog)
        passing = [r for r in rows if r["effective_status"] == "PASS"
                   and r["variant_id"]][:2]
        conn.execute("MATCH (v:MessageVariant {id:$id}) SET v.parse_status='WEIRD'",
                     {"id": passing[0]["variant_id"]})
        conn.execute("MATCH (v:MessageVariant {id:$id}) SET v.codepoints=null",
                     {"id": passing[1]["variant_id"]})
        rows, _ = store.gate_rows(conn, catalog)
    assert row(rows, passing[0]["journey_id"])["effective_status"] == "UNKNOWN"
    assert row(rows, passing[0]["journey_id"])["reason_code"] == "ICU_UNSUPPORTED"
    assert row(rows, passing[1]["journey_id"])["effective_status"] == "UNKNOWN"
    assert row(rows, passing[1]["journey_id"])["reason_code"] == "CODEPOINTS_MISSING"


# B3: findings are a view — stale edges pruned, non-live findings resolved.
def test_b3_sync_findings_prunes_and_resolves(db, catalog, tmp_path):
    path = copy_db(db, tmp_path)
    with store.open_store(path) as conn:
        conn.execute("MATCH (f:Finding {status:'OPEN'}) WITH f LIMIT 1 "
                     "MERGE (c:Codepoint {cp:999999}) MERGE (f)-[:UNCOVERED_CP]->(c)")
        conn.execute("CREATE (:Finding {id:'find:stale:X', status:'OPEN', "
                     "reason_code:'X', severity:'BLOCKER'})")
        store._sync_findings(conn, catalog)
        stale, _ = store._rows(conn, "MATCH (f:Finding {id:'find:stale:X'}) "
                                     "RETURN f.status AS s")
        fake, _ = store._rows(conn, "MATCH (:Finding)-[:UNCOVERED_CP]->"
                                    "(c:Codepoint {cp:999999}) RETURN count(c) AS c")
    assert stale[0]["s"] == "RESOLVED"
    assert fake[0]["c"] == 0


# B4: any rank worsening is a regression; no-effect fix rejected.
def test_b4_waived_to_fail_is_regression(db, catalog, tmp_path):
    receipt = store.rehearse(copy_db(db, tmp_path), catalog, "FIX-revoke-waiver")
    assert receipt["decision"] == "REJECTED_REGRESSION"
    assert "j-mr-2-android" in receipt["regressions"]  # WAIVED -> FAIL


def test_b4_no_effect_fix_rejected(db, catalog, tmp_path):
    # Waiver already active at T0; extending it changes no gate row.
    receipt = store.rehearse(copy_db(db, tmp_path), catalog, "FIX-extend-waiver")
    assert receipt["decision"] == "REJECTED_NO_EFFECT"
    assert receipt["applied"] is False and receipt["rolled_back"] is True


# B5: one hop cap, templated into Cypher and enforced in oracle.
def test_b5_single_hop_cap(catalog):
    cypher = store._query("gate_journeys.cypher")
    assert f"*0..{MAX_FALLBACK_HOPS}" in cypher
    assert "__MAX_FALLBACK_HOPS__" not in cypher
    cat = copy.deepcopy(catalog)
    cat["targets"] = [{"id": "t", "profiled": True,
                       "chain": [[f"f{i}", f"f{i+1}", 1] for i in range(12)]}]
    chain = oracle._chain(cat, "t", "f0")
    assert max(hop for _, hop in chain) == MAX_FALLBACK_HOPS


# B6: structural plural detection, not substring.
def test_b6_plural_word_in_plain_text_is_simple():
    assert not is_plural_pattern("plural forms explained")
    assert parse_variants("plural forms explained") == [
        ("simple", "plural forms explained", "OK")]
    assert is_plural_pattern("{count, plural, other {# items}}")
    assert parse_variants("{count, pluralx, other {#}}")[0][2] == "UNSUPPORTED"


# B7: bad primary font is a no-op; oracle is total.
def test_b7_set_primary_font_validates_first(db, catalog, tmp_path):
    cat = copy.deepcopy(catalog)
    cat["fixes"].append({"id": "FIX-bad-font", "kind": "SET_PRIMARY_FONT",
                         "fix_class": "DEFECT_FIX", "cost": 1,
                         "payload": {"screen": "checkout", "font": "no-such-font"}})
    path = copy_db(db, tmp_path)
    receipt = store.rehearse(path, cat, "FIX-bad-font", apply=True)
    assert receipt["decision"] == "REJECTED_NO_EFFECT"
    assert receipt["applied"] is False
    with store.open_store(path, read_only=True) as conn:
        out = store.explain(conn, cat, "j-ar-pay-android")
    assert out["font_chain"], "screen kept its primary font"


def test_b7_oracle_total_on_missing_pieces(catalog, facts):
    cat = copy.deepcopy(catalog)
    cat["screens"] = [s for s in cat["screens"] if s["id"] != "checkout"]
    rows = oracle.gate(cat, facts)  # must not raise
    assert row(rows, "j-ar-pay-android")["effective_status"] == "UNKNOWN"
    assert row(rows, "j-ar-pay-android")["reason_code"] == "FONT_CHAIN_MISSING"
    cat2 = copy.deepcopy(catalog)
    cat2["journeys"].append({"id": "j-ghost", "key": "no.key", "locale": "en",
                             "sample": "1", "target": "web-latin"})
    assert row(oracle.gate(cat2, facts), "j-ghost")["reason_code"] == "CATALOG_INCOMPLETE"


# B8: ADD_VARIANT replaces an existing variant on both sides.
def test_b8_add_variant_replace_on_match(db, catalog, tmp_path):
    cat = copy.deepcopy(catalog)
    # Replace the existing mr/other variant (kiosk glyph gap) with Latin text.
    cat["fixes"].append({"id": "FIX-replace-mr-one", "kind": "ADD_VARIANT",
                         "fix_class": "DEFECT_FIX", "cost": 1,
                         "payload": {"key": "home.notifications", "locale": "mr",
                                     "category": "other", "text": "# notifications"}})
    path = copy_db(db, tmp_path)
    receipt = store.rehearse(path, cat, "FIX-replace-mr-one", apply=True)
    assert receipt["oracle_match"] is True and receipt["applied"] is True
    with store.open_store(path, read_only=True) as conn:
        out = store.explain(conn, cat, "j-mr-notif-2-kiosk")
    assert out["variant_text"] == "# notifications"
    oracle_cat = oracle.apply_fix(cat, cat["fixes"][-1])
    pattern = next(k for k in oracle_cat["keys"]
                   if k["id"] == "home.notifications")["variants"]["mr"]
    assert pattern.count("other {") == 1 and "notifications" in pattern


# B9: cover_hops parity + widened comparable.
def test_b9_cover_hops_parity_and_comparable(db, catalog, facts):
    with store.open_store(db, read_only=True) as conn:
        rows, _ = store.gate_rows(conn, catalog)
    expected = oracle.gate(catalog, facts)
    assert store._comparable(rows) == store._comparable(expected)
    assert row(rows, "j-en-empty-web")["cover_hops"] is None
    assert row(expected, "j-en-empty-web")["cover_hops"] is None
    mutated = copy.deepcopy(rows)
    mutated[0]["cover_hops"] = 99
    assert store._comparable(mutated) != store._comparable(rows)


# B11: waiver clock/build defaults come from the Release node.
def test_b11_defaults_from_release_node(db, catalog, tmp_path):
    path = copy_db(db, tmp_path)
    rel = catalog["release"]
    with store.open_store(path) as conn:
        conn.execute("MATCH (r:Release) SET r.now_unix=$n, r.build_sha='other-build'",
                     {"n": rel["now_unix"] + 3600})
        rows, _ = store.gate_rows(conn, catalog)  # no explicit clock/build
        states = {w["waiver_id"]: w["waiver_state"]
                  for w in store.waivers(conn, catalog)}
    assert row(rows, "j-mr-2-android")["effective_status"] == "FAIL"  # not WAIVED
    assert states["W-mr-cart"] in ("EXPIRED", "WRONG_BUILD")


# B12: canonical dump sees full properties.
def test_b12_canonical_dump_full_properties(db, tmp_path):
    path = copy_db(db, tmp_path)
    before = store.canonical_dump(path)
    with store.open_store(path) as conn:
        conn.execute("MATCH (l:Locale {id:'mr'}) SET l.script='Xxxx'")
    assert store.canonical_dump(path) != before
    with store.open_store(path) as conn:
        conn.execute("MATCH (l:Locale {id:'mr'}) SET l.script='Deva'")
        conn.execute("MATCH ()-[e:FALLBACK_TO]->() WITH e LIMIT 1 SET e.rank=99")
    assert store.canonical_dump(path) != before
