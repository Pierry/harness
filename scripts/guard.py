#!/usr/bin/env python3
"""PreToolUse guard for Claude Code and Codex.

Reads the hook payload on stdin and denies two kinds of tool call:

  Bash         commands that destroy work, pipe the network into a shell,
               or ship credentials off the machine
  Write/Edit   content that carries a live-looking secret
  apply_patch  the same, for lines a Codex patch adds

It is a tripwire, not a sandbox: a determined agent can phrase around a regex.
It exists to stop the common accident, cheaply, on every call. Set
HARNESS_GUARD=off to disable it for one session.

Exit 0 always. A deny is a JSON decision on stdout, so a crash in this file
can never block the user's work (fail open, and say so on stderr).
"""

from __future__ import annotations

import json
import os
import re
import sys

# (name, pattern) pairs. Patterns match the token itself, never a placeholder
# like "sk-..." or "<your key>", so docs and examples pass.
SECRETS = [
    ("private key", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b"),
    ("GitHub fine-grained token", r"\bgithub_pat_[A-Za-z0-9_]{60,}\b"),
    ("Anthropic key", r"\bsk-ant-[A-Za-z0-9_\-]{30,}\b"),
    ("OpenAI key", r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{40,}\b"),
    ("Slack token", r"\bxox[abposr]-[A-Za-z0-9-]{20,}\b"),
    ("Stripe live key", r"\b(?:sk|rk)_live_[A-Za-z0-9]{20,}\b"),
    ("Google API key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("Cloudflare API token", r"\bcfut_[A-Za-z0-9]{40,}\b"),
]

# Commands are checked after collapsing whitespace. Each entry: (reason, regex).
DANGEROUS = [
    (
        "deletes the home directory or filesystem root",
        r"\brm\s+(?:-[a-zA-Z]*\s+)*-[a-zA-Z]*[rR][a-zA-Z]*\s+(?:-[a-zA-Z]+\s+)*(?:/|~|\$HOME)(?:/?\*?)?(?:\s|$|;|&|\|)",
    ),
    ("force-pushes without a lease", r"\bgit\s+push\b(?=[^;&|]*(?:\s--force(?!-with-lease)\b|\s-f\b))"),
    ("discards uncommitted work", r"\bgit\s+(?:reset\s+--hard|clean\s+-[a-zA-Z]*f|checkout\s+--\s+\.)"),
    ("pipes a download straight into a shell", r"\b(?:curl|wget)\b[^|;&]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b"),
    (
        "sends environment or credentials over the network",
        r"(?:\benv\b|\bprintenv\b|\.ssh/|\.aws/credentials|\.netrc|\.npmrc)[^;&]*\|\s*(?:curl|wget|nc)\b",
    ),
    (
        "uploads a credentials file",
        r"\b(?:curl|wget)\b[^;&|]*(?:-d|--data(?:-binary)?|-F|--upload-file|-T)\s*@?\S*(?:\.ssh/|\.aws/|\.env\b|\.npmrc|\.netrc)",
    ),
    (
        "disables TLS verification for a package install",
        r"\b(?:npm|pnpm|yarn|pip|uv)\b[^;&|]*(?:--trusted-host|strict-ssl\s*=?\s*false|--insecure)",
    ),
    ("makes files world-writable", r"\bchmod\s+(?:-R\s+)?0?777\b"),
]


def deny(reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": f"harness guard: {reason}",
                }
            }
        )
    )


def check_bash(command: str) -> str | None:
    flat = " ".join(command.split())
    for reason, pattern in DANGEROUS:
        if re.search(pattern, flat):
            return f"this command {reason}. Ask the user to run it themselves if it is intended."
    hit = find_secret(command)
    if hit:
        return f"the command line contains a {hit}. Read it from an environment variable instead."
    return None


def find_secret(text: str) -> str | None:
    for name, pattern in SECRETS:
        if re.search(pattern, text):
            return name
    return None


def written_text(tool: str, inp: dict) -> str:
    if tool == "Write":
        return inp.get("content", "")
    if tool == "Edit":
        return inp.get("new_string", "")
    if tool == "MultiEdit":
        return "\n".join(e.get("new_string", "") for e in inp.get("edits", []))
    if tool == "NotebookEdit":
        return inp.get("new_source", "")
    return ""


PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update) File: (.+)$|^\+\+\+ (?:b/)?(.+)$")


def patch_additions(patch: str) -> list[tuple[str, str]]:
    """Added lines per file from a Codex apply_patch body or a unified diff."""
    files: dict[str, list[str]] = {}
    path = "the patch"
    for line in patch.splitlines():
        m = PATCH_FILE.match(line)
        if m:
            path = (m.group(1) or m.group(2)).strip()
            continue
        if line.startswith("+"):
            files.setdefault(path, []).append(line[1:])
    return [(p, "\n".join(lines)) for p, lines in files.items()]


def secret_reason(path: str, hit: str) -> str:
    article = "an" if hit[0] in "AEIOU" else "a"
    return (
        f"{path} contains {article} {hit}. Keep secrets in the environment "
        "or a secret manager, and write a placeholder here."
    )


def decide(payload: dict) -> str | None:
    tool = payload.get("tool_name", "")
    inp = payload.get("tool_input") or {}
    if tool == "Bash":
        command = inp.get("command", "")
        if isinstance(command, list):
            command = " ".join(map(str, command))
        return check_bash(command)
    if tool == "apply_patch":  # Codex file edits: the patch is in tool_input.command
        for path, text in patch_additions(str(inp.get("command") or inp.get("patch") or "")):
            hit = find_secret(text)
            if hit:
                return secret_reason(path, hit)
        return None
    text = written_text(tool, inp)
    if text:
        hit = find_secret(text)
        if hit:
            return secret_reason(inp.get("file_path") or inp.get("notebook_path") or "the file", hit)
    return None


def main() -> int:
    if os.environ.get("HARNESS_GUARD", "").lower() == "off":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError) as e:
        print(f"harness guard: unreadable payload, allowing ({e})", file=sys.stderr)
        return 0
    reason = decide(payload)
    if reason:
        deny(reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
