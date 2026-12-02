#!/bin/sh
# harness for Codex and any agent that reads ~/.agents/skills.
#
#   curl -fsSLO https://raw.githubusercontent.com/Pierry/harness/v6.2.0/install.sh
#   sh install.sh               install skills + guard hook
#   sh install.sh --no-hook     skills only
#   sh install.sh --uninstall   remove both
#
# What it writes, nothing else:
#   ~/.local/share/harness/          scripts and templates      (HARNESS_HOME)
#   ~/.agents/skills/harness-*/      one folder per skill       (AGENTS_SKILLS_DIR)
#   ~/.codex/hooks.json              one PreToolUse entry, existing hooks kept (CODEX_HOME)
#
# Claude Code users do not need this: /plugin marketplace add Pierry/harness
set -eu

REF="${HARNESS_REF:-v6.2.0}"
HARNESS_HOME="${HARNESS_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/harness}"
SKILLS_DIR="${AGENTS_SKILLS_DIR:-$HOME/.agents/skills}"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
MODE=install
HOOK=1

while [ $# -gt 0 ]; do
  case "$1" in
    --ref) REF="$2"; shift 2 ;;
    --no-hook) HOOK=0; shift ;;
    --uninstall) MODE=uninstall; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

command -v python3 >/dev/null 2>&1 || { echo "harness needs python3" >&2; exit 1; }

SRC=""
TMP=""
if [ "$MODE" = install ]; then
  if [ -n "${HARNESS_SRC:-}" ]; then
    SRC="$HARNESS_SRC"   # a local checkout, for development and tests
  else
    command -v curl >/dev/null 2>&1 || { echo "harness needs curl" >&2; exit 1; }
    TMP="$(mktemp -d)"
    trap 'rm -rf "$TMP"' EXIT INT TERM
    echo "downloading Pierry/harness@$REF"
    curl -fsSL "https://codeload.github.com/Pierry/harness/tar.gz/$REF" -o "$TMP/harness.tgz"
    tar -xzf "$TMP/harness.tgz" -C "$TMP"
    SRC="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d -name 'harness-*' | head -n 1)"
    [ -n "$SRC" ] || { echo "unexpected archive layout" >&2; exit 1; }
  fi
fi

MODE="$MODE" HOOK="$HOOK" SRC="$SRC" REF="$REF" HARNESS_HOME="$HARNESS_HOME" \
SKILLS_DIR="$SKILLS_DIR" CODEX_DIR="$CODEX_DIR" python3 - <<'PY'
import json, os, shutil, sys
from pathlib import Path

mode, hook, ref = os.environ["MODE"], os.environ["HOOK"] == "1", os.environ["REF"]
home = Path(os.environ["HARNESS_HOME"]).expanduser()
skills_dir = Path(os.environ["SKILLS_DIR"]).expanduser()
codex = Path(os.environ["CODEX_DIR"]).expanduser()
hooks_file = codex / "hooks.json"
guard_cmd = f'python3 "{home}/scripts/guard.py"'


def ours(entry):
    return any("harness/scripts/guard.py" in h.get("command", "") or h.get("command") == guard_cmd
               for h in entry.get("hooks", []))


def edit_hooks(add):
    data = json.loads(hooks_file.read_text()) if hooks_file.exists() else {}
    pre = [e for e in data.setdefault("hooks", {}).get("PreToolUse", []) if not ours(e)]
    if add:
        pre.append({"matcher": "Bash|apply_patch", "hooks": [
            {"type": "command", "command": guard_cmd, "timeout": 10, "statusMessage": "harness guard"}]})
    if pre:
        data["hooks"]["PreToolUse"] = pre
    else:
        data["hooks"].pop("PreToolUse", None)
    if hooks_file.exists() and not hooks_file.with_suffix(".json.bak").exists():
        shutil.copy2(hooks_file, hooks_file.with_suffix(".json.bak"))
    codex.mkdir(parents=True, exist_ok=True)
    hooks_file.write_text(json.dumps(data, indent=2) + "\n")


if mode == "uninstall":
    for d in skills_dir.glob("harness-*"):
        if (d / "SKILL.md").exists():
            shutil.rmtree(d)
    if hooks_file.exists():
        edit_hooks(add=False)
    if (home / "scripts" / "guard.py").exists():
        shutil.rmtree(home)
    print("harness removed")
    sys.exit(0)

src = Path(os.environ["SRC"])
staging = home.with_name(home.name + ".new")
if staging.exists():
    shutil.rmtree(staging)
staging.mkdir(parents=True)
for part in ("scripts", "templates", "renovate"):
    shutil.copytree(src / part, staging / part, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
for f in ("LICENSE", "README.md", "CHANGELOG.md"):
    if (src / f).exists():
        shutil.copy2(src / f, staging / f)
(staging / "VERSION").write_text(ref + "\n")
if home.exists():
    shutil.rmtree(home)
staging.rename(home)

installed = []
for skill in sorted((src / "skills").glob("*/SKILL.md")):
    name = skill.parent.name
    dest = skills_dir / f"harness-{name}"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(skill.parent, dest, ignore=shutil.ignore_patterns("__pycache__"))
    text = skill.read_text().replace("${CLAUDE_PLUGIN_ROOT}", str(home))
    text = text.replace(f"\nname: {name}\n", f"\nname: harness-{name}\n", 1)
    (dest / "SKILL.md").write_text(text)
    installed.append(f"${'harness-' + name}")

if hook:
    edit_hooks(add=True)

print(f"harness {ref} installed")
print(f"  skills: {', '.join(installed)}  ({skills_dir})")
print(f"  files:  {home}")
if hook:
    print(f"  guard:  PreToolUse hook in {hooks_file}")
    print("Restart Codex and open /hooks once to trust the guard; Codex skips new hooks until trusted.")
print("Try: $harness-pr-risk 123   (rate a pull request against NIST)")
PY
