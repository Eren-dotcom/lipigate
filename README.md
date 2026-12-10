# LipiGate

**The connected-context gate your coding agent calls before it ships translations.**

▶ **Live demo (Relate WASM in your browser): [docs/demo/](docs/demo/)** —
the real graph, seeded into an in-memory RelateDb, gate/waiver Cypher
running live, fix rehearsal with true transaction rollback, and a Cypher
playground. (GitHub Pages link lands here once published; the same folder
works from any static host, with a precomputed snapshot fallback.)

Your agent just wrote translations for Marathi, Polish and Arabic. Key
coverage says 100%. CI is green. Checkout still breaks: Marathi is missing
the `other` plural branch count `2` selects, Polish decimal `"1.0"`
selects a different category than integer `1`, Arabic `11` needs `many`,
and the kiosk target's font fallback chain has no Devanagari at all.
LipiGate connects **which screen uses which variant, which CLDR plural
category a concrete count selects, which codepoints that variant needs,
which runtime target's fallback chain actually covers them, and whether a
waiver applies to this exact build at this exact time** — in one local
Relate file, answered by parameterized Cypher as
**PASS / FAIL / UNKNOWN / WAIVED** per journey, with a path receipt naming
the first failing hop. Then it rehearses the smallest verified fix in a
transaction and proves zero regressions before anyone applies it.

The user is Asha, the localization QA lead reviewing an agent-written
localization PR at 6pm before a release freeze; the incident this prevents
is the one in the demo — a green 100%-coverage check shipping a checkout
where Marathi count `2` has no plural branch and the kiosk font chain has
no Devanagari cmap coverage at all.

Zero API keys. No server. Deterministic: Babel CLDR + real font cmaps,
never an LLM's opinion about whether a string's codepoints are covered.
PASS means exactly **CLDR plural category + target font cmap coverage** —
not shaping, line breaking, clipping or bidi layout (those stay UNKNOWN;
see Limits).

## For judges: 60 seconds

![Judge path: gate, eval, impact](docs/assets/judge-path.gif)


1. **Open the [live demo](docs/demo/)** — Relate WASM boots in your browser,
   no install, no key. Click **✖ FAIL · Polish "1.0"**: integer `1` and
   decimal `"1.0"` select different CLDR categories, and the receipt names
   the missing variant. Click **? UNKNOWN** (unprofiled font — never green)
   and **✓ PASS** (Marathi covered at fallback hop 1).
2. **Rehearse a fix** in the fixes panel: the mutation runs inside a Relate
   transaction, the gate re-runs, then rollback — the counts panel proves
   node/relationship counts return to exactly their before values. The
   write never landed.
3. **Flip the clock to T0 + 60m**: the waiver expires and the blocker
   returns; the raw FAIL was visible the whole time.
4. **Click "Why a graph?"** — font blast radius, shared-root clusters and
   waiver flips as live Cypher; click any journey for its receipt.
5. **Read the proof table** below, then `make demo` / `make heal` /
   `make impact` locally.

| Claim | Number | Proof |
|---|---|---|
| Frozen eval (22 cases, hashed before fix-ranking) | **21/21** vs key coverage 8/21, flat lints 11/21 | [`eval/results.md`](eval/results.md) |
| Heal loop on GlobeCart | FAIL **7 → 0**, 0 regressions, original store untouched | [`docs/heal-pr-comment.md`](docs/heal-pr-comment.md) |
| Tests vs real Relate | **71 passed** (Cypher == oracle, rollback, parity) | [`docs/PROOFS.md`](docs/PROOFS.md) |
| WASM demo == Python gate | 29/29 rows match | `make verify-wasm`, [`docs/PROOFS.md`](docs/PROOFS.md) |
| Scale (synthetic catalog) | **5,000 keys × 4 locales / 32,000 journeys** gated (chunked Cypher), 345s wall, 342 MiB peak; 5,000-entry run 72s | [`docs/scale-proof-5000keys.json`](docs/scale-proof-5000keys.json), [`docs/scale-proof.json`](docs/scale-proof.json) |
| Demo video | 108.8s, Kokoro narration, burned captions | [`docs/assets/lipigate-demo.mp4`](docs/assets/lipigate-demo.mp4) |
| Real-catalog check (planted defects) | 82 PASS · 9 FAIL · 7 UNKNOWN, exit 1 | [`examples/real-catalog/`](examples/real-catalog/) |

## Use case

For coding agents preparing localization PRs, and the frontend/full-stack/
mobile release engineers and localization QA leads who review them.
The demo catalog is a synthetic global checkout app, "GlobeCart", in English,
Marathi, Hindi, Arabic and Polish. Traps it catches that flat checks miss:

