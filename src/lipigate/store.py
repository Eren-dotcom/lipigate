"""Relate single-file store: seed, Cypher gate, findings, rehearsal."""
import hashlib, json, threading, time, unicodedata
from contextlib import contextmanager
from pathlib import Path

import relate

from . import oracle
from .probes import (MAX_FALLBACK_HOPS, ROOT, catalog_categories,
                     cldr_version, is_plural_pattern, load_catalog,
                     parse_variants, plural_category, probe_fonts,
                     required_codepoints)
from .testfonts import ensure_test_fonts

_LOCK = threading.RLock()
DB = ROOT / "data/lipigate.rl"


def _query(name):
    return (ROOT / "queries" / name).read_text(encoding="utf-8").replace(
        "__MAX_FALLBACK_HOPS__", str(MAX_FALLBACK_HOPS))


@contextmanager
def open_store(path=DB, read_only=False):
    # Short-lived handles only: an open .rl writer blocks even same-process
    # read-only opens, and connections are thread-bound.
    with _LOCK:
        conn = relate.connect(str(path), read_only=read_only)
        try:
            yield conn
        finally:
            conn.close()


def _rows(conn, cypher, params=None):
    cur = conn.execute(cypher, params or {})
    rows = [r.to_dict() for r in cur]
    return rows, cur.consume().elapsed_ms


def counts(conn):
    n, _ = _rows(conn, "MATCH (n) RETURN count(n) AS c")
    r, _ = _rows(conn, "MATCH ()-[e]->() RETURN count(e) AS c")
    return n[0]["c"], r[0]["c"]


