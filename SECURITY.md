# Security

Report a vulnerability privately through
[GitHub security advisories](https://github.com/Pierry/harness/security/advisories/new).
Please do not open a public issue for it.

You can expect a reply within a week. Fixes ship as a patch release and a note in
`CHANGELOG.md`.

## Scope

- `scripts/guard.py` letting through a command or secret it claims to block is a bug, but the
  guard is a tripwire: bypasses by deliberate obfuscation are expected and not vulnerabilities.
- A skill instruction or template that makes Claude Code less safe than it is without the
  plugin is in scope.
- Vulnerabilities in the pinned third-party skills belong to their authors
  (Cloudflare, Trail of Bits). Tell us too, so we can hold the pin back.
