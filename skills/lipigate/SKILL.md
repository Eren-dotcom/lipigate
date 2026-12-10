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
  plainly and stop. An unrun gate is not a passing gate.

## Tools

MCP (preferred, read-only except rehearsal which rolls back):
`lipigate_gate`, `lipigate_explain`, `lipigate_waivers`,
`lipigate_rehearse`. There is deliberately no apply tool: applying a
verified fix is a normal code change a human can review in the diff.

CLI equivalents: `lipigate gate`, `lipigate explain <journey>`,
`lipigate waivers`, `lipigate rehearse <fix>`, `lipigate heal` for a
ranked repair plan with a PR comment, `lipigate check <catalog-dir>`
for a real catalog outside the demo store.
