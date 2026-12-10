#!/usr/bin/env python3
"""Build docs/demo/: LIVE Relate-WASM demo for GitHub Pages + snapshot fallback.

Exports the real store (data/lipigate.rl) as seed Cypher, vendors
@relate/relate-wasm 1.6.0 (Apache-2.0) if available, and embeds:
seed script, gate/waiver Cypher, fix mutation Cypher, playground presets,
and precomputed snapshot contexts (used only if WASM cannot load, e.g.
file://). Font.codepoints are trimmed to codepoints referenced by
variants/fixes (full cmaps stay in the committed .rl; cmap_count keeps
the true count) so the seed stays small.

Refresh the vendored WASM:  npm install @relate/relate-wasm@1.6.0
then RELATE_WASM_DIR=node_modules/@relate/relate-wasm make static-demo
"""
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lipigate import store  # noqa: E402
from lipigate.probes import load_catalog, required_codepoints  # noqa: E402

ALT_BUILD = "rel-2026.12.10+9be11d0"
OFFSETS = [0, 3600]
VENDOR_FILES = ["relate.js", "relate_bg.wasm", "trap.js", "envelope.js",
                "snippets/relate-wasm-790feba5c64d2149/js/opfs.js"]


def _lit(value):
    return json.dumps(value, ensure_ascii=False)


def _props(props):
    return "{" + ", ".join(f"{k}: {_lit(v)}" for k, v in sorted(props.items())) + "}"


def _key(labels, props):
    if "id" in props:
        return f"{{id: {_lit(props['id'])}}}"
    if "name" in props:
        return f"{{name: {_lit(props['name'])}}}"
    return f"{{cp: {props['cp']}}}"


def seed_cypher(db, catalog):
    referenced = set()
    with store.open_store(db, read_only=True) as conn:
        nodes, _ = store._rows(
            conn, "MATCH (n) RETURN labels(n) AS labels, properties(n) AS p")
        rels, _ = store._rows(
            conn, "MATCH (a)-[e]->(b) RETURN labels(a) AS la, properties(a) AS pa, "
                  "type(e) AS t, properties(e) AS pe, labels(b) AS lb, properties(b) AS pb")
    for n in nodes:
        if n["labels"] == ["MessageVariant"]:
            referenced.update(n["p"].get("codepoints", []))
    for fix in catalog["fixes"]:
        if fix["kind"] == "ADD_VARIANT":
            referenced.update(required_codepoints(fix["payload"]["text"]))
    lines = ["// Seed exported from data/lipigate.rl by scripts/build_static_demo.py.",
             "// Font.codepoints trimmed to variant/fix-referenced codepoints;",
             "// cmap_count is the true full-cmap count from the committed store."]
    for stmt in (ROOT / "queries/schema.cypher").read_text().split(";"):
        if stmt.strip():
            lines.append(stmt.strip() + ";")
    for n in sorted(nodes, key=lambda n: (n["labels"], str(n["p"].get("id", n["p"].get("name", n["p"].get("cp")))))):
        props = dict(n["p"])
        if n["labels"] == ["Font"]:
            props["codepoints"] = [c for c in props["codepoints"] if c in referenced]
        lines.append(f"CREATE (:{n['labels'][0]} {_props(props)});")
    for r in rels:
        lines.append(
            f"MATCH (a:{r['la'][0]} {_key(r['la'], r['pa'])}), "
            f"(b:{r['lb'][0]} {_key(r['lb'], r['pb'])}) "
            f"CREATE (a)-[:{r['t']} {_props(r['pe'])}]->(b);")
    return "\n".join(lines) + "\n"


def snapshot(db, catalog):
    rel = catalog["release"]
    contexts = {}
    for offset in OFFSETS:
        for build in (rel["build_sha"], ALT_BUILD):
            now = rel["now_unix"] + offset
            with store.open_store(db, read_only=True) as conn:
                rows, ms = store.gate_rows(conn, catalog, now, build)
                waivers = store.waivers(conn, catalog, now, build)
                explains = {}
                for j in catalog["journeys"]:
                    out = store.explain(conn, catalog, j["id"], now, build)
                    out.pop("elapsed_ms", None)
                    explains[j["id"]] = out
            fixes = []
            for fix in catalog["fixes"]:
                if fix["fix_class"] != "DEFECT_FIX":
                    continue
                receipt = store.rehearse(db, catalog, fix["id"], now, build)
                fixes.append({"fix_id": fix["id"], "kind": fix["kind"],
                              "cost": fix["cost"], "receipt": receipt})
            fixes.sort(key=lambda f: (bool(f["receipt"]["regressions"]),
                                      -len(f["receipt"]["restored_journeys"]),
                                      f["cost"], f["fix_id"]))
            with store.open_store(db, read_only=True) as conn:
                impact = store.impact(conn, catalog, now, build)
            contexts[f"{offset}|{build}"] = {
                "now_unix": now, "build_sha": build, "elapsed_ms": round(ms, 2),
                "summary": store.summary(rows), "rows": rows, "waivers": waivers,
                "explains": explains, "fixes": fixes, "impact": impact}
    return contexts


