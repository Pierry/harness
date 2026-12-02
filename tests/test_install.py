"""install.sh for Codex, run against this checkout in a throwaway HOME."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE_AWS = "AKIA" + "Q" * 16


def install(home, *args):
    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "HARNESS_SRC": str(ROOT),
        "CODEX_HOME": str(home / ".codex"),
    }
    p = subprocess.run(["sh", str(ROOT / "install.sh"), *args], capture_output=True, text=True, env=env)
    assert p.returncode == 0, p.stderr
    return p.stdout


def hooks(home):
    return json.loads((home / ".codex" / "hooks.json").read_text())["hooks"]


def test_installs_every_skill_with_resolved_paths(tmp_path):
    out = install(tmp_path)
    skills = sorted((tmp_path / ".agents" / "skills").glob("harness-*/SKILL.md"))
    assert {p.parent.name for p in skills} == {f"harness-{p.parent.name}" for p in (ROOT / "skills").glob("*/SKILL.md")}
    for s in skills:
        text = s.read_text()
        assert "${CLAUDE_PLUGIN_ROOT}" not in text
        assert re.search(rf"^name: {s.parent.name}$", text, re.M)
    nist = tmp_path / ".local" / "share" / "harness" / "scripts" / "nist.py"
    assert nist.exists() and str(nist) in (tmp_path / ".agents/skills/harness-pr-risk/SKILL.md").read_text()
    assert "$harness-pr-risk" in out and "/hooks" in out


def test_hook_is_added_once_and_keeps_existing_hooks(tmp_path):
    codex = tmp_path / ".codex"
    codex.mkdir()
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
    (codex / "hooks.json").write_text(json.dumps({"hooks": {"PreToolUse": [mine]}}))
    install(tmp_path)
    install(tmp_path)
    pre = hooks(tmp_path)["PreToolUse"]
    assert pre[0] == mine and len(pre) == 2
    assert pre[1]["matcher"] == "Bash|apply_patch"
    assert (codex / "hooks.json.bak").exists()


def test_installed_guard_blocks_a_codex_patch(tmp_path):
    install(tmp_path)
    cmd = hooks(tmp_path)["PreToolUse"][-1]["hooks"][0]["command"]
    guard = re.search(r'"(.+guard\.py)"', cmd).group(1)
    payload = {"tool_name": "apply_patch", "tool_input": {"command": f"*** Add File: a.py\n+k = '{FAKE_AWS}'\n"}}
    p = subprocess.run([sys.executable, guard], input=json.dumps(payload), capture_output=True, text=True)
    assert json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_no_hook_and_uninstall(tmp_path):
    install(tmp_path, "--no-hook")
    assert not (tmp_path / ".codex" / "hooks.json").exists()
    install(tmp_path)
    (tmp_path / ".agents" / "skills" / "someone-else").mkdir()
    install(tmp_path, "--uninstall")
    assert not list((tmp_path / ".agents" / "skills").glob("harness-*"))
    assert (tmp_path / ".agents" / "skills" / "someone-else").exists()
    assert "PreToolUse" not in hooks(tmp_path)
    assert not (tmp_path / ".local" / "share" / "harness").exists()
