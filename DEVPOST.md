# LipiGate — Devpost copy (Qwen draft, QA-corrected graph model)

Tagline: Zero-key multilingual release gate for coding agents: graph-traced verdicts, rehearsed fixes, honest UNKNOWNs.

## Inspiration
100% translated, CI green, checkout still breaks. Key coverage said every string was present. It couldn't see that Polish distinguishes integer 1 from decimal "1.0", that Arabic includes "many" and "zero" categories, that Marathi uses "other", or that a correct string still renders as missing glyphs when no font in the runtime fallback chain covers it. None of these are translation-count problems. They are context problems: which screen, which key, which plural variant, which fonts, which build.

## What it does
LipiGate is a zero-key multilingual release gate for coding agents, backed by a single-file Relate store. One parameterized Cypher trace: screen -> message key -> CLDR plural variant (Babel) -> fontTools cmap coverage along the runtime fallback chain -> build-scoped waiver. Verdicts PASS / FAIL / WAIVED / UNKNOWN, each with a path receipt naming the exact hop. Fixes are rehearsed transactionally with rollback; regressing fixes are rejected. A heal loop applies verified fixes and writes a PR comment (FAIL 7 -> 0 on the demo release). MCP tools for agents, GitHub Action, real-catalog import, live Relate WASM browser demo.

## How we built it
Probes extract atomic facts (Babel CLDR category per concrete sample, fontTools cmap, HarfBuzz .notdef); Cypher owns the joins, chain cover, waiver state and rehearsal deltas. An independent Python oracle asserts equality with Cypher rows in tests. Frozen 22-case eval hashed before fix-ranking: LipiGate 21/21 vs key coverage 8/21 (9 false CLEAR) vs flat lints 11/21 (6 false BLOCK), plus four edge ablations.

## How it uses Relate
Mode: single file (data/lipigate.rl). Why: one portable, inspectable artifact; no server, no keys; the same graph backs the CLI, MCP tools, GitHub Action and the WASM browser demo.
Graph model: (Release)-[:INCLUDES]->(Journey)-[:ON_SCREEN]->(Screen), (Journey)-[:USES_KEY]->(MessageKey)-[:HAS_VARIANT]->(MessageVariant)-[:FOR_LOCALE]->(Locale), (Journey)-[:NEEDS_CATEGORY]->(PluralCategory), (Journey)-[:ON_TARGET]->(RuntimeTarget), (Screen)-[:PRIMARY_FONT]->(Font)-[:FALLBACK_TO {target_id, rank}]->(Font), (Finding)-[:ABOUT_JOURNEY]->(Journey), (Waiver)-[:WAIVES]->(Finding), (Fix)-[:RESOLVES]->(Finding). Unique constraints on every id; $now_unix/$build_sha parameterized; autocommit=False rehearsal with rollback.
Why a graph, not a dict: three impact traversals answer questions a flat key list cannot. Font blast radius: dropping noto-sans breaks 4 journeys, dropping noto-deva breaks 0, so the graph proves one drop dangerous and the other safe. Shared roots: 8 failures cluster into 6 root causes. Waiver expiry flips: which verdicts change when a waiver lapses. All three run in the CLI (`make impact`) and as a clickable panel in the WASM demo, rows matched against Python.

## Challenges
Babel plural_form.tags omits "other"; Polish 1 vs "1.0" needs Decimal lexemes; UNWIND [] silently drops missing-variant journeys (null-row guard); .rl writer locks even same-process read-only opens (short-lived handles); keeping cmap PASS separate from visual typography (UNKNOWN, never green).

## Accomplishments
Frozen eval 21/21 with 0 false CLEAR / 0 false BLOCK; every verdict ships a path receipt; heal loop FAIL 7 -> 0 with 0 regressions and original store unchanged; live Relate WASM demo verified row-for-row against Python (29/29); 71 tests pass.

## What we learned
Presence is not correctness. Connected context, not more rules, separates 8/21 from 21/21. UNKNOWN builds trust: agents route it instead of trusting a false PASS.

## What's next
More locales/scripts and profiled font chains, broader ICU syntax, calibrated visual-defect probe with abstention, PR bot comments from the GitHub Action.

## Built With
relate, relate-db, cypher, python, babel, cldr, fonttools, uharfbuzz, mcp, webassembly, github-actions, pytest