def vendor_wasm(out_dir):
    dest = out_dir / "vendor" / "relate-wasm"
    candidates = [os.environ.get("RELATE_WASM_DIR"),
                  str(ROOT / "node_modules/@relate/relate-wasm")]
    src = next((Path(c) for c in candidates if c and (Path(c) / "relate.js").exists()), None)
    if src:
        for rel in VENDOR_FILES:
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src / rel, target)
    present = all((dest / rel).exists() for rel in VENDOR_FILES)
    manifest = {"package": "@relate/relate-wasm", "version": "1.6.0",
                "license": "Apache-2.0", "present": present,
                "files": {rel: hashlib.sha256((dest / rel).read_bytes()).hexdigest()
                          for rel in VENDOR_FILES if (dest / rel).exists()}}
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "VENDOR.json").write_text(json.dumps(manifest, indent=2))
    return manifest


PRESETS = {
    "Blockers right now": (
        "MATCH (j:Journey)-[:NEEDS_CATEGORY]->(pc:PluralCategory) "
        "MATCH (j)-[:FOR_LOCALE]->(l:Locale) "
        "MATCH (f:Finding {status:'OPEN'})-[:ABOUT_JOURNEY]->(j) "
        "RETURN j.id AS journey, l.id AS locale, pc.name AS needed_category, "
        "f.reason_code AS reason ORDER BY journey"),
    "Waiver audit (live clock/build)": None,  # filled from queries/waiver_audit.cypher
    "Font fallback chains": (
        "MATCH (a:Font)-[e:FALLBACK_TO]->(b:Font) "
        "RETURN e.target_id AS target, a.id AS from_font, e.rank AS rank, "
        "b.id AS to_font, b.cmap_count AS full_cmap ORDER BY target, rank"),
    "Graph shape": (
        "MATCH (n) RETURN labels(n) AS labels, count(*) AS nodes ORDER BY nodes DESC"),
}


def build(out_dir=None, db=None, catalog=None):
    out_dir = Path(out_dir or ROOT / "docs" / "demo")
    out_dir.mkdir(parents=True, exist_ok=True)
    db = db or store.DB
    catalog = catalog or load_catalog()
    rel = catalog["release"]
    seed = seed_cypher(db, catalog)
    (out_dir / "seed.cypher").write_text(seed, encoding="utf-8")
    cypher = {name: store._query(f"{name}.cypher")  # templates MAX_FALLBACK_HOPS
              for name in ("gate_journeys", "waiver_audit")}
    cypher["impact"] = store.impact_queries()
    presets = {k: (v or cypher["waiver_audit"]) for k, v in PRESETS.items()}
    presets["Impact: font blast radius"] = cypher["impact"]["font_blast_radius"]
    presets["Impact: shared-root clusters"] = cypher["impact"]["shared_roots"]
    presets["Impact: waiver flips"] = cypher["impact"]["waiver_flips"]
    fixes = []
    for fix in catalog["fixes"]:
        if fix["fix_class"] != "DEFECT_FIX":
            continue
        mutation, params = store._mutation(fix)
        fixes.append({"fix_id": fix["id"], "kind": fix["kind"], "cost": fix["cost"],
                      "mutation": mutation, "params": params})
    payload = {"release": rel, "alt_build": ALT_BUILD, "seed": seed,
               "cypher": cypher, "presets": presets, "fixes": fixes,
               "contexts": snapshot(db, catalog),
               "note": "Live WASM demo seeded from data/lipigate.rl; contexts are "
                       "the static fallback if WASM cannot load."}
    payload_json = json.dumps(payload, ensure_ascii=False)
    (out_dir / "snapshot.json").write_text(payload_json, encoding="utf-8")
    vendor = vendor_wasm(out_dir)
    live_html = (ROOT / "src/lipigate/web/index.html").read_text(encoding="utf-8")
    css = re.search(r"<style>(.*?)</style>", live_html, re.S).group(1)
    template = (ROOT / "scripts/demo_template.html").read_text(encoding="utf-8")
    html = (template.replace("__CSS__", css)
            .replace("__BUILD__", rel["build_sha"]).replace("__ALT__", ALT_BUILD)
            .replace("__PAYLOAD__", payload_json.replace("</script", "<\\/script")))
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    return {"out_dir": str(out_dir), "contexts": len(payload["contexts"]),
            "journeys_per_context": len(catalog["journeys"]),
            "index_bytes": len(html.encode()), "payload_bytes": len(payload_json.encode()),
            "seed_bytes": len(seed.encode()), "wasm_vendored": vendor["present"]}


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
