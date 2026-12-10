# LipiGate 108s demo script (arena.ai draft, QA-corrected)
Narration ~260 words ≈ 105s. Record 1080p, zoom 125-140%.
0-10 Hook: "100% translated, CI green, checkout still breaks in Marathi, Polish and Arabic. This is LipiGate."
10-25 Live demo: Relate WASM in browser, one graph file, no server, no key, nothing to install.
25-50 Gate: Marathi missing "other"; Polish "1.0" is not 1; Arabic "many" missing; kiosk glyph gap with exact U+ codepoints (U+0906 U+091A U+0924 U+0928 ...); unprofiled font UNKNOWN, never green.
50-65 Waiver: active at T0, expires T0+60m, blocker returns, raw FAIL visible throughout.
65-85 Heal: rehearse fixes in transaction, regressing fix rejected, verified fixes applied, PR comment FAIL 7 -> 0.
85-100 Eval 21/21 vs 8/21 vs 11/21; MCP tools for coding agents.
100-108 Close: git clone https://github.com/Eren-dotcom/lipigate && make demo; README quickstart.
