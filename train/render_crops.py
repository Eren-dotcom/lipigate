#!/usr/bin/env python3
"""Deterministic visual-defect crop generator for the LipiGate side-track.

Renders message-variant texts from ../data/catalog.json with the repo's real
OFL Noto fonts (and the generated TinyLatin test font) into 384x128 crops:

  clean         correct script font, text fits the box
  tofu          font lacking the script -> .notdef boxes (cmap-verified)
  vertical_clip bottom 15-30% of the text band is cut off (clipped matras /
                descenders, as from a too-short line-height box)
  truncation    text overflows the box width and ends in an ellipsis

Split is by group (rendered font_family x locale x key), hashed with the
seed, so the same font/locale/key combination never appears in two splits.

This is a gated side-track: the LipiGate core never imports this module.
Usage:  python render_crops.py --n 240 --out smoke_crops --seed 7
        python render_crops.py --n 12000 --out crops --seed 7   # Kaggle scale
"""
import argparse, csv, hashlib, json, random, re, sys
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 384, 128
CLASSES = ["clean", "tofu", "vertical_clip", "truncation"]
# locale -> (correct font file, wrong font file that lacks the script)
FONTS = {
    "en": ("fonts/NotoSans[wdth,wght].ttf", "fonts/generated/TinySymbols.ttf"),
    "pl": ("fonts/NotoSans[wdth,wght].ttf", "fonts/generated/TinyLatin.ttf"),
    "mr": ("fonts/NotoSansDevanagari[wdth,wght].ttf", "fonts/generated/TinyLatin.ttf"),
    "hi": ("fonts/NotoSansDevanagari[wdth,wght].ttf", "fonts/NotoSansArabic[wdth,wght].ttf"),
    "ar": ("fonts/NotoSansArabic[wdth,wght].ttf", "fonts/generated/TinyLatin.ttf"),
}
COUNTS = ["0", "1", "2", "3", "11", "100", "1.0"]


def variant_texts(catalog):
    """(key, locale, text) for every ICU branch / simple message."""
    out = []
    for key in catalog["keys"]:
        for locale, pattern in key["variants"].items():
            if "plural" in pattern:
                # branch bodies, skipping nested-select patterns (fail closed:
                # those are UNKNOWN in the core gate, not training fodder)
                if "select" in pattern:
                    continue
                branches = re.findall(r"(?:zero|one|two|few|many|other)\s*\{([^{}]*)\}", pattern)
            else:
                branches = [pattern]
            for text in branches:
                if text.strip():
                    out.append((key["id"], locale, text))
    return out


_cmap_cache = {}


def missing_ratio(font_path, text):
    """Fraction of non-space codepoints absent from the font's cmap."""
    if font_path not in _cmap_cache:
        from fontTools.ttLib import TTFont
        _cmap_cache[font_path] = set(TTFont(str(font_path)).getBestCmap())
    cmap = _cmap_cache[font_path]
    cps = [ord(c) for c in text if not c.isspace() and c != "#"]
    return (sum(cp not in cmap for cp in cps) / len(cps)) if cps else 0.0


def split_of(group, seed):
    h = int(hashlib.sha256(f"{seed}:{group}".encode()).hexdigest()[:8], 16) % 100
    return "train" if h < 70 else "val" if h < 85 else "test"


def _fit(draw, text, font_path, size, max_w):
    while size > 14:
        font = ImageFont.truetype(str(font_path), size)
        if draw.textlength(text, font=font) <= max_w:
            return font
        size -= 2
    return ImageFont.truetype(str(font_path), size)


