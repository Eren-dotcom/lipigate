"""Agent repair loop: rehearse, apply the best verified fix, repeat.

Works on a COPY of the store; the original is never touched. Each round
ranks every remaining DEFECT_FIX candidate by transactional rehearsal
(restored journeys, zero regressions, oracle match), applies the best
one to the copy, and re-gates. Stops when no FAIL remains or no
verified fix restores anything. UNKNOWN/WAIVED are reported, not
laundered into PASS.
"""
import copy
import difflib
import json
import shutil
import tempfile
from pathlib import Path

from . import oracle, store
from .probes import catalog_categories, is_plural_pattern, parse_variants

TODO = "# TODO_TRANSLATE"


def skeleton_fixes(catalog):
    """Generate ADD_VARIANT candidates for every CLDR category a plural
    pattern is missing (Babel categories). Placeholder text is clearly
    marked TODO_TRANSLATE — heal never invents a translation; a human
    replaces the placeholder, the gate proves the shape renders."""
    covered = {(f["payload"]["key"], f["payload"]["locale"],
                f["payload"]["category"])
               for f in catalog["fixes"] if f["kind"] == "ADD_VARIANT"}
    out = []
    for key in catalog["keys"]:
        for locale, pattern in sorted(key["variants"].items()):
            if not is_plural_pattern(pattern):
                continue
            have = {c for c, _, s in parse_variants(pattern) if s == "OK"}
            for cat in catalog_categories(locale):
                if cat in have or (key["id"], locale, cat) in covered:
                    continue
                out.append({
                    "id": f"SKEL-{locale}-{cat}-{key['id']}",
                    "kind": "ADD_VARIANT", "fix_class": "DEFECT_FIX", "cost": 5,
                    "skeleton": True,
                    "payload": {"key": key["id"], "locale": locale,
                                "category": cat,
                                "text": f"{TODO} {locale} {cat} {key['id']}"}})
    return out


def _variants_json(catalog):
    return json.dumps({k["id"]: k["variants"] for k in catalog["keys"]},
                      ensure_ascii=False, indent=2, sort_keys=True).splitlines()


def patch_diff(before_catalog, after_catalog):
    """Unified diff of message variants: the actual patch heal produced."""
    return "\n".join(difflib.unified_diff(
        _variants_json(before_catalog), _variants_json(after_catalog),
        fromfile="catalog variants (before)", tofile="catalog variants (healed)",
        lineterm="")) + "\n"


def heal(db, catalog, now_unix=None, build_sha=None, out_db=None, max_rounds=20,
         patch_out=None):
    tmp = None
    if out_db is None:
        tmp = tempfile.TemporaryDirectory()
        work = Path(tmp.name) / "healed.rl"
    else:
        work = Path(out_db)
    shutil.copy(db, work)
    before_catalog = copy.deepcopy(catalog)
    catalog = copy.deepcopy(catalog)
    skeletons = skeleton_fixes(catalog)
    catalog["fixes"] = catalog["fixes"] + skeletons
    applied, tried = [], set()
    try:
        with store.open_store(work, read_only=True) as conn:
            before_rows, _ = store.gate_rows(conn, catalog, now_unix, build_sha)
        before = store.summary(before_rows)
        # Standalone baseline: which candidates verify on the untouched
        # store? A fix applied later that is not in this set only works
        # in sequence and must say so (heal/rehearse must not disagree).
        standalone_ok = set()
        for fix in catalog["fixes"]:
            if fix["fix_class"] != "DEFECT_FIX":
                continue
            r = store.rehearse(work, catalog, fix["id"], now_unix, build_sha)
            if r["decision"] == "VERIFIED_NO_REGRESSION" and r["restored_journeys"]:
                standalone_ok.add(fix["id"])
        for _ in range(max_rounds):
            with store.open_store(work, read_only=True) as conn:
                rows, _ = store.gate_rows(conn, catalog, now_unix, build_sha)
            if store.summary(rows)["FAIL"] == 0:
                break
            ranked = []
            for fix in catalog["fixes"]:
                if fix["fix_class"] != "DEFECT_FIX" or fix["id"] in tried:
                    continue
                receipt = store.rehearse(work, catalog, fix["id"], now_unix, build_sha)
                if (receipt["decision"] == "VERIFIED_NO_REGRESSION"
                        and receipt["restored_journeys"]):
                    ranked.append((fix, receipt))
            if not ranked:
                break
            ranked.sort(key=lambda fr: (-len(fr[1]["restored_journeys"]),
                                        fr[0]["cost"], fr[0]["id"]))
            fix, receipt = ranked[0]
            tried.add(fix["id"])
            applied_receipt = store.rehearse(work, catalog, fix["id"],
                                             now_unix, build_sha, apply=True)
            if not applied_receipt["applied"]:
                break
            requires = None
            if fix["id"] not in standalone_ok and applied:
                # Name the prerequisite: the earlier applied edge that made
                # this fix's from-font reachable, else the previous fix.
                p = fix["payload"]
                prior = {f["id"]: f for f in catalog["fixes"]}
                requires = next(
                    (a["fix_id"] for a in applied
                     if prior[a["fix_id"]]["kind"] == "ADD_FALLBACK_EDGE"
                     and prior[a["fix_id"]]["payload"].get("to") == p.get("from")
                     and prior[a["fix_id"]]["payload"].get("target") == p.get("target")),
                    applied[-1]["fix_id"])
            catalog = oracle.apply_fix(catalog, fix)
            applied.append({"fix_id": fix["id"], "kind": fix["kind"],
                            "skeleton": bool(fix.get("skeleton")),
                            "requires": requires,
                            "restored_journeys": receipt["restored_journeys"],
                            "regressions": receipt["regressions"],
                            "decision": applied_receipt["decision"]})
        with store.open_store(work, read_only=True) as conn:
            after_rows, _ = store.gate_rows(conn, catalog, now_unix, build_sha)
        diff = patch_diff(before_catalog, catalog)
        if patch_out:
            Path(patch_out).write_text(diff, encoding="utf-8")
        report = {
            "before": before, "after": store.summary(after_rows),
            "applied": applied,
            "skeleton_candidates": [s["id"] for s in skeletons],
            "patch_diff": diff,
            "patch_file": str(patch_out) if patch_out else None,
            "remaining": [r for r in after_rows if r["effective_status"] != "PASS"],
            "healed_store": str(work) if out_db else None,
            "original_untouched": True,
        }
        report["pr_comment"] = pr_comment(report, before_rows)
        return report
    finally:
        if tmp:
            tmp.cleanup()