- Marathi `cart.items_selected` has `one` but no `other`; count `2` selects
  `other` → FAIL, even though the key exists.
- Polish integer `1` selects `one`, but decimal `"1.0"` (visible fraction
  digit) selects `other`, which the translator omitted → FAIL.
- Arabic needs six categories; `11` needs `many`, `0` needs `zero`.
- The same Marathi string passes on Android (fallback hop 1 to Noto Sans
  Devanagari), fails on a minimal kiosk target with exact uncovered
  codepoints, and is UNKNOWN — never green — on an unprofiled OS font.
- A waiver suppresses a blocker only for its exact `build_sha`, while
  unrevoked and unexpired. Advancing the clock to expiry, switching build, or
  revoking brings the blocker back; the raw FAIL was never hidden.

Not machine translation, not translation-quality grading, and not full OS
typography certification: line breaking, clipping and bidi visual layout stay
`UNKNOWN / VISUAL_REVIEW`. PASS always means "CLDR plural + target cmap
chain" (see `docs/CLAIMS.md`).

## For coding agents & CI

Four surfaces, one gate:

- **Agent skill** — [`skills/lipigate/SKILL.md`](skills/lipigate/SKILL.md):
  install it into Claude Code, Cursor, or Codex and your agent gates every
  translation change itself — receipt first, rehearse fixes, apply only
  `VERIFIED_NO_REGRESSION`, never override UNKNOWN. Original skill,
  inspired by the composable-skills pattern (see
  [`skills/lipigate/README.md`](skills/lipigate/README.md) for credits).
- **MCP server** — `make mcp` (stdio JSON-RPC, no new deps). Tools:
  `lipigate_gate`, `lipigate_explain`, `lipigate_waivers`,
  `lipigate_rehearse`. Rehearsal always rolls back; there is deliberately
  no apply tool — an agent can prove a fix, a human commits it. Point your
  agent's MCP config at `python -m lipigate.cli mcp` and it can ask
  "is this localization PR safe to merge?" and get path receipts back.
- **Heal loop** — `make heal` iteratively ranks candidate fixes by
  transactional rehearsal, applies the best verified no-regression fix to
  a **copy** of the store, and repeats. On GlobeCart: **19 PASS · 7 FAIL ·
  1 WAIVED · 2 UNKNOWN → 27 PASS · 0 FAIL · 0 WAIVED · 2 UNKNOWN** in
  7 verified fixes, original store untouched, with a PR-comment markdown
  report (`--pr-comment heal.md`, `--json`, `--out-db healed.rl`, `--patch heal.patch`).
  Heal also **generates missing-variant skeleton fixes** from Babel CLDR
  categories (`TODO_TRANSLATE` placeholders — it never invents a translation),
  rehearses them like curated fixes, and emits the actual variant **patch diff**
  in the PR comment.
  UNKNOWNs are reported for a human, never laundered into PASS.
- **GitHub Action** — `action.yml` (composite) gates a PR and puts the
  gate + heal report in the job summary. Copy
  [`examples/github-action.yml`](examples/github-action.yml) into your repo.

### Adoption quickstarts (real output)

MCP config for your coding agent (Claude Code / Cursor style):

```json
{"mcpServers": {"lipigate": {"command": ".venv/bin/lipigate", "args": ["mcp"]}}}
```

Run it from the repo root after `make setup` (the CLI is installed into
`.venv/bin`); from elsewhere use the absolute path to `.venv/bin/lipigate`.

One real tool call — `lipigate_explain` on the Polish decimal trap
(structured content, trimmed):

```json
{"journey_id": "j-pl-1_0-web", "locale": "pl", "category": "other",
 "target": "web-latin", "variant_id": null, "raw_status": "FAIL",
 "reason_code": "PLURAL_VARIANT_MISSING", "sample": "1.0",
 "key": "billing.credits_left",
 "font_chain": [{"font": "tiny-latin", "hop": 0},
                {"font": "noto-sans", "hop": 1}]}
```

GitHub Action in your app repo
([`examples/github-action.yml`](examples/github-action.yml)):

```yaml
name: LipiGate
on: [pull_request]
jobs:
  translations:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Eren-dotcom/lipigate@main
        with:
          catalog-dir: locales
          target: android-inapp
          fail-on-unknown: "false"
```

The heal report it posts (excerpt; full artifact:
[`docs/heal-pr-comment.md`](docs/heal-pr-comment.md)):

