"""Advanced batch: skeleton patch generation."""
from lipigate import store
from lipigate.heal import heal, skeleton_fixes, TODO
from lipigate.probes import load_catalog


def test_skeleton_fixes_todo_never_invented():
    cat = load_catalog()
    cat["fixes"] = []  # no curated fixes: skeletons must cover gaps
    skels = skeleton_fixes(cat)
    ids = {s["id"] for s in skels}
    assert "SKEL-mr-other-cart.items_selected" in ids
    assert "SKEL-pl-other-billing.credits_left" in ids
    assert "SKEL-ar-many-orders.units_shipped" in ids
    assert all(TODO in s["payload"]["text"] for s in skels)


def test_heal_patch_diff_and_file(tmp_path):
    patch = tmp_path / "heal.patch"
    report = heal(store.DB, load_catalog(), out_db=tmp_path / "h.rl",
                  patch_out=patch)
    assert report["after"]["FAIL"] == 0
    assert "other {# kredytu pozostało}" in report["patch_diff"]
    assert patch.read_text(encoding="utf-8") == report["patch_diff"]
    assert "```diff" in report["pr_comment"]
    assert report["skeleton_candidates"]  # generated, curated fixes preferred
    assert not any(a["skeleton"] for a in report["applied"])