def pr_comment(report, before_rows):
    b, a = report["before"], report["after"]
    lines = ["## LipiGate heal report", "",
             "> **Original store NOT modified** — heal worked on a copy; "
             "nothing below is applied until a human lands it as a reviewed diff."]
    if a["UNKNOWN"]:
        lines.append(f"> **{a['UNKNOWN']} UNKNOWN remain: human decision required, "
                     "do not merge** — REVIEW is not PASS; UNKNOWN is a block, "
                     "not a warning.")
    if a["FAIL"]:
        lines.append(f"> **{a['FAIL']} FAIL remain: do not merge.**")
    lines += ["",
             f"Gate before: **{b['verdict']}** — {b['PASS']} PASS · {b['FAIL']} FAIL · "
             f"{b['WAIVED']} WAIVED · {b['UNKNOWN']} UNKNOWN",
             f"Gate after: **{a['verdict']}** — {a['PASS']} PASS · {a['FAIL']} FAIL · "
             f"{a['WAIVED']} WAIVED · {a['UNKNOWN']} UNKNOWN", ""]
    blocked = [r for r in before_rows if r["effective_status"] == "FAIL"]
    if blocked:
        lines += ["### Blocked journeys (before)", ""]
        lines += [f"- `{r['journey_id']}` — {r['locale']} · {r['category']} · "
                  f"`{r['reason_code']}`" for r in blocked] + [""]
    if report["applied"]:
        lines += ["### Verified fixes applied (each rehearsed, zero regressions)", ""]
        lines += [f"{i}. `{f['fix_id']}` ({f['kind']}) — restores "
                  f"{', '.join(f['restored_journeys'])}"
                  + (f" — requires {f['requires']} first "
                     f"(verified in sequence, not standalone)"
                     if f.get("requires") else "")
                  for i, f in enumerate(report["applied"], 1)] + [""]
    if report.get("patch_diff", "").strip():
        lines += ["### Patch (variant diff; `TODO_TRANSLATE` = human must translate)",
                  "", "```diff", report["patch_diff"].rstrip(), "```", ""]
    if report["remaining"]:
        lines += ["### Still needs a human", ""]
        lines += [f"- `{r['journey_id']}` — {r['effective_status']} · "
                  f"`{r['reason_code']}`" for r in report["remaining"]] + [""]
    lines.append("_PASS = CLDR plural + target cmap chain; visual layout stays "
                 "UNKNOWN. Rehearsals ran in Relate transactions with an "
                 "independent oracle check; the original store was not modified._")
    return "\n".join(lines) + "\n"