```markdown
Gate before: **BLOCKED** — 19 PASS · 7 FAIL · 1 WAIVED · 2 UNKNOWN
Gate after: **REVIEW** — 27 PASS · 0 FAIL · 0 WAIVED · 2 UNKNOWN
1. `FIX-add-mr-other` (ADD_VARIANT) — restores j-mr-0-android, j-mr-2-android
...
- `j-mr-notif-2-desktop` — UNKNOWN · `UNPROFILED_FONT`  (still needs a human)
```

## Use it on your own catalog

```bash
PYTHONPATH=src .venv/bin/python -m lipigate.cli check path/to/locales --target android-inapp
```

Input is a directory of `{locale}.json` files, each a flat
`key -> ICU MessageFormat pattern` object. LipiGate builds a journey per
key/locale/sample count (`0, 1, 2, 3, 11, 100, "1.0"` for plural keys),
seeds a throwaway Relate store with the same fonts, target fallback chains
and Cypher as the demo, and prints PASS/FAIL/UNKNOWN with the failing hop
per journey. Exit 1 when blocked, so it drops straight into CI
(`--json`, `--fail-on-unknown` available). Targets: `android-inapp`,
`web-latin`, `linux-kiosk-min`, `desktop-os-auto` (unprofiled → UNKNOWN).

Try the planted-defect sample in
[`examples/real-catalog/`](examples/real-catalog/) (en/mr/pl/ar) — real
output, exit 1:

```text
$ PYTHONPATH=src .venv/bin/python -m lipigate.cli check examples/real-catalog --target android-inapp
FAIL     billing.credits    pl   sample=1.0   cat=other   PLURAL_VARIANT_MISSING
FAIL     cart.items         mr   sample=2     cat=other   PLURAL_VARIANT_MISSING
FAIL     orders.units       ar   sample=11    cat=many    PLURAL_VARIANT_MISSING
UNKNOWN  home.offer         en   sample=0     cat=other   ICU_UNSUPPORTED
{'PASS': 82, 'FAIL': 9, 'WAIVED': 0, 'UNKNOWN': 7, 'verdict': 'BLOCKED'}  target=android-inapp
```

82 PASS · 9 FAIL · 7 UNKNOWN — Marathi missing `other`, the Polish
`"1.0"` trap, Arabic missing `zero`/`two`/`many`, nested `select` failing
closed to UNKNOWN. Switch `--target linux-kiosk-min` and the same catalog
also fails on glyph-chain gaps.

## Why a graph? Impact traversals

Flat files can list strings; they cannot answer what breaks when a shared
node changes. `queries/impact.cypher` (CLI: `make impact`, demo panel:
"Why a graph?") runs three load-bearing traversals over the same graph:

- **Font blast radius** — if a font drops from every fallback chain, which
  journeys break (the font is the *sole cmap coverer* of a required
  codepoint)? On GlobeCart: dropping `noto-sans` breaks 4 of its 26
  dependent journeys (Polish `ł/ś/ó` on web-latin), `noto-arabic` breaks 4
  of 16, while dropping `noto-deva` breaks **0 of 16** — later chain fonts
  redundantly cover Devanagari, so the graph proves the drop is safe.
- **Shared-root clustering** — 8 raw-FAIL journeys collapse to 6 root-cause
  nodes: one missing Marathi `other` variant blocks 2 journeys, one kiosk
  font chain (`linux-kiosk-min` + `tiny-latin`) blocks Arabic and Marathi
  journeys on different screens. Fix the root, fix the cluster.
- **Waiver lineage** — `W-mr-cart` flips `j-mr-2-android` WAIVED → FAIL at
  its expiry instant (T0+3600s); the expired and wrong-build waivers
  already flipped. No other verdict depends on a waiver.

## Transactions as an agent-safety primitive

The pattern LipiGate is built on: **an agent may propose any write, but it
lands only after a transaction proves it.** Rehearsal runs the mutation
inside `autocommit=False`, re-runs the full Cypher gate plus an independent
oracle, requires zero rank regressions (PASS < WAIVED < UNKNOWN < FAIL),
then rolls back — the receipt proves counts and verdicts are identical
afterwards. MCP deliberately exposes no apply tool: agents prove, humans
commit. The same primitive powers the heal loop's fix ranking.

## How it uses Relate

- **Mode: single file** — `data/lipigate.rl`, committed to this repo.
- **Why this mode:** one small, portable, inspectable artifact judges can open
  read-only with no server, signup or API key; embedded zero-server gate for
  CI; atomic single-writer transactions for fix rehearsal. Connections are
  short-lived (open → run → close per CLI/API call) under an in-process
  threading lock, because an open `.rl` writer blocks even same-process
  read-only opens and connections are thread-bound. (The lock serializes
  threads in one process only; separate processes rely on Relate's own
  file locking.)
