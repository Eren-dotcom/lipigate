"""GLM red-team fixes: impact traversals (why a graph) vs real Relate."""
import json

from lipigate import store
from lipigate.cli import main
from lipigate.probes import load_catalog

CATALOG = load_catalog()
REL = CATALOG["release"]


def _impact(**kw):
    with store.open_store(read_only=True) as conn:
        return store.impact(conn, CATALOG, **kw)


def test_impact_queries_parse_from_one_file():
    queries = store.impact_queries()
    assert set(queries) == {"font_blast_radius", "shared_roots", "waiver_flips"}
    assert all("MATCH" in q for q in queries.values())


def test_font_blast_radius_sole_coverer():
    blast = {r["font_id"]: r for r in _impact()["font_blast_radius"]}
    # Polish diacritics are sole-covered by noto-sans on web-latin.
    assert blast["noto-sans"]["breaks_journey_ids"] == [
        "j-pl-1-web", "j-pl-11-web", "j-pl-2-web", "j-pl-pay-web"]
    assert blast["noto-sans"]["breaks_locales"] == ["pl"]
    assert 0x142 in blast["noto-sans"]["sole_covered_cps"]  # ł
    # Arabic sole-covered by noto-arabic; Devanagari is redundant in the
    # android chain (noto-sans later also covers it) so dropping
    # noto-deva breaks nothing despite 16 dependents.
    assert blast["noto-arabic"]["breaks_count"] == 4
    assert blast["noto-deva"]["depends_count"] == 16
    assert blast["noto-deva"]["breaks_count"] == 0
    # Breaks are always a subset of depends.
    for r in blast.values():
        assert set(r["breaks_journey_ids"]) <= set(r["depends_journey_ids"])


def test_font_blast_radius_filter():
    out = _impact(font_id="noto-arabic")
    assert [r["font_id"] for r in out["font_blast_radius"]] == ["noto-arabic"]


def test_shared_roots_cluster_failures():
    roots = {r["root_id"]: r for r in _impact()["shared_roots"]}
    mr = roots["missing-variant:cart.items_selected:mr:other"]
    assert mr["journey_ids"] == ["j-mr-0-android", "j-mr-2-android"]
    assert mr["root_kind"] == "MissingVariant"
    kiosk = roots["font-chain:linux-kiosk-min:tiny-latin"]
    assert kiosk["journey_ids"] == ["j-ar-3-kiosk", "j-mr-notif-2-kiosk"]
    assert kiosk["locales"] == ["ar", "mr"]
    assert "U+0906" in kiosk["uncovered_hex"]  # आ
    # Every open FAIL journey appears in exactly one cluster.
    clustered = [j for r in roots.values() for j in r["journey_ids"]]
    assert len(clustered) == len(set(clustered)) == 8  # 7 FAIL + 1 WAIVED(raw FAIL)


def test_waiver_flips_lineage():
    flips = {r["waiver_id"]: r for r in _impact()["waiver_flips"]}
    mr = flips["W-mr-cart"]
    assert mr["waiver_state"] == "ACTIVE" and mr["will_flip"] is True
    assert mr["effective_now"] == "WAIVED"
    assert mr["effective_if_expired_or_revoked"] == "FAIL"
    assert mr["flip_at_unix"] == REL["now_unix"] + 3600
    assert mr["seconds_until_flip"] == 3600
    assert flips["W-ar-units"]["waiver_state"] == "EXPIRED"
    assert flips["W-pl-credits"]["waiver_state"] == "WRONG_BUILD"
    # At expiry instant the flip has already happened (strict >).
    later = {r["waiver_id"]: r for r in
             _impact(now_unix=REL["now_unix"] + 3600)["waiver_flips"]}
    assert later["W-mr-cart"]["effective_now"] == "FAIL"
    assert later["W-mr-cart"]["will_flip"] is False


def test_impact_cli_json(capsys):
    assert main(["impact", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert set(out) >= {"font_blast_radius", "shared_roots", "waiver_flips"}
    assert main(["impact", "--font", "noto-sans"]) == 0
    assert "noto-sans" in capsys.readouterr().out
