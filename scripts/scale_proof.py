#!/usr/bin/env python3
"""Scale proof: synthetic 5,000-entry catalog through the real check path.

Generates a deterministic synthetic catalog directory ({locale}.json for
en/mr/pl/ar; 1,250 distinct keys present in every locale = 5,000 entries;
10% ICU plural, 90% simple; a planted missing plural branch in 2% of plural
keys, rotating locale), then runs it through ``lipigate.check.check`` --
the exact path a user's catalog takes (seed a throwaway Relate store, run
the gate Cypher). Measures wall time, the gate's own elapsed_ms, peak RSS
(resource.getrusage) and the journey summary, writes docs/scale-proof.json
and prints the numbers. If the check raises, the failure (error, wall time,
peak RSS) is written to the same JSON and the script exits non-zero, so a
larger ``--keys`` run records the ceiling instead of vanishing.

Ceiling fixed 2026-12-10: gate query chunked by journey batches
(store.GATE_BATCH=500) after a 256 MB single-value DataError at ~10k
journeys; --keys 5000 (32,000 journeys) now completes.

The catalog is SYNTHETIC: template strings in each locale's script, not a
real app's translations. It proves throughput/memory of the check path at
this size, nothing about real-world defect rates.

    PYTHONPATH=src .venv/bin/python scripts/scale_proof.py
    PYTHONPATH=src .venv/bin/python scripts/scale_proof.py --keys 200 --out /tmp/smoke.json
"""
import argparse
import json
import platform
import resource
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lipigate.check import SAMPLES, check  # noqa: E402

LOCALES = ("en", "mr", "pl", "ar")
PLURAL_EVERY = 10       # every 10th key is plural -> 10% plural, 90% simple
MISSING_EVERY = 50      # 1 in 50 plural keys loses one needed branch (2%)

# Complete branch sets per locale (CLDR categories the samples can select),
# template text in each locale's script, covered by the android-inapp chain.
PLURAL = {
    "en": {"one": "# item in your cart", "other": "# items in your cart"},
    "mr": {"one": "# वस्तू तुमच्या गाडीत आहे",
           "other": "# वस्तू तुमच्या गाडीत आहेत"},
    "pl": {"one": "# produkt w koszyku", "few": "# produkty w koszyku",
           "many": "# produktów w koszyku", "other": "# produktu w koszyku"},
    "ar": {"zero": "سلة التسوق فارغة", "one": "عنصر واحد في سلتك",
           "two": "عنصران في سلتك", "few": "# عناصر في سلتك",
           "many": "# عنصرًا في سلتك", "other": "# عنصر في سلتك"},
}
SIMPLE = {
    "en": "Pay now", "mr": "आता पैसे द्या",
    "pl": "Zapłać teraz", "ar": "ادفع الآن",
}
# Branch dropped when planting a defect, per locale (all are categories the
# sample counts 0,1,2,3,11,100,"1.0" actually select).
DROP = {"en": "other", "mr": "other", "pl": "other", "ar": "many"}