def seed(path=DB, catalog=None, root=ROOT):
    catalog = catalog or load_catalog(root / "data/catalog.json")
    ensure_test_fonts(root)
    facts = probe_fonts(catalog, root)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if Path(path).exists():
        Path(path).unlink()
    rel = catalog["release"]
    with open_store(path) as conn:
        for stmt in _query("schema.cypher").split(";"):
            if stmt.strip():
                conn.execute(stmt)
        conn.execute("CREATE (:Release {id:$id, build_sha:$b, now_unix:$n})",
                     {"id": rel["id"], "b": rel["build_sha"], "n": rel["now_unix"]})
        for loc in catalog["locales"]:
            conn.execute("CREATE (:Locale {id:$id, script:$s, dir:$d, cldr_version:$c, all_categories:$a})",
                         {"id": loc["id"], "s": loc["script"], "d": loc["dir"],
                          "c": cldr_version(), "a": catalog_categories(loc["id"])})
        for cat in ["zero", "one", "two", "few", "many", "other", "simple"]:
            conn.execute("CREATE (:PluralCategory {name:$n})", {"n": cat})
        for f in catalog["fonts"]:
            fact = facts[f["id"]]
            conn.execute("CREATE (:Font {id:$id, family:$fam, file:$file, sha256:$sha, "
                         "bytes:$bytes, cmap_count:$cc, codepoints:$cps, synthetic:$syn})",
                         {"id": f["id"], "fam": f["family"], "file": f["file"] or "",
                          "sha": fact["sha256"], "bytes": fact["bytes"],
                          "cc": len(fact["codepoints"]), "cps": fact["codepoints"],
                          "syn": f["synthetic"]})
        for t in catalog["targets"]:
            conn.execute("CREATE (:RuntimeTarget {id:$id, profiled:$p})",
                         {"id": t["id"], "p": t["profiled"]})
            for a, b, rank in t["chain"]:
                conn.execute("MATCH (a:Font {id:$a}), (b:Font {id:$b}) "
                             "CREATE (a)-[:FALLBACK_TO {target_id:$t, rank:$r}]->(b)",
                             {"a": a, "b": b, "t": t["id"], "r": rank})
        for s in catalog["screens"]:
            conn.execute("CREATE (:Screen {id:$id})", {"id": s["id"]})
            conn.execute("MATCH (s:Screen {id:$s}), (f:Font {id:$f}) "
                         "CREATE (s)-[:PRIMARY_FONT {rank:0}]->(f)",
                         {"s": s["id"], "f": s["primary_font"]})
        for key in catalog["keys"]:
            conn.execute("CREATE (:MessageKey {id:$id})", {"id": key["id"]})
            conn.execute("MATCH (s:Screen {id:$s}), (k:MessageKey {id:$k}) "
                         "CREATE (s)-[:USES_KEY]->(k)", {"s": key["screen"], "k": key["id"]})
            for locale, pattern in key["variants"].items():
                for cat, text, status in parse_variants(pattern):
                    vid = f"v:{key['id']}:{locale}:{cat}"
                    conn.execute(
                        "MATCH (k:MessageKey {id:$k}), (l:Locale {id:$l}) "
                        "CREATE (v:MessageVariant {id:$id, category:$cat, text:$text, "
                        "parse_status:$st, codepoints:$cps}) "
                        "CREATE (k)-[:HAS_VARIANT]->(v) CREATE (v)-[:FOR_LOCALE]->(l)",
                        {"k": key["id"], "l": locale, "id": vid, "cat": cat, "text": text,
                         "st": status,
                         "cps": required_codepoints(text) if status == "OK" else []})
        keys = {k["id"]: k for k in catalog["keys"]}
        for j in catalog["journeys"]:
            key = keys[j["key"]]
            pattern = key["variants"].get(j["locale"], "")
            category = "simple" if not is_plural_pattern(pattern) else plural_category(j["locale"], j["sample"])
            conn.execute("MERGE (:SampleInput {id:$id, lexeme:$lex})",
                         {"id": f"s:{j['sample']}", "lex": j["sample"]})
            conn.execute(
                "MATCH (r:Release {id:$r}), (s:Screen {id:$s}), (k:MessageKey {id:$k}), "
                "(l:Locale {id:$l}), (pc:PluralCategory {name:$cat}), "
                "(t:RuntimeTarget {id:$t}), (si:SampleInput {id:$si}) "
                "CREATE (j:Journey {id:$id, sample_lexeme:$lex}) "
                "CREATE (r)-[:INCLUDES]->(j) CREATE (j)-[:ON_SCREEN]->(s) "
                "CREATE (j)-[:USES_KEY]->(k) CREATE (j)-[:FOR_LOCALE]->(l) "
                "CREATE (j)-[:NEEDS_CATEGORY]->(pc) CREATE (j)-[:ON_TARGET]->(t) "
                "CREATE (j)-[:WITH_SAMPLE]->(si)",
                {"r": rel["id"], "s": key["screen"], "k": j["key"], "l": j["locale"],
                 "cat": category, "t": j["target"], "si": f"s:{j['sample']}",
                 "id": j["id"], "lex": j["sample"]})
        for fix in catalog["fixes"]:
            conn.execute("CREATE (:Fix {id:$id, kind:$kind, fix_class:$fc, cost:$cost, payload_json:$p})",
                         {"id": fix["id"], "kind": fix["kind"], "fc": fix["fix_class"],
                          "cost": fix["cost"], "p": json.dumps(fix["payload"], ensure_ascii=False)})
        _sync_findings(conn, catalog)
        for w in catalog["waivers"]:
            conn.execute("MATCH (f:Finding {id:$fid}) "
                         "CREATE (w:Waiver {id:$id, build_sha:$b, expires_at_unix:$e, "
                         "revoked:$rev, reason:$reason}) CREATE (w)-[:WAIVES]->(f)",
                         {"fid": w["finding"], "id": w["id"], "b": w["build_sha"],
                          "e": w["expires_at_unix"], "rev": w["revoked"], "reason": w["reason"]})
        n, r = counts(conn)
    return {"nodes": n, "relationships": r, "path": str(path)}


def _release_defaults(conn, catalog):
    """Waiver clock/build defaults come from the Release node in the store
    (the inspectable artifact), falling back to the catalog only if absent."""
    rel = catalog["release"]
    rows, _ = _rows(conn, "MATCH (r:Release {id:$id}) "
                          "RETURN r.now_unix AS n, r.build_sha AS b", {"id": rel["id"]})
    if rows and rows[0]["n"] is not None and rows[0]["b"] is not None:
        return rows[0]["n"], rows[0]["b"]
    return rel["now_unix"], rel["build_sha"]


