---
name: lipigate
description: >
  Release gate for translations. Before merging any change that touches
  message catalogs, locale files, plural forms, fonts, or fallback chains,
  run the LipiGate gate, read the path receipt, rehearse fixes in a
  transaction, and apply only verified fixes. Use when editing i18n/l10n
  files, adding a locale, changing fonts, or when the user says "lipigate",
  "check translations", "will this render", or "is this safe to ship".
license: MIT
---

# LipiGate

100% translated is not renderable. A key can exist in every locale and
still break at checkout: a missing plural category, a decimal that picks
a different CLDR category than the integer, a glyph no font in the
fallback chain covers, a waiver that expired for this build. LipiGate
traces screen -> message key -> plural variant -> font chain -> waiver
in a Relate graph and returns PASS, FAIL, WAIVED, or UNKNOWN with a
receipt. Your job: never merge a translation change on hope.

## Zero to gate (fresh repo)
```bash
git clone https://github.com/Eren-dotcom/lipigate && cd lipigate
make setup          # venv + locked deps + `lipigate` CLI in .venv/bin
.venv/bin/lipigate gate
.venv/bin/lipigate check path/to/catalogs   # your own {locale}.json files
```
Exit codes: 0 = CLEAR/REVIEW, 1 = BLOCKED (findings, not a crash), 2 = tool error. `make gate` wraps exit 1 as make Error 1.
No `make`? Same thing by hand:
`python3 -m venv .venv && .venv/bin/pip install -r requirements.lock && .venv/bin/pip install -e . --no-deps`,
then `.venv/bin/lipigate gate` (or `PYTHONPATH=src .venv/bin/python -m lipigate.cli gate`).
MCP (stdio) config, run from the repo root after `make setup`:
```json
{"mcpServers": {"lipigate": {"command": ".venv/bin/lipigate", "args": ["mcp"]}}}
```

## When this fires

- Any edit to message catalogs, `.po`/`.json`/`.arb`/`.strings` locale
  files, ICU MessageFormat patterns, or plural/select branches.
- Adding a locale, a screen, a runtime target, or a font; changing font
  fallback order.
- A PR that claims "translations complete" based on key coverage alone.
- Before tagging a release that ships new or changed strings.

Not for: copywriting, tone, or translation quality. LipiGate checks
renderability, not whether the words are good.

## The workflow

1. **Gate first.** Call `lipigate_gate` (MCP) or run `lipigate gate`.
   No gate run, no merge claim. Report the counts exactly as returned:
   PASS / FAIL / WAIVED / UNKNOWN and the overall verdict.
2. **Read the receipt, not the summary.** For every FAIL or UNKNOWN,
   call `lipigate_explain` on that journey and quote the broken hop:
   which screen, key, locale, category, target, and the exact uncovered
   codepoints or missing variant. A verdict without its path is a guess.
3. **Check waivers before trusting WAIVED.** Call `lipigate_waivers`.
   A waiver counts only for its exact build and before its expiry.
   Expired, revoked, or wrong-build means the FAIL is live again.
4. **Rehearse every fix.** Call `lipigate_rehearse` (it always rolls
   back). Apply a fix only when the rehearsal returns
   `VERIFIED_NO_REGRESSION`. `REJECTED_REGRESSION` and
   `REJECTED_NO_EFFECT` mean stop and rethink, not "apply anyway".
5. **Re-gate after applying.** The after-counts must come from a fresh
   gate run, never from arithmetic on the before-counts.
6. **Report proof.** End with: before counts, fixes applied with their
   rehearsal verdicts, after counts, and anything still UNKNOWN.

## Hard rules

- **UNKNOWN is a block, not a pass.** It means the gate cannot prove
  renderability (unprofiled target, unsupported ICU, missing glyph
  data). Never override it, never average it away, never describe it
  as "probably fine". Surface it and name what would resolve it.
- **Never invent a translation to make the gate green.** Missing plural
  forms get flagged for a human translator. A fabricated string that
  passes cmap checks is worse than a FAIL.
- **Never widen a waiver to silence a FAIL.** Waivers are build-scoped
  and expiring by design. Extending one is a human decision.