def render(text, locale, cls, rng, root=ROOT):
    correct, wrong = (root / FONTS[locale][0], root / FONTS[locale][1])
    font_path = wrong if cls == "tofu" else correct
    bg = rng.choice([(255, 255, 255), (250, 250, 248), (24, 24, 28), (243, 244, 246)])
    fg = (240, 240, 240) if bg[0] < 100 else (17, 17, 17)
    img = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(img)
    pad = rng.choice([12, 16, 20, 24])
    size = rng.choice([28, 32, 36, 40, 44])
    direction = "rtl" if locale == "ar" else "ltr"
    meta = {"font_family": font_path.name, "clip_frac": "", "missing_ratio": round(missing_ratio(font_path, text), 3)}

    if cls == "tofu" and "generated" in str(font_path):
        # TinyLatin/TinySymbols glyphs are solid boxes; real .notdef is a
        # hollow rectangle, so draw that instead (better transfer).
        font = _fit(draw, text, correct, size, W - 2 * pad)
        x = pad
        for ch in text:
            wch = max(10, draw.textlength(ch, font=font))
            if not ch.isspace():
                draw.rectangle([x, H // 2 - size // 3, x + wch - 3, H // 2 + size // 3],
                               outline=fg, width=3)
            x += wch
        meta["missing_ratio"] = 1.0
    elif cls == "truncation":
        long_text = (text + "  ") * 3
        font = ImageFont.truetype(str(font_path), size)
        while draw.textlength(long_text, font=font) > W - 2 * pad and len(long_text) > 4:
            long_text = long_text[:-2]
        draw.text((pad, H // 2), long_text.rstrip() + "…", font=font, fill=fg,
                  anchor="lm", direction=direction)
    else:
        font = _fit(draw, text, font_path, size, W - 2 * pad)
        y = H // 2 + rng.choice([-6, 0, 6])
        draw.text((pad, y), text, font=font, fill=fg, anchor="lm", direction=direction)
        if cls == "vertical_clip":
            frac = rng.uniform(0.15, 0.30)
            # clip relative to actual ink, not the font's ascent/descent box
            from PIL import ImageChops
            ink = ImageChops.difference(img, Image.new("RGB", (W, H), bg)).convert("L").point(
                lambda p: 255 if p > 30 else 0).getbbox()
            if ink:
                cut = int(ink[3] - frac * max(1, ink[3] - ink[1]))
                draw.rectangle([0, cut, W, H], fill=bg)  # box edge eats the lower band
            meta["clip_frac"] = round(frac, 3)
    return img, meta


def generate(n=240, out=Path("smoke_crops"), seed=7, root=ROOT):
    catalog = json.loads((root / "data/catalog.json").read_text(encoding="utf-8"))
    texts = [(k, loc, t) for k, loc, t in variant_texts(catalog) if loc in FONTS]
    if not texts:
        raise SystemExit("no usable variant texts in catalog")
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    plan = []
    for i in range(n):
        cls = CLASSES[i % len(CLASSES)]  # exactly balanced classes
        key, locale, raw = texts[rng.randrange(len(texts))]
        text = raw.replace("#", rng.choice(COUNTS))
        font_name = Path(FONTS[locale][1 if cls == "tofu" else 0]).name
        plan.append((cls, key, locale, text, f"{font_name}|{locale}|{key}"))
    # Balanced group split: biggest groups first (seed-hash tie-break),
    # each whole group to the split furthest below its 70/15/15 target.
    counts = Counter(g for *_, g in plan)
    targets = {"train": 0.70 * n, "val": 0.15 * n, "test": 0.15 * n}
    filled, group_split = Counter(), {}
    for group in sorted(counts, key=lambda g: (-counts[g], split_of(g, seed), g)):
        split = max(targets, key=lambda s: (targets[s] - filled[s]) / targets[s])
        group_split[group] = split
        filled[split] += counts[group]
    rows = []
    for i, (cls, key, locale, text, group) in enumerate(plan):
        img, meta = render(text, locale, cls, rng, root)
        split = group_split[group]
        name = f"{i:05d}_{cls}_{split}.png"
        img.save(out / name, optimize=True)
        rows.append({"file": name, "label": cls, "split": split, "key": key,
                     "locale": locale, "text": text, "group": group, "seed": seed,
                     "bytes": (out / name).stat().st_size, **meta})
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    summary = {"n": n, "seed": seed, "size": [W, H],
               "by_class": dict(Counter(r["label"] for r in rows)),
               "by_split": dict(Counter(r["split"] for r in rows)),
               "by_class_split": {f"{c}/{s}": sum(1 for r in rows if r["label"] == c and r["split"] == s)
                                  for c in CLASSES for s in ("train", "val", "test")},
               "total_bytes": sum(r["bytes"] for r in rows),
               "mean_bytes": round(sum(r["bytes"] for r in rows) / n),
               "tofu_missing_ratio_mean": round(
                   sum(r["missing_ratio"] for r in rows if r["label"] == "tofu") /
                   max(1, sum(1 for r in rows if r["label"] == "tofu")), 3),
               "clean_missing_ratio_max": max(
                   (r["missing_ratio"] for r in rows if r["label"] == "clean"), default=0)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=240)
    ap.add_argument("--out", default=str(Path(__file__).parent / "smoke_crops"))
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    print(json.dumps(generate(a.n, Path(a.out), a.seed), indent=2))