def _ctx(conn, catalog, now_unix, build_sha):
    if now_unix is None or build_sha is None:
        dn, db = _release_defaults(conn, catalog)
        now_unix = dn if now_unix is None else now_unix
        build_sha = db if build_sha is None else build_sha
    return now_unix, build_sha


GATE_BATCH = 500  # journeys per Cypher run: one giant run hits Relate's
# 256 MB single-value limit around ~10k journeys (scale proof, 2026-12-10)


def gate_rows(conn, catalog, now_unix=None, build_sha=None):
    now_unix, build_sha = _ctx(conn, catalog, now_unix, build_sha)
    ids = [j["id"] for j in catalog.get("journeys", [])]
    batches = [ids[i:i + GATE_BATCH] for i in range(0, len(ids), GATE_BATCH)] or [None]
    rows, ms = [], 0.0
    for batch in batches:
        got, took = _rows(conn, _query("gate_journeys.cypher"),
                          {"release": catalog["release"]["id"],
                           "now_unix": now_unix, "build_sha": build_sha,
                           "journey_ids": batch})
        rows += got
        ms += took
    rows.sort(key=lambda r: r["journey_id"])
    for row in rows:
        row["uncovered_cps"] = sorted(row["uncovered_cps"])
        row["waiver_ids"] = sorted(row["waiver_ids"])
    return rows, ms


def _sync_findings(conn, catalog):
    """Findings are a view of the current gate: stable Finding per
    (journey, reason); non-live findings resolve and stale UNCOVERED_CP
    edges are pruned, so the graph never shows yesterday's blockers."""
    rows, _ = gate_rows(conn, catalog)
    live = set()
    for row in rows:
        fid = f"find:{row['journey_id']}:{row['reason_code']}"
        if row["raw_status"] == "FAIL":
            live.add(fid)
            conn.execute(
                "MATCH (j:Journey {id:$jid}) "
                "MERGE (f:Finding {id:$fid}) "
                "ON CREATE SET f.reason_code=$reason, f.severity='BLOCKER' "
                "SET f.status='OPEN' MERGE (f)-[:ABOUT_JOURNEY]->(j)",
                {"jid": row["journey_id"], "fid": fid, "reason": row["reason_code"]})
            conn.execute(
                "MATCH (f:Finding {id:$fid})-[e:UNCOVERED_CP]->(c:Codepoint) "
                "WHERE NOT c.cp IN $cps DELETE e",
                {"fid": fid, "cps": row["uncovered_cps"]})
            for cp in row["uncovered_cps"]:
                conn.execute(
                    "MATCH (f:Finding {id:$fid}) MERGE (c:Codepoint {cp:$cp}) "
                    "SET c.hex=$hex, c.char=$char, c.unicode_name=$name "
                    "MERGE (f)-[:UNCOVERED_CP]->(c)",
                    {"fid": fid, "cp": cp, "hex": f"U+{cp:04X}", "char": chr(cp),
                     "name": unicodedata.name(chr(cp), "UNKNOWN")})
    existing, _ = _rows(conn, "MATCH (f:Finding) RETURN f.id AS id")
    for f in existing:
        if f["id"] not in live:
            conn.execute("MATCH (f:Finding {id:$fid}) SET f.status='RESOLVED'",
                         {"fid": f["id"]})


def summary(rows):
    out = {"PASS": 0, "FAIL": 0, "WAIVED": 0, "UNKNOWN": 0}
    for r in rows:
        out[r["effective_status"]] += 1
    out["verdict"] = "BLOCKED" if out["FAIL"] else ("REVIEW" if out["UNKNOWN"] or out["WAIVED"] else "CLEAR")
    return out


def waivers(conn, catalog, now_unix=None, build_sha=None):
    now_unix, build_sha = _ctx(conn, catalog, now_unix, build_sha)
    rows, _ = _rows(conn, _query("waiver_audit.cypher"),
                    {"now_unix": now_unix, "build_sha": build_sha,
                     "warn_window": 7200})
    return rows


