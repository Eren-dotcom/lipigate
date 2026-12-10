# Claims: proven vs UNKNOWN vs out of scope

| Claim | Mechanism | Status |
|---|---|---|
| Key exists for a locale | Catalog parse (`data/catalog.json`) | Proven |
| A concrete sample selects CLDR category X | `babel==2.19.0` `plural_form(sample)` with lexeme-preserving `int`/`Decimal` (`1` vs `"1.0"`) | Proven for shipped locales/samples |
| Selected ICU branch exists and parses | Fail-closed ICU subset (`probes.parse_variants`) | Proven for the supported subset; anything else is `ICU_UNSUPPORTED` → UNKNOWN, never PASS |
| Required codepoints are covered by the primary font or the target's ordered fallback chain | `fontTools` `getBestCmap()` + Cypher `FALLBACK_TO*0..8` (single MAX_FALLBACK_HOPS) filtered by `target_id` | Proven for bundled/profiled fonts; unprofiled OS font → `UNKNOWN / UNPROFILED_FONT` |
| A waiver suppresses a blocker | Cypher: `revoked=false AND build_sha=$build_sha AND expires_at_unix > $now_unix` | Proven, incl. expiry boundary (`== now` is EXPIRED), wrong build, revoked |
| A candidate fix restores journeys without regressions | `autocommit=False` rehearsal: mutation → Cypher gate + oracle re-check → `PASS_before ⊆ PASS_after` → rollback | Proven per rehearsal receipt; regressing fixes are rejected |
| Shaping produces no `.notdef` glyph | F21 `uharfbuzz` gid-0 smoke probe (one Devanagari string, TinyLatin vs Noto Sans Devanagari) | Smoke-proven for `.notdef` on that string only; general shaping (conjuncts/reordering/marks) NOT proven — cmap coverage ≠ correct shaping |
| Line breaking, bidi visual order, clipping, OS rasterization quality | Not probed by the core | `UNKNOWN / VISUAL_REVIEW` — PASS is always labeled "plural + cmap" |
| Translation quality / linguistic correctness | Not assessed | Out of scope (not machine translation, not a quality grader) |
| Real-world defect frequency | Not measured | Not claimed — evaluation uses authored fixtures + a mechanical oracle |
| Font-drop impact / shared roots / waiver flips | `queries/impact.cypher` traversals (sole-coverer, root clustering, expiry lineage) | Proven on committed store; WASM rows match Python (`make verify-wasm`) |
