"""Deterministic tiny test fonts with real, intentionally small cmaps."""
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

ROOT = Path(__file__).resolve().parents[2]
FONTS = {
    "TinyLatin.ttf": [chr(c) for c in range(32, 127)],
    "TinySymbols.ttf": [" ", "★", "☆", "●", "○", "■", "□", "▲", "△", "♥", "♦", "♣", "♠"],
}


def _box_glyph():
    pen = TTGlyphPen(None)
    pen.moveTo((60, 0)); pen.lineTo((60, 700)); pen.lineTo((540, 700))
    pen.lineTo((540, 0)); pen.closePath()
    return pen.glyph()


def build(path, chars, family):
    names = [".notdef"] + [f"u{ord(c):04X}" for c in chars]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): f"u{ord(c):04X}" for c in chars})
    fb.setupGlyf({n: _box_glyph() for n in names})
    fb.setupHorizontalMetrics({n: (600, 60) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": family, "styleName": "Regular",
                       "uniqueFontIdentifier": family, "fullName": family,
                       "psName": family.replace(" ", "")})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.setupMaxp()
    path.parent.mkdir(parents=True, exist_ok=True)
    fb.save(str(path))


def ensure_test_fonts(root=ROOT):
    for fname, chars in FONTS.items():
        p = root / "fonts/generated" / fname
        if not p.exists():
            build(p, chars, fname[:-4])
