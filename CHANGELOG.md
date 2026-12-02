# Changelog

## 6.2.0 (2026-12-02)

Added
- Codex support: `install.sh` puts every skill in `~/.agents/skills/harness-*` (so `$harness-pr-risk`
  works in Codex and any agent that reads that folder) and adds the guard as a `PreToolUse` hook
  in `~/.codex/hooks.json`, keeping existing hooks. `--no-hook` and `--uninstall` included.
- The guard reads Codex `apply_patch` edits and blocks patches that add a secret.

Changed
- Site: static terminal results, one red or green line per card, a PR risk card, PNG link preview.

## 6.1.0 (2026-12-02)

Added
- `pr-risk` skill: rates a pull request Rare, Low, Medium, High, Critical or No-go and explains
  it in five plain lines, grounded in a NIST SP 800-53 Rev 5 control and NVD data.
- `scripts/nist.py`: looks up SP 800-53 controls in NIST's OSCAL catalog (pinned commit, cached
  in `.harness/nist/`) and CVEs in the NVD API, with CVSS, CWE and CISA KEV status.
- Eval `pr-risk-rates-idor`.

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