def impact_queries():
    """Split queries/impact.cypher on its `-- @query <name>` markers.

    The same query text is embedded in the WASM demo payload, so the
    browser and Python run byte-identical Cypher."""
    text = _query("impact.cypher")
    queries, name, buf = {}, None, []
    for line in text.splitlines():
        if line.startswith("// @query "):
            if name:
                queries[name] = "\n".join(buf).strip()
            name, buf = line.split()[-1], []
        elif name:
            buf.append(line)
    if name:
        queries[name] = "\n".join(buf).strip()
    return queries


def _flat_sorted(lists):
    return sorted({x for lst in lists for x in lst})


def impact(conn, catalog, now_unix=None, build_sha=None, font_id=None):
    """Why a graph, in three traversals: font blast radius (sole-coverer
    journeys that break if a font drops), shared-root failure clusters,
    and waiver lineage (verdicts that flip on expiry/revocation)."""
    now_unix, build_sha = _ctx(conn, catalog, now_unix, build_sha)
    queries = impact_queries()
    blast, _ = _rows(conn, queries["font_blast_radius"])
    for row in blast:
        row["sole_covered_cps"] = _flat_sorted(row.pop("sole_cp_lists"))
        for key in ("depends_journey_ids", "breaks_journey_ids",
                    "breaks_screens", "breaks_locales", "breaks_targets"):
            row[key] = sorted(row[key])
        row["depends_count"] = len(row["depends_journey_ids"])
        row["breaks_count"] = len(row["breaks_journey_ids"])
    if font_id:
        blast = [r for r in blast if r["font_id"] == font_id]
    roots, _ = _rows(conn, queries["shared_roots"])
    for row in roots:
        row["uncovered_hex"] = _flat_sorted(row.pop("uncovered_hex_lists"))
        for key in ("journey_ids", "screens", "locales", "targets", "keys"):
            row[key] = sorted(row[key])
        row["journey_count"] = len(row["journey_ids"])
    flips, _ = _rows(conn, queries["waiver_flips"],
                     {"now_unix": now_unix, "build_sha": build_sha})
    return {"font_blast_radius": blast, "shared_roots": roots,
            "waiver_flips": flips, "now_unix": now_unix,
            "build_sha": build_sha}


def explain(conn, catalog, journey_id, now_unix=None, build_sha=None):
    rows, ms = gate_rows(conn, catalog, now_unix, build_sha)
    row = next((r for r in rows if r["journey_id"] == journey_id), None)
    if row is None:
        return None
    path_rows, _ = _rows(conn,
        "MATCH p=(j:Journey {id:$id})-[:ON_SCREEN]->(s:Screen) "
        "MATCH (j)-[:USES_KEY]->(k:MessageKey) "
        "MATCH (j)-[:FOR_LOCALE]->(l:Locale) MATCH (j)-[:NEEDS_CATEGORY]->(pc:PluralCategory) "
        "MATCH (j)-[:ON_TARGET]->(t:RuntimeTarget) "
        "OPTIONAL MATCH pv=(k)-[:HAS_VARIANT]->(v:MessageVariant {category:pc.name})-[:FOR_LOCALE]->(l) "
        "OPTIONAL MATCH (s)-[:PRIMARY_FONT]->(f0:Font) "
        "RETURN p, pv, j.sample_lexeme AS sample, k.id AS key, s.id AS screen, "
        "v.text AS variant_text, f0.id AS primary_font",
        {"id": journey_id})
    chain, _ = _rows(conn,
        "MATCH (j:Journey {id:$id})-[:ON_SCREEN]->(s:Screen)-[:PRIMARY_FONT]->(f0:Font) "
        "MATCH (j)-[:ON_TARGET]->(t:RuntimeTarget) "
        f"MATCH chain=(f0)-[:FALLBACK_TO*0..{MAX_FALLBACK_HOPS}]->(fc:Font) "
        "WHERE all(e IN relationships(chain) WHERE e.target_id=t.id) "
        "RETURN fc.id AS font, length(chain) AS hop ORDER BY hop",
        {"id": journey_id})
    seen, fonts = set(), []
    for c in chain:
        if c["font"] not in seen:
            seen.add(c["font"]); fonts.append(c)
    return {**row, "sample": path_rows[0]["sample"], "key": path_rows[0]["key"],
            "screen": path_rows[0]["screen"], "variant_text": path_rows[0]["variant_text"],
            "font_chain": fonts, "elapsed_ms": round(ms, 3),
            "uncovered": [{"cp": cp, "hex": f"U+{cp:04X}", "char": chr(cp),
                           "name": unicodedata.name(chr(cp), "UNKNOWN")}
                          for cp in row["uncovered_cps"]]}


