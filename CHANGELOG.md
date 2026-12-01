# Changelog

## 6.0.0 (2026-12-01)

A rewrite around what kept paying off. The plugin is now `harness@harness`.

Added
- `guard.py` PreToolUse hook: denies destructive commands and writes that contain secrets.
- Renovate preset `renovate/default.json`: 3-day cooldown, grouped automerge for patch and
  minor, SHA-pinned actions, weekly lockfile refresh, reviewed PRs for pinned Claude plugins.
- `templates/security.yml`: TruffleHog, Semgrep, zizmor, OSV-Scanner.
- Skills: `setup`, `secure-review`, `deps`, `skill-audit`, `graph`.
- `skill_scan.py`: static scan of a skill or plugin before installing it.
- Cloudflare `security-audit` in the marketplace, pinned to a commit.
- Evals for `claude plugin eval`.

Changed
- The Joern code graph now stores into SQLite (standard library) instead of FalkorDB and
  Graphiti, works on any language Joern parses, and answers `impact` from a git diff.

Removed
- The PRD, PRP, plan, dev, test and PR pipeline, its agents, sensors and LLM judge.
- The TUI cockpit, the Remotion demo, the wiki and its translations, the brief builder and
  the animated site.