def generate(directory, keys):
    """Write {locale}.json files; return catalog shape + planted defects."""
    plural_keys = [i for i in range(keys) if i % PLURAL_EVERY == 0]
    planted = []
    per_locale = {loc: {} for loc in LOCALES}
    for i in range(keys):
        key = f"synthetic.key_{i:05d}"
        is_plural = i % PLURAL_EVERY == 0
        # Rotate the defective locale across defective plural keys.
        defect_loc = None
        if is_plural and (i // PLURAL_EVERY) % MISSING_EVERY == 0:
            defect_loc = LOCALES[(i // (PLURAL_EVERY * MISSING_EVERY))
                                 % len(LOCALES)]
        for loc in LOCALES:
            if not is_plural:
                per_locale[loc][key] = f"{SIMPLE[loc]} {i}"
                continue
            branches = dict(PLURAL[loc])
            if loc == defect_loc:
                dropped = branches.pop(DROP[loc])
                planted.append({"key": key, "locale": loc,
                                "missing_category": DROP[loc],
                                "dropped_text": dropped})
            body = " ".join(f"{cat} {{{text} {i}}}"
                            for cat, text in branches.items())
            per_locale[loc][key] = "{count, plural, " + body + "}"
    for loc, data in per_locale.items():
        (Path(directory) / f"{loc}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {"plural_keys": len(plural_keys),
            "simple_keys": keys - len(plural_keys),
            "planted_missing_variants": planted}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keys", type=int, default=1250,
                    help="distinct keys, present in every locale "
                         "(default 1250 = 5,000 entries over 4 locales)")
    ap.add_argument("--target", default="android-inapp")
    ap.add_argument("--out", default=str(ROOT / "docs" / "scale-proof.json"))
    args = ap.parse_args()
    out = Path(args.out)

    with tempfile.TemporaryDirectory(prefix="lipigate-scale-") as tmp:
        t0 = time.perf_counter()
        shape = generate(tmp, args.keys)
        gen_s = time.perf_counter() - t0
        expected_journeys = len(LOCALES) * (
            shape["plural_keys"] * len(SAMPLES) + shape["simple_keys"])
        proof = {
            "synthetic": True,
            "note": ("Synthetic template catalog generated by "
                     "scripts/scale_proof.py; proves check-path throughput "
                     "and memory at this size, not real-world defect rates."),
            "generated_at_utc": datetime.now(
                timezone.utc).isoformat(timespec="seconds"),
            "command": "PYTHONPATH=src .venv/bin/python scripts/scale_proof.py",
            "path": "lipigate.check.check (seed throwaway Relate store + "
                    "gate Cypher)",
            "target": args.target,
            "locales": list(LOCALES),
            "distinct_keys": args.keys,
            "entries": args.keys * len(LOCALES),
            "plural_keys": shape["plural_keys"],
            "simple_keys": shape["simple_keys"],
            "samples_per_plural_key": SAMPLES,
            "planted_missing_variants": len(shape["planted_missing_variants"]),
            "planted_missing_by_locale": dict(sorted(Counter(
                p["locale"]
                for p in shape["planted_missing_variants"]).items())),
            "expected_journeys": expected_journeys,
            "ceiling_note": "Gate chunked by journey batches after 256MB DataError at ~10k journeys; 5000 keys verified.",
            "catalog_generation_s": round(gen_s, 3),
            "peak_rss_note": "resource.getrusage(RUSAGE_SELF).ru_maxrss, "
                             "process peak",
            "python": platform.python_version(),
            "platform": platform.platform(),
        }
        print(f"synthetic catalog: {proof['distinct_keys']} distinct keys x "
              f"{len(LOCALES)} locales = {proof['entries']} entries "
              f"({proof['plural_keys']} plural / {proof['simple_keys']} "
              f"simple, {proof['planted_missing_variants']} planted missing "
              f"variants, {expected_journeys} expected journeys)",
              flush=True)
        t0 = time.perf_counter()
        try:
            result = check(tmp, target=args.target)
        except Exception as exc:  # record the ceiling, don't vanish
            proof.update({
                "status": "FAILED",
                "error_type": f"{type(exc).__module__}.{type(exc).__name__}",
                "error": str(exc),
                "check_wall_s": round(time.perf_counter() - t0, 3),
                # ru_maxrss is KiB on Linux, interpreter + fonts included.
                "peak_rss_mib": round(
                    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                    / 1024, 1),
            })
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(proof, indent=2, ensure_ascii=False)
                           + "\n", encoding="utf-8")
            print(f"FAILED after {proof['check_wall_s']}s: "
                  f"{proof['error_type']}: {proof['error']}")
            print(f"peak RSS: {proof['peak_rss_mib']} MiB; wrote {out}")
            raise SystemExit(1) from exc
        wall_s = time.perf_counter() - t0

    rows = result["rows"]
    assert len(rows) == expected_journeys, (len(rows), expected_journeys)
    assert sum(result["summary"][s] for s in
               ("PASS", "FAIL", "WAIVED", "UNKNOWN")) == len(rows)
    proof.update({
        "status": "OK",
        "journeys": len(rows),
        "summary": result["summary"],
        "reason_codes": dict(sorted(Counter(
            r["reason_code"] for r in rows).items())),
        "check_wall_s": round(wall_s, 3),
        "gate_elapsed_ms": result["elapsed_ms"],
        "journeys_per_wall_s": round(len(rows) / wall_s, 1),
        "peak_rss_mib": round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    })
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(proof, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"journeys: {proof['journeys']}  summary: {proof['summary']}")
    print(f"reason codes: {proof['reason_codes']}")
    print(f"check wall: {proof['check_wall_s']}s  "
          f"gate elapsed_ms: {proof['gate_elapsed_ms']}  "
          f"({proof['journeys_per_wall_s']} journeys/wall-s)")
    print(f"peak RSS: {proof['peak_rss_mib']} MiB  "
          f"(catalog generation: {proof['catalog_generation_s']}s)")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