def _mutation(fix):
    p = fix["payload"]
    if fix["kind"] == "ADD_VARIANT":
        return ("MATCH (k:MessageKey {id:$k}), (l:Locale {id:$l}) "
                "MERGE (v:MessageVariant {id:$id}) "
                "SET v.category=$cat, v.text=$text, v.parse_status='OK', v.codepoints=$cps "
                "MERGE (k)-[:HAS_VARIANT]->(v) MERGE (v)-[:FOR_LOCALE]->(l)",
                {"k": p["key"], "l": p["locale"], "id": f"v:{p['key']}:{p['locale']}:{p['category']}",
                 "cat": p["category"], "text": p["text"], "cps": required_codepoints(p["text"])})
    if fix["kind"] == "ADD_FALLBACK_EDGE":
        return ("MATCH (a:Font {id:$a}), (b:Font {id:$b}) "
                "MERGE (a)-[r:FALLBACK_TO {target_id:$t}]->(b) SET r.rank=$rank",
                {"a": p["from"], "b": p["to"], "t": p["target"], "rank": p["rank"]})
    if fix["kind"] == "SET_PRIMARY_FONT":
        # Bind screen AND font before deleting: a bad font id is a no-op,
        # never a screen left with no primary font.
        return ("MATCH (s:Screen {id:$s}), (f:Font {id:$f}) "
                "OPTIONAL MATCH (s)-[r:PRIMARY_FONT]->(:Font) DELETE r "
                "WITH s, f CREATE (s)-[:PRIMARY_FONT {rank:0}]->(f)",
                {"s": p["screen"], "f": p["font"]})
    if fix["kind"] == "EXTEND_WAIVER":
        return ("MATCH (w:Waiver {id:$id}) SET w.expires_at_unix=$e",
                {"id": p["waiver"], "e": p["expires_at_unix"]})
    if fix["kind"] == "REVOKE_WAIVER":
        return ("MATCH (w:Waiver {id:$id}) SET w.revoked=true", {"id": p["waiver"]})
    raise ValueError(fix["kind"])


STATUS_RANK = {"PASS": 0, "WAIVED": 1, "UNKNOWN": 2, "FAIL": 3}


def _no_effect_hint(catalog, fix):
    """Explain a no-effect ADD_FALLBACK_EDGE whose from-font no chain reaches.

    Such an edge is not wrong, it is order-dependent: it only bites after a
    prerequisite edge makes the from-font reachable on that target."""
    if fix["kind"] != "ADD_FALLBACK_EDGE":
        return None
    p = fix["payload"]
    target = next((t for t in catalog["targets"] if t["id"] == p["target"]), None)
    if target is None:
        return None
    reachable = {s["primary_font"] for s in catalog["screens"]}
    frontier = list(reachable)
    while frontier:
        cur = frontier.pop()
        for a, b, _rank in target["chain"]:
            if a == cur and b not in reachable:
                reachable.add(b); frontier.append(b)
    if p["from"] in reachable:
        return None
    prereq = next((f for f in catalog["fixes"]
                   if f["kind"] == "ADD_FALLBACK_EDGE" and f["id"] != fix["id"]
                   and f["payload"]["target"] == p["target"]
                   and f["payload"]["to"] == p["from"]), None)
    hint = (f"from-font '{p['from']}' is unreachable on target '{p['target']}' "
            f"(no screen primary or fallback chain reaches it), so edge "
            f"{p['from']} -> {p['to']} changes nothing standalone")
    if prereq:
        pp = prereq["payload"]
        hint += (f"; apply {prereq['id']} first (adds {pp['from']} -> {pp['to']}), "
                 f"then rehearse {fix['id']} again "
                 f"(verified in sequence, not standalone)")
    else:
        hint += (f"; add a fallback edge into '{p['from']}' on '{p['target']}' "
                 f"first, then rehearse {fix['id']} again")
    return hint