- **What the graph models:** probes extract atomic facts (ICU parse, Babel
  CLDR category per concrete sample, fontTools cmap codepoint lists);
  parameterized Cypher owns the joins. Nodes: `Release`, `Journey`, `Screen`,
  `MessageKey`, `MessageVariant`, `Locale`, `PluralCategory`, `SampleInput`,
  `RuntimeTarget`, `Font`, `Finding`, `Codepoint` (uncovered witnesses only),
  `Waiver`, `Fix` — each with a `UNIQUE` constraint on its logical id.
  Edges: `INCLUDES`, `ON_SCREEN`, `USES_KEY`, `HAS_VARIANT`, `FOR_LOCALE`,
  `NEEDS_CATEGORY`, `WITH_SAMPLE`, `ON_TARGET`, `PRIMARY_FONT`,
  `FALLBACK_TO {target_id, rank}`, `ABOUT_JOURNEY`, `UNCOVERED_CP`, `WAIVES`.
- **Core Cypher:** `queries/gate_journeys.cypher` (connected gate; the
  `[null]` UNWIND guard keeps missing-variant and empty-text journeys from
  silently dropping), `queries/waiver_audit.cypher` (ACTIVE / EXPIRING_SOON /
  EXPIRED / WRONG_BUILD / REVOKED with `$now_unix` + `$build_sha` parameters),
  `queries/explain_path.cypher`, `queries/impact.cypher` (blast radius /
  shared roots / waiver flips), `queries/inspect.cypher`,
  `queries/schema.cypher`. Fix rehearsal runs the mutation inside
  `autocommit=False`, re-runs the gate plus an independent Python oracle,
  requires that no journey worsens (rank PASS < WAIVED < UNKNOWN < FAIL;
  a fix that changes nothing is `REJECTED_NO_EFFECT`), then rolls back.
  Apply re-reads its baseline inside the transaction and commits only a
  verified fix; any exception rolls back before propagating.

## Setup and run

Requires Python 3.11+. No API keys, no network after install.

```bash
make setup        # venv + pinned requirements.lock
make demo         # S1-S6 walkthrough against the committed store
make test         # pytest against real Relate
make eval         # frozen evaluation -> eval/results.md
make serve        # one-page UI at http://127.0.0.1:8765/
make inspect      # store counts
make heal         # agent repair loop on a copy -> zero FAIL + PR report
make impact       # why a graph: blast radius / shared roots / waiver flips
make mcp          # MCP stdio server for coding agents
make static-demo  # rebuild docs/demo/ (live WASM + snapshot fallback)
make verify-wasm  # node: WASM gate rows == Python gate rows
```

