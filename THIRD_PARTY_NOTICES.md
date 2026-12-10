# Third-party notices

| Component | Version | License | Use |
|---|---|---|---|
| Relate by Neo4j (`relate-db`, import `relate`) | 1.6.0 | Apache-2.0 (engine) | Embedded Cypher graph, single-file `data/lipigate.rl` store |
| `@relate/relate-wasm` (vendored in `docs/demo/vendor/`) | 1.6.0 | Apache-2.0 | Live in-browser RelateDb for the GitHub Pages demo; SHA256s in `VENDOR.json` |
| Babel | 2.19.0 | BSD-3-Clause; bundled CLDR data under the Unicode License | CLDR plural rules (`Locale.plural_form`) |
| fontTools | 4.69.1 | MIT | Real font `cmap` extraction; TinyLatin/TinySymbols test-font generation |
| uharfbuzz | 0.57.0 | Apache-2.0 | Optional HarfBuzz shaping `.notdef` (gid 0) probe |
| pytest | 8.3.4 | MIT | Test runner (dev only) |

## Fonts (unmodified, SIL Open Font License 1.1)

Shipped unmodified — no subsetting, no Reserved Font Name changes. Each
family's `OFL.txt` is in `fonts/OFL/`; SHA256 and byte counts are pinned in
`fonts/manifest.json`.

- Noto Sans — `fonts/NotoSans[wdth,wght].ttf`, notice `fonts/OFL/NotoSans-OFL.txt`
- Noto Sans Devanagari — `fonts/NotoSansDevanagari[wdth,wght].ttf`, notice `fonts/OFL/NotoSansDevanagari-OFL.txt`
- Noto Sans Arabic — `fonts/NotoSansArabic[wdth,wght].ttf`, notice `fonts/OFL/NotoSansArabic-OFL.txt`

Source: the `google/fonts` repository (`ofl/notosans`, `ofl/notosansdevanagari`,
`ofl/notosansarabic`); exact URLs are in `fonts/manifest.json`.

## Generated test fonts (MIT, project code)

`fonts/generated/TinyLatin.ttf` and `TinySymbols.ttf` are deterministic
test fonts built by `src/lipigate/testfonts.py` under this project's MIT
license. Their intentionally tiny cmaps create real glyph-chain gaps.

## Data

The GlobeCart catalog, journeys, waivers and build SHAs in `data/catalog.json`
are synthetic fixtures authored for this project. CLDR plural data and the
Noto fonts are real, as noted above. No production strings, personal data,
API keys or paid services are used anywhere.