def rehearse(path, catalog, fix_id, now_unix=None, build_sha=None, apply=False):
    fix = next(f for f in catalog["fixes"] if f["id"] == fix_id)
    facts = probe_fonts(catalog)
    start = time.perf_counter()
    with open_store(path) as conn:
        now_unix, build_sha = _ctx(conn, catalog, now_unix, build_sha)
        conn.autocommit = False
        try:
            # Baseline re-read inside the transaction.
            before, _ = gate_rows(conn, catalog, now_unix, build_sha)
            before_counts = counts(conn)
            cypher, params = _mutation(fix)
            cur = conn.execute(cypher, params)
            stats = dict(cur.stats)
            _sync_findings(conn, catalog)
            inside, _ = gate_rows(conn, catalog, now_unix, build_sha)
            oracle_rows = oracle.gate(oracle.apply_fix(catalog, fix), facts, now_unix, build_sha)
            oracle_match = _comparable(inside) == _comparable(oracle_rows)
            b = {r["journey_id"]: r for r in before}
            restored = sorted(r["journey_id"] for r in inside
                              if b[r["journey_id"]]["effective_status"] in ("FAIL", "WAIVED")
                              and r["effective_status"] == "PASS")
            # Any worsening counts, not only PASS -> worse.
            regressions = sorted(
                r["journey_id"] for r in inside
                if STATUS_RANK[r["effective_status"]]
                > STATUS_RANK[b[r["journey_id"]]["effective_status"]])
            no_effect = _comparable(inside) == _comparable(before)
            decision = ("REJECTED_REGRESSION" if regressions else
                        "ORACLE_MISMATCH" if not oracle_match else
                        "REJECTED_NO_EFFECT" if no_effect else
                        "VERIFIED_NO_REGRESSION")
            hint = _no_effect_hint(catalog, fix) if decision == "REJECTED_NO_EFFECT" else None
            receipt = {
                "receipt_id": "reh-" + hashlib.sha256(
                    f"{fix_id}:{before_counts}:{restored}".encode()).hexdigest()[:12],
                "fix_id": fix_id, "fix_class": fix["fix_class"],
                "before": summary(before), "inside_tx": summary(inside),
                "restored_journeys": restored, "regressions": regressions,
                "oracle_match": oracle_match, "decision": decision,
                "mutation_stats": {k: int(v) for k, v in stats.items() if isinstance(v, (int, float))},
                "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
                "rolled_back": True, "applied": False}
            if hint:
                receipt["hint"] = hint
            if apply and decision == "VERIFIED_NO_REGRESSION":
                conn.commit()
                receipt["applied"] = True
                receipt["rolled_back"] = False
            else:
                conn.rollback()
        except BaseException:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            conn.autocommit = True
        after, _ = gate_rows(conn, catalog, now_unix, build_sha)
        receipt["after_equals_before"] = (
            _comparable(after) == _comparable(before) and counts(conn) == before_counts
            if not receipt["applied"] else None)
        receipt["counts_before"] = before_counts
        receipt["counts_after"] = counts(conn)
    return receipt


def _comparable(rows):
    return sorted(
        (r["journey_id"], r["locale"], r["category"], r["target"],
         r["variant_id"], r["cover_hops"], r["raw_status"], r["reason_code"],
         tuple(r["uncovered_cps"]), tuple(r["waiver_ids"]), r["effective_status"])
        for r in rows)


def _canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def canonical_dump(path=DB):
    """Full-property dump: every node/rel property, canonically ordered, so
    parity checks catch property drift, not just id/type drift."""
    with open_store(path, read_only=True) as conn:
        nodes, _ = _rows(conn, "MATCH (n) RETURN labels(n) AS labels, properties(n) AS p")
        rels, _ = _rows(conn, "MATCH (a)-[e]->(b) RETURN labels(a) AS la, properties(a) AS pa, "
                              "type(e) AS t, properties(e) AS pe, "
                              "labels(b) AS lb, properties(b) AS pb")
    node_keys = sorted(_canon([n["labels"], n["p"]]) for n in nodes)
    rel_keys = sorted(_canon([r["la"], r["pa"], r["t"], r["pe"], r["lb"], r["pb"]])
                      for r in rels)
    return {"nodes": node_keys, "relationships": rel_keys}
