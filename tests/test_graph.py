"""Graph queries over a real Joern export (tests/fixtures/shop.jsonl, from tests/fixtures/shop).

Regenerate the fixture after changing scripts/callgraph.sc:
  cd tests/fixtures/shop && joern-parse . -o /tmp/cpg.bin &&
  joern --script ../../../scripts/callgraph.sc --param cpgPath=/tmp/cpg.bin --param out=../shop.jsonl
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "scripts" / "graph.py"
FIXTURE = ROOT / "tests" / "fixtures"


def git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True, capture_output=True
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    shutil.copytree(FIXTURE / "shop", tmp_path, dirs_exist_ok=True)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "init")
    monkeypatch.chdir(tmp_path)
    out = graph("load", str(FIXTURE / "shop.jsonl"), "--base", str(tmp_path))
    assert out["methods"] == 8
    return tmp_path


def graph(*args, code=0):
    p = subprocess.run([sys.executable, str(GRAPH), *args, "--json"], capture_output=True, text=True)
    assert p.returncode == code, p.stderr
    return json.loads(p.stdout) if code == 0 else p.stderr


def names(items):
    return [i["name"] for i in items]


def test_callers_transitive(repo):
    out = graph("callers", "charge", "-d", "3")
    assert names(out["callers"]) == ["checkout", "test_checkout"]
    assert [c["depth"] for c in out["callers"]] == [1, 2]


def test_callees(repo):
    assert sorted(names(graph("callees", "checkout")["callees"])) == ["charge", "total"]


def test_find(repo):
    assert names(graph("find", "check")["matches"]) == ["checkout", "test_checkout"]


def test_dead_lists_unreferenced_only(repo):
    assert names(graph("dead")["candidates"]) == ["legacy_export"]
    assert graph("dead", "--keep", "legacy")["candidates"] == []


def test_impact_of_uncommitted_change(repo):
    p = repo / "app" / "payments.py"
    p.write_text(p.read_text().replace("amount <= 0", "amount < 0"))
    out = graph("impact")
    assert names(out["changed"]) == ["charge"]
    assert names(out["callers"]) == ["checkout"]
    assert names(out["tests"]) == ["test_checkout"]


def test_impact_of_branch(repo):
    git(repo, "checkout", "-qb", "feature")
    p = repo / "app" / "orders.py"
    p.write_text(p.read_text().replace("return sum(", "return 0 + sum("))
    git(repo, "commit", "-qam", "change total")
    out = graph("impact", "--diff", "main")
    assert names(out["changed"]) == ["total"]
    assert names(out["callers"]) == ["checkout"]
    assert names(out["tests"]) == ["test_checkout"]


def test_impact_by_file(repo):
    out = graph("impact", "--files", "app/payments.py")
    assert names(out["changed"]) == ["charge"]


def test_impact_finds_tests_by_name_when_graph_has_none(repo):
    # Joern's Java frontend skips test sources; the textual fallback must still find them.
    (repo / "tests" / "test_total.py").write_text("from app.orders import total\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "t")
    out = graph("impact", "--files", "app/orders.py")
    assert "tests/test_total.py" in out["tests_mentioning"]


def test_unknown_symbol_and_missing_graph(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HARNESS_GRAPH_DB", str(tmp_path / "none.db"))
    assert "build" in graph("callers", "x", code=2)


def test_unknown_symbol(repo):
    assert "find" in graph("callers", "nope", code=2)


def test_build_without_joern(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert "Joern is not installed" in graph("build", str(tmp_path), code=3)


@pytest.mark.skipif(not shutil.which("joern"), reason="joern not installed")
def test_build_with_joern_matches_fixture(tmp_path, monkeypatch):
    shutil.copytree(FIXTURE / "shop", tmp_path / "shop")
    monkeypatch.chdir(tmp_path / "shop")
    monkeypatch.setenv("HARNESS_GRAPH_DB", str(tmp_path / "g.db"))
    assert graph("build", ".")["methods"] == 8
    assert names(graph("callers", "charge", "-d", "3")["callers"]) == ["checkout", "test_checkout"]
