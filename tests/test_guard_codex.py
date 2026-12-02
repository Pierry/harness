"""The guard under Codex: file edits arrive as tool_name "apply_patch" with the patch in tool_input.command."""

from test_guard import FAKE, run


def codex_patch(body):
    return {"tool_name": "apply_patch", "tool_input": {"command": body}, "hook_event_name": "PreToolUse"}


def test_patch_adding_a_secret_is_denied_with_its_path():
    body = f"*** Begin Patch\n*** Add File: app/settings.py\n+DEBUG = False\n+KEY = '{FAKE['aws']}'\n*** End Patch\n"
    out = run(codex_patch(body))
    assert out["permissionDecision"] == "deny" and "app/settings.py" in out["permissionDecisionReason"]


def test_patch_removing_a_secret_is_allowed():
    body = (
        "*** Begin Patch\n*** Update File: app/settings.py\n@@\n"
        f"-KEY = '{FAKE['aws']}'\n+KEY = os.environ['KEY']\n*** End Patch\n"
    )
    assert run(codex_patch(body)) is None


def test_unified_diff_is_read_per_file():
    body = f"--- a/ok.py\n+++ b/ok.py\n+x = 1\n--- a/leak.py\n+++ b/leak.py\n+t = '{FAKE['github']}'\n"
    assert "leak.py" in run(codex_patch(body))["permissionDecisionReason"]


def test_bash_is_checked_like_claude_code():
    assert run({"tool_name": "Bash", "tool_input": {"command": "git push --force origin main"}})
    assert run({"tool_name": "Bash", "tool_input": {"command": ["bash", "-lc", "rm -rf ~"]}})
