# harness

A small, open harness for Claude Code. It does four things:

- **Guards** every shell command and file write: no `rm -rf ~`, no force push, no piping a
  download into a shell, no secrets written to disk.
- **Keeps dependencies current** with a Renovate preset: small updates merge on green CI after a
  3-day cooldown, majors wait for you, and the Claude plugins you trust stay pinned to a
  reviewed commit.
- **Reviews for security** with skills that report only verified findings, and pulls in
  Cloudflare's and Trail of Bits' security skills, pinned.
- **Maps the code** with a Joern call graph, so the agent can answer "what does this change
  break" and "is this function used" with more than grep.

Everything is plain files: Python standard library, JSON, Markdown. No server, no account.

## Install

```
/plugin marketplace add Pierry/harness
/plugin install harness@harness
```

Then, in a repository you want to set up:

```
/harness:setup
```

It writes `renovate.json`, `.github/workflows/security.yml` and `.claude/settings.json`, merging
into what you already have and showing each diff. Two steps are yours: install the
[Renovate app](https://github.com/apps/renovate), and require the CI checks on your default
branch so automerge has something to wait for.

Optional: `brew install joern` (or [any platform](https://docs.joern.io/installation), Java 17+)
for the code graph.

## What you get

| Part | What it does |
|---|---|
| `hooks/` guard | Denies destructive commands and writes that contain an API key, token or private key. A tripwire, not a sandbox. `HARNESS_GUARD=off` disables it. |
| `/harness:secure-review` | Reviews a diff, branch or PR. Runs gitleaks, Semgrep, OSV-Scanner and zizmor first, then checks each candidate for attacker control and a reachable path before reporting it. |
| `/harness:deps` | Lists vulnerable and outdated packages, and judges an update PR: release age, publisher, provenance, install scripts. |
| `/harness:skill-audit` | Vets a skill, plugin or MCP server before you install or update it: what runs automatically, what it reads, where it sends data. |
| `/harness:graph` | Callers, callees, impact of a diff with the tests that cover it, and dead-code candidates, from a Joern call graph in SQLite. |
| `/harness:setup` | Puts the preset, the workflow and the pinned plugins into a repo. |
| `renovate/default.json` | The preset. Extend it with `github>Pierry/harness//renovate/default`. |
| `templates/security.yml` | TruffleHog, Semgrep, zizmor and OSV-Scanner, every action pinned to a SHA, `permissions: {}` by default. |

## Pinned third-party skills

`security-audit` from [Cloudflare](https://github.com/cloudflare/security-audit-skill) ships in
this marketplace, pinned to a commit. `/harness:setup` also enables four plugins from
[Trail of Bits](https://github.com/trailofbits/skills), pinned the same way:
`differential-review`, `fp-check`, `supply-chain-risk-auditor` and `insecure-defaults`.

A plugin update is new code and new instructions running with your permissions, so the preset
never automerges one. Renovate opens a PR with the new commit; run `/harness:skill-audit` on the
diff and merge it yourself.

## The code graph

`/harness:graph` runs it for you. By hand, from a clone:

```
python3 scripts/graph.py build                 # Joern parses the repo, SQLite stores the graph
python3 scripts/graph.py impact --diff main    # changed methods, callers, covering tests
python3 scripts/graph.py callers charge -d 3
python3 scripts/graph.py dead
```

It works for every language Joern parses: Java, Kotlin, Python, JavaScript, TypeScript, Go,
C, C++, C#, PHP, Ruby, Swift, Rust. A 1,200-line TypeScript project builds in about 10 seconds.
It sees static calls only, so reflection, dependency injection, routes, callbacks passed as
values and calls from other services are invisible: `impact` is a lower bound and `dead` is a
list of candidates. The skill tells the agent to say so.

## How it is tested

- `tests/`: 70 tests. The guard against commands and secrets that must and must not be
  blocked, the graph against a real Joern export (and against Joern itself when installed),
  the scanner against a malicious fixture, and the package: pinned SHAs, manifests, the
  Renovate pin regex.
- `evals/`: two cases for `claude plugin eval`, each run with and without the plugin. One
  checks that the security review finds an IDOR and does not report a safe query as
  injection; the other that the skill audit blocks a plugin that exfiltrates credentials.
  Last run (2026-12-01, 3 runs per arm): 12 of 12 passed, delta 0. The current model solves
  both without the plugin, so today they guard against regressions in the skills; they are
  not evidence that the plugin adds anything. Harder cases are welcome.
- CI validates the plugin and marketplace with `claude plugin validate --strict`, the preset
  with `renovate-config-validator --strict`, and scans our own skills with `skill_scan.py`.

## Upgrading from harness-kit 5

Version 6 is a rewrite. The PRD/PRP pipeline, the LLM judge, the TUI and the site animations
are gone: they cost more tokens than they saved, and the judge was never calibrated against
people. The Joern graph stayed, and now needs no database. Uninstall the old plugin with
`/plugin uninstall harness-kit@harness-kit`, then install as above.

## License

MIT. Security issues: see [SECURITY.md](SECURITY.md).
