"""lipigate CLI: seed / gate / explain / waivers / rehearse / apply / demo / inspect / serve / check / mcp"""
import argparse, json, sys
from pathlib import Path

from .probes import ROOT, load_catalog
from . import store


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lipigate")
    ap.add_argument("--db", default=str(store.DB))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed")
    g = sub.add_parser("gate"); g.add_argument("--now-unix", type=int); g.add_argument("--build-sha")
    g.add_argument("--fail-on-unknown", action="store_true"); g.add_argument("--json", action="store_true")
    e = sub.add_parser("explain"); e.add_argument("journey"); e.add_argument("--now-unix", type=int)
    w = sub.add_parser("waivers"); w.add_argument("--now-unix", type=int); w.add_argument("--build-sha")
    r = sub.add_parser("rehearse"); r.add_argument("fix"); r.add_argument("--now-unix", type=int)
    a = sub.add_parser("apply"); a.add_argument("fix"); a.add_argument("--yes", action="store_true")
    sub.add_parser("demo"); sub.add_parser("inspect")
    im = sub.add_parser("impact", help="why a graph: font blast radius, "
                                       "shared-root clusters, waiver flips")
    im.add_argument("--font", help="only this font's blast radius")
    im.add_argument("--now-unix", type=int); im.add_argument("--build-sha")
    im.add_argument("--json", action="store_true")
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8765)
    c = sub.add_parser("check", help="gate a directory of {locale}.json catalogs")
    c.add_argument("directory"); c.add_argument("--target", default="android-inapp")
    c.add_argument("--json", action="store_true")
    c.add_argument("--fail-on-unknown", action="store_true")
    sub.add_parser("mcp", help="MCP stdio server for coding agents")
    h = sub.add_parser("heal", help="agent repair loop on a copy of the store")
    h.add_argument("--now-unix", type=int); h.add_argument("--build-sha")
    h.add_argument("--out-db", help="keep the healed store at this path")
    h.add_argument("--pr-comment", help="write PR-comment markdown here")
    h.add_argument("--patch", help="write healed variant patch diff here")
    h.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    catalog = load_catalog()
    db = Path(args.db)

    if args.cmd == "seed":
        _print(store.seed(db, catalog)); return 0
    if args.cmd == "serve":
        from .api import serve
        serve(db, catalog, args.port); return 0
    if args.cmd == "mcp":
        from .mcp import serve_stdio
        serve_stdio(db, catalog); return 0
    if args.cmd == "check":
        from .check import check
        try:
            out = check(args.directory, args.target)
        except (ValueError, FileNotFoundError) as exc:
            print(f"check: {exc}"); return 2
        if args.json:
            _print(out)
        else:
            for r in out["rows"]:
                print(f"{r['effective_status']:8} {r['key']:18} {r['locale']:4} "
                      f"sample={r['sample']:5} cat={r['category']:7} {r['reason_code']}")
            print(f"\n{out['summary']}  target={out['target']}  gate_ms={out['elapsed_ms']}  "
                  "PASS scope: CLDR plural + target cmap; visual UNKNOWN")
        blocked = out["summary"]["FAIL"] or (args.fail_on_unknown and out["summary"]["UNKNOWN"])
        return 1 if blocked else 0
    if args.cmd == "heal":
        from .heal import heal
        report = heal(db, catalog, args.now_unix, args.build_sha, out_db=args.out_db,
                      patch_out=args.patch)
        if args.pr_comment:
            Path(args.pr_comment).write_text(report["pr_comment"], encoding="utf-8")
        if args.json:
            _print(report)
        else:
            print(report["pr_comment"])
        return 0 if report["after"]["FAIL"] == 0 else 1
    if args.cmd == "demo":
        return demo(db, catalog)
    if args.cmd in ("rehearse", "apply"):
        if args.cmd == "apply" and not args.yes:
            print("apply needs --yes (rehearsal runs first either way)"); return 2
        receipt = store.rehearse(db, catalog, args.fix,
                                 getattr(args, "now_unix", None),
                                 apply=args.cmd == "apply")
        _print(receipt)
        return 0 if receipt["decision"] == "VERIFIED_NO_REGRESSION" else 1
    with store.open_store(db, read_only=True) as conn:
        if args.cmd == "gate":
            rows, ms = store.gate_rows(conn, catalog, args.now_unix, args.build_sha)
            summ = store.summary(rows)
            if args.json:
                _print({"summary": summ, "elapsed_ms": round(ms, 3), "rows": rows})
            else:
                for r in rows:
                    print(f"{r['effective_status']:8} {r['journey_id']:28} "
                          f"{r['locale']} cat={r['category']:6} target={r['target']:16} {r['reason_code']}")
                print(f"\n{summ}  gate_ms={ms:.2f}  PASS scope: CLDR plural + target cmap; visual UNKNOWN")
            blocked = summ["FAIL"] or (args.fail_on_unknown and summ["UNKNOWN"])
            if not args.json:
                print("exit 1 = BLOCKED (gate ran; findings above — not a crash; "
                      "`make gate` wraps this as make Error 1)" if blocked
                      else "exit 0 = not blocked (UNKNOWN/WAIVED still need a human)")
            return 1 if blocked else 0
        if args.cmd == "explain":
            out = store.explain(conn, catalog, args.journey, args.now_unix)
            if out is None:
                print("unknown journey"); return 2
            _print(out); return 0
        if args.cmd == "waivers":
            _print(store.waivers(conn, catalog, args.now_unix, args.build_sha)); return 0
        if args.cmd == "impact":
            out = store.impact(conn, catalog, args.now_unix, args.build_sha,
                               font_id=args.font)
            if args.json:
                _print(out); return 0
            print("Font blast radius — journeys that BREAK if the font drops "
                  "(sole cmap coverer):")
            for r in out["font_blast_radius"]:
                print(f"  {r['font_id']:14} breaks {r['breaks_count']} of "
                      f"{r['depends_count']} dependent journeys; screens="
                      f"{r['breaks_screens']} locales={r['breaks_locales']} "
                      f"targets={r['breaks_targets']}")
                for jid in r["breaks_journey_ids"]:
                    print(f"      ✖ {jid}")
            print("\nShared roots — open failures clustered by root-cause node:")
            for r in out["shared_roots"]:
                print(f"  {r['root_id']}  ({r['reason_code']}) blocks "
                      f"{r['journey_count']}: {', '.join(r['journey_ids'])}")
            print("\nWaiver flips — verdicts that flip on expiry/revocation:")
            for r in out["waiver_flips"]:
                print(f"  {r['waiver_id']:14} {r['journey_id']:24} "
                      f"{r['effective_now']} -> "
                      f"{r['effective_if_expired_or_revoked']} "
                      f"({r['waiver_state']}, flip_at={r['flip_at_unix']}, "
                      f"in {r['seconds_until_flip']}s)")
            return 0
        if args.cmd == "inspect":
            n, r = store.counts(conn)
            labels, _ = store._rows(conn, "MATCH (n) RETURN labels(n) AS labels, count(*) AS nodes ORDER BY nodes DESC")
            _print({"store": str(db), "bytes": db.stat().st_size, "nodes": n,
                    "relationships": r, "labels": labels}); return 0
    return 2