- **Key coverage is not evidence.** "All keys present" says nothing
  about plural categories or glyph coverage. Only gate output counts.
- **Decimals are not integers.** `1` and `1.0` can select different
  CLDR categories (Polish is the classic trap). Check the lexeme the
  app actually formats, not the numeric value.

## Smallest fix first

When several fixes could clear a FAIL, take the first that rehearses
clean:

1. Add the one missing plural variant a translator already provided.
2. Point the screen at a font chain that already covers the glyphs.
3. Add one fallback edge to a font already bundled.
4. Bundle a new font (size cost: name it).
5. Restructure the message or screen (last resort, human review).

Fix the root hop the receipt names. Do not patch every journey that
shares a key when one variant or one fallback edge clears them all,
and do not touch journeys the gate already passes.

## Verification before you claim done

- Gate re-run after the fix, counts pasted, verdict quoted.
- Each applied fix has a `VERIFIED_NO_REGRESSION` rehearsal receipt.
- UNKNOWN count is zero, or each UNKNOWN is listed with its cause and
  the human decision it needs.
- If you could not run the gate (no store, no MCP, no CLI), say so
  plainly. An unrun gate is not a passing gate — then do the manual
  audit below and report it as UNVERIFIED, never as PASS.

## UNKNOWN routing — who decides what

UNKNOWN is a block with a named owner. Route it, don't override it:

| Reason | Meaning | Exact human decision needed |
|---|---|---|
| `UNPROFILED_FONT` | Target's font chain has no profiled font file (e.g. `desktop-os-auto`/`system-auto`), so cmap coverage is unprovable | Platform owner: profile the target (name the real font files + fallback order and seed them) or accept the risk in writing for this build — an agent cannot guess OS fonts |
| `ICU_UNSUPPORTED` | Pattern uses ICU syntax the probe can't parse (e.g. nested select inside plural) | i18n owner: rewrite the pattern into supported plural/select branches, or add probe support + tests — until then renderability is unproven |
| visual/layout | PASS covers CLDR category + cmap chain only, never shaping/line-breaking | Design/QA: screenshot review on the real target |

## Real catalogs: `check` vs rehearsal

`lipigate check <dir>` is stateless: it synthesizes journeys from your
`{locale}.json` files, seeds a throwaway store, gates, and discards it.
No waivers, no fixes, nothing persisted — safe on any catalog, exit 1 =
FAILs found. Rehearsal/heal need a seeded store with fix candidates
(`data/lipigate.rl` + catalog fixes): they prove a candidate fix inside
a transaction and roll back. So on a real catalog: `check` finds the
defects, a human/translator supplies the fix as a normal diff, `check`
re-gates it. Do not claim a real-catalog fix was "rehearsed" unless it
ran against a seeded store.

## Fallback manual audit (gate cannot run)

Only when CLI/MCP/store are genuinely unavailable. Label every finding
UNVERIFIED and still block the merge on anything you cannot prove:

1. For each changed key/locale, list the CLDR plural categories for
   that locale (Babel/CLDR data) and diff against the variants present
   — include decimal lexemes (`1.0`), not just integers.
2. For each variant, list its non-ASCII codepoints and check them
   against the target font chain's cmap by hand (fontTools if present).
3. Flag nested/unsupported ICU, missing locales, and any waiver whose
   build/expiry you cannot verify — each is UNKNOWN, i.e. a block.
4. Report: what you checked, what you could not, and the exact command
   (`make setup && .venv/bin/lipigate gate`) that would settle it.

## Tools

MCP (preferred, read-only except rehearsal which rolls back):
`lipigate_gate`, `lipigate_explain`, `lipigate_waivers`,
`lipigate_rehearse`. There is deliberately no apply tool: applying a
verified fix is a normal code change a human can review in the diff.

CLI equivalents: `lipigate gate`, `lipigate explain <journey>`,
`lipigate waivers`, `lipigate rehearse <fix>`, `lipigate heal` for a
ranked repair plan with a PR comment, `lipigate check <catalog-dir>`
for a real catalog outside the demo store.