Or directly:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.lock && .venv/bin/pip install -e . --no-deps
.venv/bin/lipigate gate                                      # exit 1: BLOCKED
PYTHONPATH=src .venv/bin/python -m lipigate.cli gate         # same, no install
PYTHONPATH=src .venv/bin/python -m lipigate.cli explain j-pl-1_0-web
PYTHONPATH=src .venv/bin/python -m lipigate.cli waivers --now-unix 1796923800
PYTHONPATH=src .venv/bin/python -m lipigate.cli rehearse FIX-add-mr-other
PYTHONPATH=src .venv/bin/python -m lipigate.cli seed        # rebuild data/lipigate.rl
```

Exit codes (gate/check/heal): `0` = not blocked (CLEAR/REVIEW — UNKNOWN
and WAIVED still need a human), `1` = BLOCKED (the gate ran; findings
printed — not a crash; `make gate` wraps this as make Error 1),
`2` = tool/usage error.

Expected demo result: gate `PASS 19 · FAIL 7 · WAIVED 1 · UNKNOWN 2 ·
BLOCKED`; `FIX-add-mr-other` rehearsal `VERIFIED_NO_REGRESSION` restoring
`j-mr-0-android` and `j-mr-2-android` with the store unchanged after
rollback; a primary-font swap that breaks Arabic is `REJECTED_REGRESSION`.

## Where the data lives

- `data/lipigate.rl` — committed single-file Relate store (207 nodes,
  441 relationships), inspectable read-only; rebuild deterministically with
  `make seed` from the canonical sources below (a test asserts the rebuilt
  store's canonical dump equals the committed one).
- `data/catalog.json` — synthetic GlobeCart catalog: screens, keys/ICU
  variants, locales, targets + fallback chains, journeys, waivers, fixes.
- `fonts/` — unmodified OFL Noto Sans / Devanagari / Arabic + `fonts/OFL/`
  notices + generated TinyLatin/TinySymbols test fonts; SHA256 pinned in
  `fonts/manifest.json`.
- `eval/frozen_cases.json` (+ `.sha256`) — 22 frozen cases;
  `eval/results.md` / `eval/out/results.json` — generated evaluation output.
- `queries/*.cypher` — the exact parameterized queries the code runs.
- `docs/demo/` — GitHub Pages-ready live demo: vendored
  `@relate/relate-wasm` 1.6.0 (Apache-2.0, hashes in
  `docs/demo/vendor/relate-wasm/VENDOR.json`), `seed.cypher` exported from
  the committed store (font codepoints trimmed to the variant-referenced
  set; `cmap_count` keeps the true count), snapshot fallback payload.
- `examples/real-catalog/` + `examples/github-action.yml` — planted-defect
  catalog and CI wiring for your own repo.

## Evaluation

Provenance, exactly: `eval/frozen_cases.json` holds **22 cases**, SHA256
`99c1078bbfb602bbb144f4513b31bca20d7eb8a191dcbedc11af9632df430bb8`
(recorded in `eval/frozen_cases.sha256`, frozen before fix-ranking work;
`make proofs` re-verifies the hash). Cases F01–F20 are journey cases —
F16 carries two journeys, so they yield **21 scored journey instances**;
that is the 21 in 21/21, not 21 of 22. F21 (uharfbuzz shaping smoke:
TinyLatin shapes Devanagari to `.notdef`, Noto Sans Devanagari does not)
and F22 (regressing-fix rehearsal rejected, rollback restores store) are
separate pass/fail checks reported below the table, not in the 21.
Baseline scope: B0/B1 are deliberately simple reference baselines
implemented in `eval/run_eval.py` (key-presence; flat completeness +
primary-font cmap lints) — they stand in for common CI checks, they are
not commercial tools and no claim is made about any vendor. Fixtures are
authored engineering cases verified by an independent CLDR/cmap oracle —
not real-world defect prevalence. Full misses in `eval/results.md`
(generated by `make eval`):

| Method | Exact effective | False CLEAR | False BLOCK | UNKNOWN |
|---|---:|---:|---:|---:|
| B0 key coverage | 8/21 | 9 | 0 | 0 |
| B1 flat lints | 11/21 | 0 | 6 | 0 |
| **B2 LipiGate** | **21/21** | **0** | **0** | **2** |
| ablation no_fallback | 15/21 | 0 | 6 | 2 |
| ablation no_plural | 12/21 | 7 | 0 | 2 |
| ablation static_waivers | 17/21 | 4 | 0 | 2 |
| ablation no_unknown | 19/21 | 0 | 0 | 0 |

B0 clears every trap whose key merely exists. B1 catches incomplete catalogs
statically but false-blocks journeys a fallback chain covers and cannot see
sample-specific categories or waiver build/expiry/revocation. Each ablation
removes one connected edge family and reintroduces its misses. Cypher gate
latency is a median of ~58 ms over 20 runs on the committed store.

## Limits and honesty

- Supported ICU subset only (simple messages + one plural block); nested
  `select`/`selectordinal`, `offset:` and exact `=N` selectors fail closed
  to UNKNOWN.
- PASS is scoped to **cmap coverage** (fontTools `getBestCmap()` codepoint
  presence in the target fallback chain) + CLDR plural category. It does
  not prove correct shaping: conjuncts, reordering and mark placement can
  still be wrong with full cmap coverage. The one shaping check that
  exists is the F21 uharfbuzz smoke probe (`.notdef`/gid-0 detection on
  one Devanagari string, TinyLatin vs Noto Sans Devanagari) — a smoke
  test, not a shaping certification. Visual layout/clipping/bidi are
  UNKNOWN / VISUAL_REVIEW.
- Relate notes: single-level transactions (no savepoints), optimistic
  conflict detection without write-skew detection — rehearsals are serialized
  by an in-process threading lock (not across processes) and Apply re-reads
  its baseline inside the transaction.

## Disclosures

New work started 2026-12-10 for the Relate by Neo4j hackathon. AI coding
assistance disclosure: `AI_USAGE.md`. Third-party licenses (Relate, Babel/
CLDR, fontTools, HarfBuzz, OFL Noto fonts): `THIRD_PARTY_NOTICES.md`.
Project code: MIT (`LICENSE`).