def demo(db, catalog):
    rel = catalog["release"]
    print("LipiGate demo — GlobeCart, 100% keys present, release still blocked\n")
    with store.open_store(db, read_only=True) as conn:
        rows, ms = store.gate_rows(conn, catalog)
        print("S1-S4 gate:", store.summary(rows), f"({ms:.2f} ms Cypher)")
        problems = [r for r in rows if r["effective_status"] != "PASS"]
        order = {"FAIL": 0, "WAIVED": 1, "UNKNOWN": 2}
        problems.sort(key=lambda r: (order[r["effective_status"]], r["journey_id"]))
        print(f"  all {len(problems)} problem journeys "
              f"(FAIL/WAIVED/UNKNOWN — nothing hidden):")
        for row in problems:
            r = store.explain(conn, catalog, row["journey_id"])
            print(f"  {r['effective_status']:8} {r['journey_id']:26} "
                  f"{r['screen']} -> {r['key']} sample={r['sample']} "
                  f"{r['locale']} cat={r['category']:6} target={r['target']:16} "
                  f"{r['reason_code']}"
                  + (f" waivers={r['waiver_ids']}" if r["waiver_ids"] else "")
                  + (f" uncovered={[u['hex'] for u in r['uncovered'][:4]]}"
                     + (f"+{len(r['uncovered']) - 4} more"
                        if len(r["uncovered"]) > 4 else "")
                     if r["uncovered"] else ""))
        print("\nS5 waivers at T0:", [(w["waiver_id"], w["waiver_state"])
                                      for w in store.waivers(conn, catalog)])
        print("S5 waivers at T0+60m (expiry):",
              [(w["waiver_id"], w["waiver_state"]) for w in
               store.waivers(conn, catalog, rel["now_unix"] + 3600)])
    print("\nS6 rehearsal FIX-add-mr-other (rolls back):")
    _print(store.rehearse(db, catalog, "FIX-add-mr-other"))
    print("S6 regressing candidate FIX-primary-notosans-checkout:")
    _print(store.rehearse(db, catalog, "FIX-primary-notosans-checkout"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
