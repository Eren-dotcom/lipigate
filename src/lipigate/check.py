"""Check a real locale catalog directory against the Relate gate.

Input: a directory of ``{locale}.json`` files, each a flat
``key -> ICU MessageFormat pattern`` object. We build one journey per
key/locale/sample, seed a throwaway Relate store with the same machinery
as the GlobeCart demo (same fonts, targets and Cypher), and report
PASS / FAIL / UNKNOWN per journey. No waivers: your catalog, as-is.
"""
import copy
import json
import tempfile
from pathlib import Path

from babel import Locale

from . import store
from .probes import is_plural_pattern, load_catalog

SAMPLES = ["0", "1", "2", "3", "11", "100", "1.0"]
SCRIPTS = {"ar": "Arab", "mr": "Deva", "hi": "Deva", "bn": "Beng", "ta": "Taml",
           "zh": "Hans", "ja": "Jpan", "ko": "Kore", "ru": "Cyrl", "uk": "Cyrl",
           "he": "Hebr", "fa": "Arab", "ur": "Arab", "th": "Thai", "el": "Grek"}


def catalog_from_dir(directory, target="android-inapp"):
    """Synthesize a seedable catalog from {locale}.json files."""
    directory = Path(directory)
    files = sorted(directory.glob("*.json"))
    if not files:
        raise ValueError(f"no {{locale}}.json files in {directory}")
    per_locale = {}
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not all(
                isinstance(v, str) for v in data.values()):
            raise ValueError(f"{f.name}: expected flat key -> pattern object")
        per_locale[f.stem] = data

    base = load_catalog()  # reuse real fonts + target fallback chains
    if target not in {t["id"] for t in base["targets"]}:
        raise ValueError(f"unknown target {target!r}; choose from "
                         f"{sorted(t['id'] for t in base['targets'])}")
    keys = sorted({k for data in per_locale.values() for k in data})
    catalog = {
        "release": {"id": "check", "build_sha": "check", "now_unix": 0},
        "locales": [{"id": loc, "script": SCRIPTS.get(loc.split("-")[0], "Latn"),
                     "dir": Locale.parse(loc).text_direction}
                    for loc in sorted(per_locale)],
        "fonts": copy.deepcopy(base["fonts"]),
        "targets": copy.deepcopy(base["targets"]),
        "screens": [{"id": "app", "primary_font": "tiny-latin"}],
        "keys": [{"id": key, "screen": "app",
                  "variants": {loc: per_locale[loc][key]
                               for loc in sorted(per_locale) if key in per_locale[loc]}}
                 for key in keys],
        "journeys": [], "waivers": [], "fixes": [],
    }
    meta = {}
    for key in catalog["keys"]:
        for loc in sorted(per_locale):
            pattern = key["variants"].get(loc, "")
            samples = SAMPLES if is_plural_pattern(pattern) else ["0"]
            for sample in samples:
                jid = f"chk:{loc}:{key['id']}:{sample}"
                catalog["journeys"].append(
                    {"id": jid, "key": key["id"], "locale": loc,
                     "sample": sample, "target": target})
                meta[jid] = {"key": key["id"], "locale": loc, "sample": sample}
    return catalog, meta


def check(directory, target="android-inapp"):
    """Seed a temp Relate store and run the Cypher gate. Returns rows."""
    catalog, meta = catalog_from_dir(directory, target)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "check.rl"
        store.seed(db, catalog)
        with store.open_store(db, read_only=True) as conn:
            rows, ms = store.gate_rows(conn, catalog)
    for row in rows:
        row.update(meta[row["journey_id"]])
    rows.sort(key=lambda r: (r["key"], r["locale"], SAMPLES.index(r["sample"])))
    return {"target": target, "elapsed_ms": round(ms, 2),
            "summary": store.summary(rows), "rows": rows}
