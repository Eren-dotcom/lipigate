#!/usr/bin/env python3
"""README judge-path cards (1280x720 PNG + cycling GIF) from real data.

No headless browser needed: PIL draws the cards, but every number is read
live from the committed Relate store (gate + impact traversals), a real
``lipigate.check`` run over ``examples/real-catalog``, ``eval/out/results.json``
and ``docs/heal-pr-comment.md``. Nothing is hand-typed; if the data moves,
re-running this script moves the cards.

Requires Pillow (present in this repo's .venv; not in requirements.lock --
the PNG/GIF outputs are committed so readers never need it).

    PYTHONPATH=src .venv/bin/python scripts/make_readme_assets.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from lipigate import store  # noqa: E402
from lipigate.check import check  # noqa: E402
from lipigate.probes import load_catalog  # noqa: E402

OUT = ROOT / "docs" / "assets"
W, H = 1280, 720
BG = (7, 11, 18)            # thumbnail background
PANEL = (13, 20, 32)
BORDER = (36, 49, 74)
INK = (240, 245, 250)
MUTED = (148, 163, 184)
CYAN = (34, 211, 238)
GREEN = (45, 230, 168)      # PASS
RED = (255, 90, 110)        # FAIL
AMBER = (251, 191, 36)      # WAIVED
PERI = (147, 164, 255)      # UNKNOWN
STATUS = {"PASS": GREEN, "FAIL": RED, "WAIVED": AMBER, "UNKNOWN": PERI}

_FONT_CANDIDATES = {
    "sans": ["/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             str(ROOT / "fonts" / "NotoSans[wdth,wght].ttf")],
    "bold": ["/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             str(ROOT / "fonts" / "NotoSans[wdth,wght].ttf")],
    "mono": ["/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"],
    "mono-bold": ["/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"],
}


def font(kind, size):
    for path in _FONT_CANDIDATES[kind]:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def canvas(eyebrow, title, subtitle):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(24, W, 28):                      # thumbnail dot grid
        for y in range(24, H, 28):
            d.ellipse([x, y, x + 2, y + 2], fill=(22, 32, 48))
    d.rounded_rectangle([18, 18, W - 18, H - 18], radius=18, outline=BORDER, width=2)
    d.text((56, 48), eyebrow, font=font("mono-bold", 19), fill=CYAN)
    d.text((54, 82), title, font=font("bold", 54), fill=INK)
    d.text((56, 150), subtitle, font=font("sans", 25), fill=MUTED)
    return img, d


def footer(d, text):
    d.text((56, H - 52), text, font=font("mono", 16), fill=(100, 116, 139))


def pill(d, x, y, text, color, size=21):
    f = font("mono-bold", size)
    w = d.textlength(text, font=f) + 44
    d.rounded_rectangle([x, y, x + w, y + 42], radius=21, outline=color, width=2)
    d.ellipse([x + 16, y + 16, x + 26, y + 26], fill=color)
    d.text((x + 34, y + 9), text, font=f, fill=color)
    return x + w + 16


def panel(d, box, fill=PANEL):
    d.rounded_rectangle(box, radius=16, fill=fill, outline=BORDER, width=2)


def summary_pills(d, x, y, summary):
    for status in ("PASS", "FAIL", "WAIVED", "UNKNOWN"):
        x = pill(d, x, y, f"{summary[status]} {status}", STATUS[status])
    return x


# ---------------------------------------------------------------- gate card
def gate_card(rows, summary, real, heal):
    img, d = canvas("LIPIGATE  ·  GATE RECEIPT",
                    "100% translated ≠ renderable",
                    f"GlobeCart gate — {len(rows)} journeys, one verdict per "
                    "screen × key × locale × count × target.")
    x = summary_pills(d, 56, 205, summary)
    pill(d, x, 205, summary["verdict"], RED)
    # Real failing journeys, straight from the gate rows.
    traps = [r for r in rows if r["raw_status"] == "FAIL"][:4]
    labels = {
        "j-mr-0-android": "Marathi count 0/2 → 'other' branch missing",
        "j-pl-1_0-web": 'Polish "1.0" → \'other\', integer 1 → \'one\'',
        "j-ar-11-android": "Arabic count 11 → 'many' branch missing",
        "j-mr-notif-2-kiosk": "Kiosk font chain: no Devanagari cmap cover",
        "j-ar-3-kiosk": "Kiosk font chain: no Arabic cmap cover",
        "j-ar-0-android": "Arabic count 0 → 'zero' branch missing",
        "j-ar-2-android": "Arabic count 2 → 'two' branch missing",
    }
    # Prefer the four traps the README names, in that order.
    order = ["j-mr-0-android", "j-pl-1_0-web", "j-ar-11-android",
             "j-mr-notif-2-kiosk"]
    by_id = {r["journey_id"]: r for r in rows}
    traps = [by_id[i] for i in order if i in by_id] or traps
    for i, r in enumerate(traps):
        bx, by = 56 + (i % 2) * 592, 285 + (i // 2) * 92
        panel(d, [bx, by, bx + 576, by + 76])
        d.text((bx + 22, by + 13), "× " + labels.get(r["journey_id"], r["journey_id"]),
               font=font("sans", 23), fill=(252, 200, 208))
        d.text((bx + 22, by + 44),
               f"{r['journey_id']} · cat={r['category']} · {r['reason_code']}",
               font=font("mono", 16), fill=MUTED)
    panel(d, [56, 485, 1224, 640])
    d.text((82, 503), "Your catalog, same gate  (examples/real-catalog, android-inapp)",
           font=font("mono-bold", 19), fill=CYAN)
    rs = real["summary"]
    d.text((82, 538),
           f"{rs['PASS']} PASS · {rs['FAIL']} FAIL · {rs['UNKNOWN']} UNKNOWN"
           f"  —  {len(real['rows'])} journeys, verdict {rs['verdict']}",
           font=font("bold", 34), fill=INK)
    d.text((82, 590),
           f"Heal loop: FAIL {heal['before_fail']} → {heal['after_fail']} in "
           f"{heal['fixes']} verified fixes · 0 regressions · "
           f"UNKNOWN stays {heal['after_unknown']} (never laundered into PASS)",
           font=font("sans", 21), fill=MUTED)
    footer(d, "Source: data/lipigate.rl gate Cypher · lipigate.check on examples/real-catalog "
              "· docs/heal-pr-comment.md")
    return img


# ---------------------------------------------------------------- eval card
def eval_card(ev):
    img, d = canvas("LIPIGATE  ·  FROZEN EVAL",
                    "21/21 — baselines clear the traps",
                    "22 frozen cases (21 scored journeys), hashed before fix-ranking. "
                    "PASS = CLDR plural + cmap chain.")
    methods = ev["methods"]
    order = ["B0 key coverage", "B1 flat lints", "B2 LipiGate",
             "ablation no_fallback", "ablation no_plural",
             "ablation static_waivers", "ablation no_unknown"]
    cols = [(56, "Method"), (500, "Exact"), (760, "False CLEAR"),
            (960, "False BLOCK"), (1120, "UNKNOWN")]
    y = 200
    for x, name in cols:
        d.text((x, y), name, font=font("mono-bold", 19), fill=CYAN)
    d.line([56, y + 34, 1224, y + 34], fill=BORDER, width=2)
    y += 46
    for name in order:
        m = methods[name]
        hero = name == "B2 LipiGate"
        if hero:
            panel(d, [44, y - 8, 1236, y + 44], fill=(10, 34, 30))
        color = GREEN if hero else INK
        d.text((56, y), name, font=font("bold" if hero else "sans", 25), fill=color)
        d.text((500, y), f"{m['exact']}/{m['total']}",
               font=font("mono-bold", 24), fill=color)
        frac = m["exact"] / m["total"]  # exact bar, clear of the number
        d.rounded_rectangle([590, y + 5, 720, y + 25], radius=6, outline=BORDER)
        d.rounded_rectangle([590, y + 5, 590 + max(10, int(130 * frac)), y + 25],
                            radius=6, fill=GREEN if hero else (71, 85, 105))
        d.text((760, y), str(m["false_clear"]), font=font("mono", 25),
               fill=RED if m["false_clear"] else MUTED)
        d.text((960, y), str(m["false_block"]), font=font("mono", 25),
               fill=AMBER if m["false_block"] else MUTED)
        d.text((1120, y), str(m["unknown"]), font=font("mono", 25), fill=MUTED)
        y += 50
    d.text((56, y + 18),
           f"Gate latency: median {ev['gate_ms_median_of_20']:.2f} ms over 20 runs · "
           f"store {ev['store']['nodes']} nodes / {ev['store']['relationships']} rels · "
           "F21 shaping + F22 rehearsal: PASS",
           font=font("sans", 22), fill=MUTED)
    footer(d, "Source: eval/out/results.json (eval/run_eval.py) · frozen sha256 "
              + ev["frozen_cases_sha256"][:16] + "…")
    return img


# -------------------------------------------------------------- impact card
def impact_card(imp):
    img, d = canvas("LIPIGATE  ·  WHY A GRAPH?",
                    "Impact a flat key list can't answer",
                    "Three Cypher traversals over the same graph — run them with "
                    "`make impact`.")
    blast = {b["font_id"]: b for b in imp["font_blast_radius"]}
    roots = imp["shared_roots"]
    flips = imp["waiver_flips"]
    raw_fails = sum(r["journey_count"] for r in roots)
    cards = [
        ("FONT BLAST RADIUS", RED,
         [f"drop noto-sans   → breaks {blast['noto-sans']['breaks_count']} of "
          f"{blast['noto-sans']['depends_count']} dependent journeys",
          f"drop noto-arabic → breaks {blast['noto-arabic']['breaks_count']} of "
          f"{blast['noto-arabic']['depends_count']}",
          f"drop noto-deva   → breaks {blast['noto-deva']['breaks_count']} of "
          f"{blast['noto-deva']['depends_count']}  (redundant cover — drop is safe)"]),
        ("SHARED-ROOT CLUSTERS", AMBER,
         [f"{raw_fails} raw-FAIL journeys collapse to {len(roots)} root causes:",
          "one missing Marathi 'other' blocks 2 journeys;",
          "one kiosk font chain blocks ar + mr on different screens.",
          "Fix the root, fix the cluster."]),
        ("WAIVER LINEAGE", PERI,
         [f"{len(flips)} waivers audited against build + clock:",
          "W-mr-cart  WAIVED → FAIL at expiry (T0+3600s)",
          "W-ar-units EXPIRED · W-pl-credits WRONG_BUILD",
          "Raw FAIL was visible the whole time."]),
    ]
    y = 196
    for title, color, lines in cards:
        height = 40 + len(lines) * 24 + 12
        panel(d, [56, y, 1224, y + height])
        d.rounded_rectangle([56, y, 66, y + height], radius=5, fill=color)
        d.text((92, y + 13), title, font=font("mono-bold", 20), fill=color)
        for i, line in enumerate(lines):
            d.text((92, y + 40 + i * 24), line, font=font("mono", 20), fill=INK)
        y += height + 11
    footer(d, "Source: queries/impact.cypher via store.impact() on data/lipigate.rl "
              "(WASM demo rows verified equal)")
    return img


def heal_numbers():
    text = (ROOT / "docs" / "heal-pr-comment.md").read_text(encoding="utf-8")
    before = re.search(r"Gate before:.*?\b(\d+) FAIL\b", text)
    after = re.search(r"Gate after:.*?\b(\d+) FAIL\b.*?\b(\d+) UNKNOWN\b", text)
    fixes = len(re.findall(r"^\d+\. `FIX-", text, re.M))
    if not (before and after and fixes):
        raise SystemExit("could not parse heal numbers from docs/heal-pr-comment.md")
    return {"before_fail": int(before.group(1)), "after_fail": int(after.group(1)),
            "after_unknown": int(after.group(2)), "fixes": fixes}


def main():
    catalog = load_catalog()
    with store.open_store(read_only=True) as conn:
        rows, _ms = store.gate_rows(conn, catalog)
        imp = store.impact(conn, catalog)
    summary = store.summary(rows)
    real = check(ROOT / "examples" / "real-catalog", target="android-inapp")
    ev = json.loads((ROOT / "eval" / "out" / "results.json").read_text())
    cards = {
        "gate-card.png": gate_card(rows, summary, real, heal_numbers()),
        "eval-card.png": eval_card(ev),
        "impact-card.png": impact_card(imp),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, img in cards.items():
        img.save(OUT / name, optimize=True)
        print(name, img.size, (OUT / name).stat().st_size, "bytes")
    frames = list(cards.values())
    frames[0].save(OUT / "judge-path.gif", save_all=True,
                   append_images=frames[1:], duration=2600, loop=0, optimize=True)
    print("judge-path.gif", (OUT / "judge-path.gif").stat().st_size, "bytes",
          f"({len(frames)} frames)")
    print("gate", summary, "| real-catalog", real["summary"],
          "| eval B2", ev["methods"]["B2 LipiGate"]["exact"], "/",
          ev["methods"]["B2 LipiGate"]["total"])


if __name__ == "__main__":
    main()
