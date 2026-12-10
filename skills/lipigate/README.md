# LipiGate skill (draft)

An agent skill that teaches a coding agent to gate translation changes
with LipiGate before merging: run the gate, read the path receipt,
rehearse fixes in a transaction, apply only verified fixes, and treat
UNKNOWN as a block. Original wording throughout; patterns borrowed from
the repos in the table below, no text copied.

## Install

A skill is a folder containing `SKILL.md`. Copy this folder (rename it
`lipigate`, matching the frontmatter `name`) into your agent's skills
directory:

| Agent | Project-level | User-level |
|---|---|---|
| Claude Code | `.claude/skills/lipigate/` | `~/.claude/skills/lipigate/` |
| Cursor | `.cursor/skills/lipigate/` | `~/.cursor/skills/lipigate/` |
| Codex | `.agents/skills/lipigate/` | `~/.agents/skills/lipigate/` |

Then wire up the tools the skill calls, either MCP:

```json
{ "mcpServers": { "lipigate": { "command": "lipigate", "args": ["mcp"] } } }
```

or the CLI (`lipigate gate|explain|waivers|rehearse|heal|check`) on
PATH. The skill triggers on catalog/locale/font edits and on phrases
like "check translations" or "will this render".

## Inspirations and licenses

Ideas only; every line of `SKILL.md` is original. Star counts verified
via GitHub search on 2026-12-10 (see RESEARCH.md).

| Source | Stars | License | Pattern borrowed |
|---|---|---|---|
| mattpocock/skills | 344,027 | MIT (secondary sources; GitHub search API returned no license) | Small composable skills; description frontmatter that declares when to auto-fire |
| obra/superpowers | 335,763 | MIT (secondary sources) | Workflow as a sequence with verification gates before claiming done |
| anthropics/skills | 206,564 | Per-skill, many Apache-2.0; no root license | The SKILL.md format itself: folder + YAML frontmatter, progressive disclosure |
| DietrichGebert/ponytail | 208,199 | MIT (verified in local clone) | Smallest-change ladder, "never cut" list, end-of-reply risk note |
| addyosmani/agent-skills | 123,883 | MIT (secondary sources) | Quality gates in a spec-to-ship lifecycle |
| relatedb/relate | 788 | Not verified here | Agent skill as distribution: install a skill so the agent uses the tool unprompted |
| multica-ai/andrej-karpathy-skills | ~236k (secondary) | None listed — flagged, nothing borrowed | Nothing; listed to show it was checked and skipped for license reasons |
