"""nist.py against trimmed real data: the SP 800-53 Rev 5 OSCAL catalog and an NVD API 2.0 response."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NIST = ROOT / "scripts" / "nist.py"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import nist  # noqa: E402


def run(*args):
    env = {**os.environ, "HARNESS_NIST_CATALOG": str(FIX / "sp800-53-mini.json")}
    p = subprocess.run([sys.executable, str(NIST), *args, "--json"], capture_output=True, text=True, env=env)
    return p.returncode, (json.loads(p.stdout) if p.stdout else None), p.stderr


@pytest.mark.parametrize("given", ["AC-3", "ac-3", "AC 3"])
def test_control_lookup_accepts_common_spellings(given):
    code, out, _ = run("control", given)
    assert code == 0
    assert out["id"] == "AC-3" and out["title"] == "Access Enforcement"
    assert out["statement"].startswith("Enforce approved authorizations")


def test_enhancement_and_parameters_are_readable():
    code, out, _ = run("control", "IA-5(7)")
    assert code == 0 and out["title"] == "No Embedded Unencrypted Static Authenticators"
    assert "{{" not in out["statement"]
    code, out, _ = run("control", "ac-6.1")
    assert code == 0 and out["id"] == "AC-6(1)" and "[organization-defined]" in out["statement"]


def test_unknown_or_malformed_control_exits_2():
    assert run("control", "ZZ-99")[0] == 2
    assert run("control", "hello")[0] == 2


def test_search_ranks_title_matches_first():
    code, out, _ = run("search", "input", "validation")
    assert code == 0 and out[0]["id"] == "SI-10"


def test_nvd_response_is_summarized():
    s = nist.summarize_cve(json.loads((FIX / "nvd-log4shell.json").read_text()))
    assert s["id"] == "CVE-2021-44228"
    assert s["score"] == 10.0 and s["severity"] == "CRITICAL"
    assert "CWE-502" in s["cwe"] and s["known_exploited"] is True
    assert s["url"].endswith("CVE-2021-44228")
    assert nist.summarize_cve({"vulnerabilities": []}) is None


def test_bad_cve_id_exits_2_without_network():
    assert run("cve", "log4shell")[0] == 2


def test_catalog_is_pinned_to_a_commit():
    assert len(nist.OSCAL_SHA) == 40 and nist.OSCAL_SHA in nist.CATALOG_URL


def test_every_control_the_skill_cites_exists():
    """The skill's table must only name real Rev 5 controls, checked against the full pinned catalog."""
    import re

    cached = sorted((ROOT / ".harness" / "nist").glob("sp800-53r5-*.json"))
    if cached:
        catalog = json.loads(cached[-1].read_text())["catalog"]
    elif os.environ.get("CI"):
        catalog = nist.load_catalog()  # CI has network: download the pinned catalog
    else:
        pytest.skip("full catalog not cached; run `nist.py control AC-3` once")
    ids = {nist.label(c["id"]) for c, _ in nist.walk(catalog)}
    text = (ROOT / "skills" / "pr-risk" / "SKILL.md").read_text()
    cited = set(re.findall(r"\b([A-Z]{2}-\d+(?:\(\d+\))?)\b", text)) - {"CVE"}
    assert cited and cited <= ids, cited - ids
