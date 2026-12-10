"""Deterministic probes: ICU subset, Babel CLDR, fontTools cmap, HarfBuzz."""
import hashlib, json, re, unicodedata
from decimal import Decimal
from pathlib import Path

from babel import Locale
from babel.core import get_cldr_version

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = ("zero", "one", "two", "few", "many", "other")
IGNORABLE = {0x200C, 0x200D, 0xFE0E, 0xFE0F}
MAX_FALLBACK_HOPS = 8  # single cap: templated into Cypher, enforced in oracle
_PLURAL_RE = re.compile(r"\{\s*\w+\s*,\s*plural\s*,")


def is_plural_pattern(pattern):
    """Structural ICU plural block, not the word 'plural' in plain text."""
    return bool(pattern) and bool(_PLURAL_RE.search(pattern))


def load_catalog(path=None):
    return json.loads(Path(path or ROOT / "data/catalog.json").read_text(encoding="utf-8"))


def sample_value(lexeme):
    """Preserve the visible fraction digits: '1' -> int, '1.0' -> Decimal."""
    return Decimal(lexeme) if "." in lexeme else int(lexeme)


def plural_category(locale, lexeme):
    return Locale.parse(locale).plural_form(sample_value(lexeme))


def catalog_categories(locale):
    # Babel's .tags omits 'other'; the full catalog set must add it back.
    return sorted(set(Locale.parse(locale).plural_form.tags) | {"other"})


def cldr_version():
    return str(get_cldr_version())


def _branches(pattern):
    """Parse '{count, plural, one {...} other {...}}' -> {category: text} or None."""
    m = re.match(r"^\{\s*\w+\s*,\s*plural\s*,(.*)\}$", pattern.strip(), re.S)
    if not m:
        return None
    body, out, i = m.group(1), {}, 0
    while i < len(body):
        while i < len(body) and body[i].isspace():
            i += 1
        if i >= len(body):
            break
        m2 = re.match(r"(zero|one|two|few|many|other)\s*\{", body[i:])
        if not m2:
            return None  # =N, offset:, select, anything else: fail closed
        cat, j, depth = m2.group(1), i + m2.end(), 1
        start = j
        while j < len(body) and depth:
            depth += {"{": 1, "}": -1}.get(body[j], 0)
            j += 1
        if depth or cat in out:
            return None
        out[cat] = body[start:j - 1]
        i = j
    return out or None


def parse_variants(pattern):
    """Return list of (category, text, parse_status). Unsupported -> UNKNOWN later."""
    if not is_plural_pattern(pattern):
        if "{" in pattern and not re.fullmatch(r"[^{}]*(\{\w+\}[^{}]*)*", pattern):
            return [("simple", pattern, "UNSUPPORTED")]
        return [("simple", pattern, "OK")]
    branches = _branches(pattern)
    if branches is None or any("{" in t.replace("#", "") and not re.fullmatch(r"[^{}]*(\{\w+\}[^{}]*)*", t)
                               for t in branches.values()):
        # Nested select/plural or exact selectors: one unsupported variant per
        # named category we can see, so the gate reports UNKNOWN, never PASS.
        cats = [c for c in CATEGORIES if re.search(rf"\b{c}\s*\{{", pattern)] or ["other"]
        return [(c, pattern, "UNSUPPORTED") for c in cats]
    return [(c, t, "OK") for c, t in branches.items()]


def required_codepoints(text):
    """Codepoints a variant needs. '#' can render any count, so digits and
    the decimal point are required whenever the placeholder is present."""
    text = unicodedata.normalize("NFC", text)
    cps = {ord(ch) for ch in text if ch != "#" and not ch.isspace()} - IGNORABLE
    if "#" in text:
        cps |= {ord(d) for d in "0123456789."}
    if " " in text:
        cps.add(0x20)
    return sorted(cps)


def font_cmap(path):
    from fontTools.ttLib import TTFont
    tt = TTFont(str(path))
    try:
        return sorted(tt.getBestCmap().keys())
    finally:
        tt.close()


def probe_fonts(catalog, root=ROOT):
    """Atomic font facts: sha256 + real cmap per bundled font."""
    out = {}
    for f in catalog["fonts"]:
        if not f["file"]:
            out[f["id"]] = {"codepoints": [], "sha256": "", "bytes": 0}
            continue
        p = root / f["file"]
        data = p.read_bytes()
        out[f["id"]] = {"codepoints": font_cmap(p), "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest()}
    return out


def shaping_notdef(font_path, text):
    """True if HarfBuzz shapes any cluster to .notdef (gid 0). None if unavailable."""
    try:
        import uharfbuzz as hb
    except ImportError:
        return None
    blob = hb.Blob.from_file_path(str(font_path))
    font = hb.Font(hb.Face(blob))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    return any(info.codepoint == 0 for info in buf.glyph_infos)
