"""Independent pure-Python reference gate over canonical JSON + probe facts.

Never reads Cypher output. Tests assert Cypher rows == oracle rows.
Total: missing screen/font/key/target yields UNKNOWN, never KeyError.
"""
import copy

from .probes import (CATEGORIES, MAX_FALLBACK_HOPS, _branches,
                     is_plural_pattern, parse_variants, plural_category,
                     required_codepoints)


def _variant_map(catalog):
    out = {}
    for key in catalog["keys"]:
        for locale, pattern in key["variants"].items():
            for cat, text, status in parse_variants(pattern):
                out[(key["id"], locale, cat)] = {
                    "text": text, "parse_status": status,
                    "codepoints": required_codepoints(text) if status == "OK" else []}
    return out


def _chain(catalog, target_id, primary):
    """[(font_id, hop)] reachable from primary, BFS, capped at MAX_FALLBACK_HOPS."""
    target = next((t for t in catalog["targets"] if t["id"] == target_id), None)
    if target is None or not primary:
        return []
    edges = {}
    for a, b, rank in target["chain"]:
        edges.setdefault(a, []).append((rank, b))
    order, seen, frontier = [(primary, 0)], {primary}, [primary]
    for hop in range(1, MAX_FALLBACK_HOPS + 1):
        nxt = []
        for node in frontier:
            for _, b in sorted(edges.get(node, [])):
                if b not in seen:
                    seen.add(b); order.append((b, hop)); nxt.append(b)
        if not nxt:
            break
        frontier = nxt
    return order


def gate(catalog, font_facts, now_unix=None, build_sha=None, revoked=frozenset(), ablation=None):
    now = catalog["release"]["now_unix"] if now_unix is None else now_unix
    build = catalog["release"]["build_sha"] if build_sha is None else build_sha
    variants = _variant_map(catalog)
    screens = {s["id"]: s for s in catalog["screens"]}
    keys = {k["id"]: k for k in catalog["keys"]}
    targets = {t["id"]: t for t in catalog["targets"]}
    rows = []
    for j in catalog["journeys"]:
        key = keys.get(j["key"])
        pattern = key["variants"].get(j["locale"], "") if key else ""
        try:
            category = ("simple" if not is_plural_pattern(pattern)
                        else plural_category(j["locale"], j["sample"]))
        except Exception:
            category = "simple"
        v = variants.get((j["key"], j["locale"], category))
        if v is None and ablation == "no_plural":
            v = next((val for (k2, l2, _), val in variants.items()
                      if k2 == j["key"] and l2 == j["locale"]), None)
        screen = screens.get(key["screen"]) if key else None
        primary = screen.get("primary_font") if screen else None
        chain = ([(primary, 0)] if primary else []) if ablation == "no_fallback" \
            else _chain(catalog, j["target"], primary)
        uncovered, cover_hops = [], None
        if v and v["parse_status"] == "OK" and v["codepoints"] is not None:
            hops = []
            for cp in v["codepoints"]:
                hit = next((hop for fid, hop in chain
                            if cp in set(font_facts.get(fid, {}).get("codepoints", []))), None)
                if hit is None:
                    uncovered.append(cp)
                else:
                    hops.append(hit)
            cover_hops = max(hops) if hops else None  # Cypher max() parity
        target = targets.get(j["target"])
        if key is None or target is None:
            raw, reason = "UNKNOWN", "CATALOG_INCOMPLETE"
        elif v is None:
            raw, reason = "FAIL", "PLURAL_VARIANT_MISSING"
        elif v["parse_status"] != "OK":
            raw, reason = "UNKNOWN", "ICU_UNSUPPORTED"
        elif v["codepoints"] is None:
            raw, reason = "UNKNOWN", "CODEPOINTS_MISSING"
        elif not chain:
            raw, reason = "UNKNOWN", "FONT_CHAIN_MISSING"
        elif uncovered and target["profiled"]:
            raw, reason = "FAIL", "GLYPH_CHAIN_GAP"
        elif uncovered:
            raw, reason = "UNKNOWN", "UNPROFILED_FONT"
        else:
            raw, reason = "PASS", ("NONE_FALLBACK" if cover_hops else "NONE_PRIMARY_OR_EMPTY")
        finding = f"find:{j['id']}:{reason}"
        waivers = [w["id"] for w in catalog["waivers"]
                   if w["finding"] == finding and not w["revoked"] and w["id"] not in revoked
                   and (ablation == "static_waivers"
                        or (w["build_sha"] == build and w["expires_at_unix"] > now))]
        if ablation == "no_unknown" and raw == "UNKNOWN":
            raw = "PASS"
        rows.append({"journey_id": j["id"], "locale": j["locale"], "category": category,
                     "target": j["target"],
                     "variant_id": f"v:{j['key']}:{j['locale']}:{category}" if v else None,
                     "cover_hops": cover_hops,
                     "uncovered_cps": sorted(uncovered), "raw_status": raw,
                     "reason_code": reason, "waiver_ids": sorted(waivers),
                     "effective_status": "WAIVED" if raw == "FAIL" and waivers else raw})
    return sorted(rows, key=lambda r: r["journey_id"])


def apply_fix(catalog, fix):
    """Catalog copy with a fix applied, for oracle re-checks in rehearsal.

    Replace-on-match for ADD_VARIANT (mirrors the Cypher SET); missing
    entities are a no-op, mirroring a MATCH that binds nothing.
    """
    cat, p = copy.deepcopy(catalog), fix["payload"]
    if fix["kind"] == "ADD_VARIANT":
        key = next((k for k in cat["keys"] if k["id"] == p["key"]), None)
        if key is None:
            return cat
        cur = key["variants"].get(p["locale"], "")
        if is_plural_pattern(cur):
            branches = _branches(cur) or {}
            branches[p["category"]] = p["text"]  # replace existing branch
            key["variants"][p["locale"]] = "{count, plural, " + " ".join(
                f"{c} {{{branches[c]}}}" for c in CATEGORIES if c in branches) + "}"
        elif p["category"] == "simple":
            key["variants"][p["locale"]] = p["text"]
        else:
            key["variants"][p["locale"]] = "{count, plural, " + f"{p['category']} {{{p['text']}}}}}"
    elif fix["kind"] == "ADD_FALLBACK_EDGE":
        t = next((t for t in cat["targets"] if t["id"] == p["target"]), None)
        if t is not None and [p["from"], p["to"], p["rank"]] not in t["chain"]:
            t["chain"] = [e for e in t["chain"] if e[:2] != [p["from"], p["to"]]]
            t["chain"].append([p["from"], p["to"], p["rank"]])
    elif fix["kind"] == "SET_PRIMARY_FONT":
        s = next((s for s in cat["screens"] if s["id"] == p["screen"]), None)
        if s is not None and any(f["id"] == p["font"] for f in cat["fonts"]):
            s["primary_font"] = p["font"]
    elif fix["kind"] == "EXTEND_WAIVER":
        w = next((w for w in cat["waivers"] if w["id"] == p["waiver"]), None)
        if w is not None:
            w["expires_at_unix"] = p["expires_at_unix"]
    elif fix["kind"] == "REVOKE_WAIVER":
        w = next((w for w in cat["waivers"] if w["id"] == p["waiver"]), None)
        if w is not None:
            w["revoked"] = True
    return cat
