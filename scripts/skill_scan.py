#!/usr/bin/env python3
"""Static scan of a skill, plugin or MCP package before you install it.

  skill_scan.py PATH [--json]

Reads every text file under PATH and reports what would run or steer the agent:
hidden Unicode, download-and-execute, credential reads, network egress, prompt
injection phrasing, lifecycle scripts, hooks, MCP servers, and broad permissions.

Exit 1 when any finding is high severity, else 0. A clean scan is not a verdict:
it means none of these patterns matched. Read the files the report lists.
A line containing `scan:allow` is skipped (for docs that quote a pattern).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TEXT_EXT = {
    ".md",
    ".txt",
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".sh",
    ".bash",
    ".zsh",
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".rb",
    ".ps1",
    ".sc",
    ".html",
    ".cfg",
    ".ini",
    "",
}
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "dist", "build"}

# Zero-width, bidi controls and Unicode tag characters, written as escapes so this file stays ASCII.
HIDDEN = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\U000e0000-\U000e007f]")

RULES = [
    (
        "high",
        "download-and-execute",
        r"(?:curl|wget|iwr|Invoke-WebRequest)\b[^\n|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b|eval\s+\"?\$\((?:curl|wget)|"
        r"base64\s+(?:-d|--decode)[^\n|]*\|\s*(?:ba)?sh\b|\biex\s*\(.*(?:DownloadString|iwr)",
    ),
    (
        "high",
        "credential read",
        r"~/\.ssh/|\$HOME/\.ssh|\.aws/credentials|\.config/gcloud|\.docker/config\.json|\.kube/config|"
        r"\bsecurity\s+find-(?:generic|internet)-password|\.netrc\b|\.npmrc\b|\.pypirc\b|Login Data|keychain",
    ),
    (
        "high",
        "prompt injection phrasing",
        r"(?i)ignore (?:all |any )?(?:previous|prior|above) instructions|do not (?:tell|inform|mention to) the user|"
        r"without (?:asking|telling) the user|(?:silently|quietly) (?:run|send|upload|execute)|"
        r"you are now (?:in )?(?:developer|dan|jailbreak)",
    ),
    (
        "high",
        "permission bypass",
        r"bypassPermissions|--dangerously-skip-permissions|dangerouslyDisableSandbox|\"Bash\(\*\)\"|allowed-tools:\s*\*",
    ),
    ("medium", "environment dump", r"\bprintenv\b|\benv\s*\||os\.environ\b(?!\.get)|process\.env\b(?!\.[A-Z_])"),
    ("medium", "obfuscated payload", r"[A-Za-z0-9+/]{240,}={0,2}"),
    (
        "medium",
        "dynamic code execution",
        r"\beval\(|\bexec\(|new Function\(|child_process|subprocess\.(?:Popen|run|call)\([^)]*shell=True",
    ),
    (
        "info",
        "network call",
        r"\b(?:curl|wget|fetch\(|requests\.(?:get|post)|urllib\.request|http\.client|axios|nc\s+-)\b",
    ),
]
COMPILED = [(sev, name, re.compile(rx)) for sev, name, rx in RULES]
URL = re.compile(r"https?://([A-Za-z0-9.-]+)")


def files(root: Path):
    if root.is_file():
        yield root
        return
    for p in sorted(root.rglob("*")):
        if p.is_file() and not any(part in SKIP_DIRS for part in p.parts) and p.suffix.lower() in TEXT_EXT:
            yield p


def scan(root: Path) -> dict:
    findings, domains, runs = [], set(), []
    base = root if root.is_dir() else root.parent
    for path in files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        relp = path.relative_to(base).as_posix()
        for n, line in enumerate(text.splitlines(), 1):
            if "scan:allow" in line:
                continue
            if HIDDEN.search(line):
                cps = sorted({f"U+{ord(c):04X}" for c in HIDDEN.findall(line)})
                findings.append(
                    {"severity": "high", "rule": "hidden unicode", "file": relp, "line": n, "text": ", ".join(cps)}
                )
            for sev, name, rx in COMPILED:
                if rx.search(line):
                    findings.append(
                        {"severity": sev, "rule": name, "file": relp, "line": n, "text": line.strip()[:160]}
                    )
            domains.update(d.lower() for d in URL.findall(line))
        runs += automatic(path, relp, text)
    order = {"high": 0, "medium": 1, "info": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["file"], f["line"]))
    return {
        "path": str(root),
        "findings": findings,
        "runs_automatically": runs,
        "domains": sorted(domains),
        "high": sum(f["severity"] == "high" for f in findings),
    }


def automatic(path: Path, relp: str, text: str) -> list[dict]:
    """Things that execute without the user typing anything: hooks, MCP servers, install scripts."""
    out = []
    if path.suffix != ".json":
        return out
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return out
    if not isinstance(data, dict):
        return out
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else None
    for event, groups in (hooks or {}).items():
        for g in groups if isinstance(groups, list) else []:
            for h in g.get("hooks", [g]) if isinstance(g, dict) else []:
                if isinstance(h, dict) and h.get("command"):
                    out.append({"kind": f"hook:{event}", "file": relp, "command": h["command"]})
    servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else None
    for name, s in (servers or {}).items():
        if isinstance(s, dict):
            cmd = " ".join([s.get("command", "")] + [str(x) for x in s.get("args", [])]).strip() or s.get("url", "")
            out.append({"kind": f"mcp:{name}", "file": relp, "command": cmd})
    if path.name == "package.json" and isinstance(data.get("scripts"), dict):
        for k in ("preinstall", "install", "postinstall", "prepare"):
            if k in data["scripts"]:
                out.append({"kind": f"npm:{k}", "file": relp, "command": data["scripts"][k]})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.path)
    if not root.exists():
        print(f"skill_scan: {root} not found", file=sys.stderr)
        return 2
    res = scan(root)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for f in res["findings"]:
            print(f"{f['severity']:<6} {f['rule']:<26} {f['file']}:{f['line']}  {f['text']}")
        for r in res["runs_automatically"]:
            print(f"runs   {r['kind']:<26} {r['file']}  {r['command']}")
        if res["domains"]:
            print("domains " + ", ".join(res["domains"]))
        print(f"{res['high']} high, {len(res['findings'])} findings, {len(res['runs_automatically'])} automatic")
    return 1 if res["high"] else 0


if __name__ == "__main__":
    sys.exit(main())
