<p align="center">
  <img src="docs/assets/logo.svg" width="88" alt="harness logo">
</p>

<h1 align="center">harness</h1>

<p align="center">
  <b>Safety rails for Claude Code.</b><br>
  Stop the destructive command, keep secrets off disk, keep dependencies current, and know the security risk of a pull request before you merge it.
</p>

<p align="center"><a href="https://pierry.github.io/harness/">Website</a> · <a href="#install">Install</a> (Claude Code, Codex) · <a href="#pr-risk">PR risk</a> · <a href="CHANGELOG.md">Changelog</a></p>

<p align="center">
  <a href="https://github.com/Pierry/harness/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Pierry/harness/ci.yml?branch=main&label=ci" alt="ci"></a>
  <a href="https://github.com/Pierry/harness/actions/workflows/security.yml"><img src="https://img.shields.io/github/actions/workflow/status/Pierry/harness/security.yml?branch=main&label=security" alt="security"></a>
  <a href="https://github.com/Pierry/harness/releases"><img src="https://img.shields.io/badge/version-6.2.0-111113" alt="version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-111113" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-4ADE80" alt="Claude Code plugin">
</p>

<p align="center">
  <img src="docs/assets/demo.svg" width="760" alt="The guard blocking a force push and a secret, the graph listing what a change affects, and Renovate PRs">
</p>

## The problem

An agent runs commands with your permissions. One bad `rm`, one force push or one API key pasted into a file is enough to lose work or leak a credential. Meanwhile dependencies drift, and the newest release of a package is exactly where supply-chain attacks land, usually caught within days. The skills and plugins you install change under you too. And when a pull request is ready, nobody can say in plain words how risky it is to merge.

harness is one plugin that handles all of it, with plain files and no server.

## Install

Claude Code:

```
/plugin marketplace add Pierry/harness
/plugin install harness@harness
/harness:setup
```

`/harness:setup` adds `renovate.json`, a security workflow and pinned plugins to your repo, showing every diff. Then install the [Renovate app](https://github.com/apps/renovate) and require CI on your default branch.

Codex (or any agent that reads `~/.agents/skills`): download the installer, read it, run it.

```
curl -fsSLO https://raw.githubusercontent.com/Pierry/harness/v6.2.0/install.sh
sh install.sh
```

It installs the skills as `$harness-pr-risk`, `$harness-secure-review` and so on, and adds the guard to `~/.codex/hooks.json` without touching your other hooks. Open `/hooks` in Codex once to trust it. `sh install.sh --no-hook` skips the guard, `--uninstall` removes everything. Piping it straight into `sh` works too, but the guard itself blocks that pattern for a reason.

## What you get

| | |
|---|---|
| **Guard** | Blocks `rm -rf ~`, force push, `git reset --hard`, downloads piped into a shell, credential uploads, and any write containing an API key, token or private key. |
| **Safe updates** | Renovate preset: patch and minor merge on green CI after a 3-day cooldown, majors wait for you, security fixes skip the wait, actions pinned to SHAs. |
| **Pinned skills** | Cloudflare's and Trail of Bits' security skills, locked to a reviewed commit. Updates arrive as a PR, never automerged. |
| **Security CI** | TruffleHog, Semgrep, zizmor and OSV-Scanner. No account, no token. |
| **PR risk** | `/harness:pr-risk 123` rates a pull request Rare, Low, Medium, High, Critical or No-go, and explains it in five plain lines: the problem, what could happen, the NIST SP 800-53 control it rests on (looked up in NIST's official catalog, with CVE data from the NVD) and the fix. |
| **Reviews** | `/harness:secure-review` reports only findings it can trace from attacker input to the sink. `/harness:skill-audit` vets a plugin before you install it. `/harness:deps` triages update PRs. |
| **Code graph** | `/harness:graph` uses [Joern](https://joern.io) to list callers, the impact of a diff and the tests to run, in any language Joern parses. |

## PR risk

```
/harness:pr-risk 123
```

```
Risk: Critical. Not acceptable to merge.
Problem: the new GET /invoices/<id> route (app.py:23) returns any invoice to any logged-in user.
What could happen: anyone who signs up can count through invoice numbers and read every customer's invoices.
NIST: SP 800-53 AC-3 "Access Enforcement".
Fix: filter the query by the logged-in user so other invoices return 404; that brings it to Low.
```

Rare and Low are fine to merge, Medium needs a follow-up, High and above wait for a fix. The
control text comes from NIST's OSCAL catalog pinned to a commit, and CVE scores, weaknesses
and CISA known-exploited status from the NVD API (`scripts/nist.py`).

## Code graph

Optional. Needs `brew install joern` ([other platforms](https://docs.joern.io/installation)).

```
graph.py build                  # about 10 s for a small repo
graph.py impact --diff main     # changed methods, their callers, the tests that cover them
graph.py callers charge -d 3
graph.py dead                   # candidates, not verdicts
```

It sees static calls only. Reflection, dependency injection, routes and calls from other services are invisible, so `impact` is a lower bound.

## Quality

81 tests run in CI: the guard against commands that must and must not be blocked, the graph against a real Joern export, the scanner against a malicious plugin, the NIST lookups against real catalog and NVD data, and every pin in the repo. The plugin is validated with `claude plugin validate --strict` and the preset with `renovate-config-validator --strict`. Three eval cases run with `claude plugin eval`.

## License

[MIT](LICENSE). Report vulnerabilities privately, see [SECURITY.md](SECURITY.md).
