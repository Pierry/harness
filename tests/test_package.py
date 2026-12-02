"""Structural checks on what ships: manifests, skills, hooks, templates, and the Renovate pin regex."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHA = re.compile(r"^[a-f0-9]{40}$")


def load(rel):
    return json.loads((ROOT / rel).read_text())


def frontmatter(path):
    text = path.read_text()
    assert text.startswith("---\n"), path
    block = text.split("---\n", 2)[1]
    return dict(line.split(": ", 1) for line in block.strip().splitlines())


def test_versions_agree():
    assert load(".claude-plugin/plugin.json")["version"] == re.search(
        r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(), re.M
    ).group(1)


@pytest.mark.parametrize("skill", sorted((ROOT / "skills").glob("*/SKILL.md")), ids=lambda p: p.parent.name)
def test_skill_frontmatter(skill):
    fm = frontmatter(skill)
    assert fm["name"] == skill.parent.name
    assert 80 <= len(fm["description"]) <= 1024
    assert "Use when" in fm["description"], "say when to trigger"
    assert len(skill.read_text().splitlines()) <= 150, "keep skills short; move detail to references"


def test_hook_commands_point_at_real_files():
    hooks = load("hooks/hooks.json")["hooks"]
    for groups in hooks.values():
        for g in groups:
            for h in g["hooks"]:
                rel = re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\"]+)", h["command"]).group(1)
                assert (ROOT / rel).exists(), rel


def test_third_party_sources_are_pinned():
    for p in load(".claude-plugin/marketplace.json")["plugins"]:
        if isinstance(p["source"], dict):
            assert SHA.match(p["source"].get("sha", "")), p["name"]
    for name, m in load("templates/settings.json")["extraKnownMarketplaces"].items():
        if name != "harness":
            assert SHA.match(m["source"].get("ref", "")), name


def test_enabled_plugins_have_a_marketplace():
    s = load("templates/settings.json")
    for plugin in s["enabledPlugins"]:
        assert plugin.split("@")[1] in s["extraKnownMarketplaces"], plugin


def test_actions_are_pinned_to_shas():
    for wf in [*(ROOT / ".github" / "workflows").glob("*.yml"), ROOT / "templates" / "security.yml"]:
        for ref in re.findall(r"uses:\s*([^\s#]+)", wf.read_text()):
            if ref.startswith("./"):
                continue
            assert SHA.match(ref.rsplit("@", 1)[1]), f"{wf.name}: {ref}"
            assert "# v" in wf.read_text().split(ref, 1)[1].splitlines()[0], f"{wf.name}: {ref} needs a version comment"


def test_workflows_default_to_no_permissions():
    for wf in [*(ROOT / ".github" / "workflows").glob("*.yml"), ROOT / "templates" / "security.yml"]:
        assert re.search(r"^permissions: \{\}$", wf.read_text(), re.M), wf.name


def test_security_template_matches_dogfood_copy():
    assert (ROOT / "templates" / "security.yml").read_text() == (
        ROOT / ".github" / "workflows" / "security.yml"
    ).read_text()


def test_renovate_pin_regex_matches_both_files():
    manager = load("renovate/default.json")["customManagers"][0]
    rx = re.compile(manager["matchStrings"][0].replace("(?<", "(?P<"))
    found = set()
    for rel in (".claude-plugin/marketplace.json", "templates/settings.json"):
        found |= {m.group("depName") for m in rx.finditer((ROOT / rel).read_text())}
    assert found == {"cloudflare/security-audit-skill", "trailofbits/skills"}


def test_renovate_file_patterns_cover_pinned_files():
    patterns = load("renovate/default.json")["customManagers"][0]["managerFilePatterns"]
    rxs = [re.compile(p.strip("/")) for p in patterns]
    for path in (".claude/settings.json", ".claude-plugin/marketplace.json", "sub/.claude/settings.json"):
        assert any(r.search(path) for r in rxs), path


def test_installer_pins_the_current_version():
    version = load(".claude-plugin/plugin.json")["version"]
    assert f'REF="${{HARNESS_REF:-v{version}}}"' in (ROOT / "install.sh").read_text()
    assert f"/harness/v{version}/install.sh" in (ROOT / "README.md").read_text()
