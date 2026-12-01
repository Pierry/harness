#!/usr/bin/env python3
"""Code graph for agents: Joern builds it, SQLite stores it, five questions read it.

  graph.py build [PATH]            parse PATH (default: repo root) with Joern, load the call graph
  graph.py load FILE.jsonl         load an exported call graph (CI, tests, other machines)
  graph.py find TEXT               methods whose name contains TEXT
  graph.py callers SYMBOL [-d N]   who calls SYMBOL, transitively up to depth N (default 1)
  graph.py callees SYMBOL [-d N]   what SYMBOL calls
  graph.py impact [--diff REF | --files F ...] [-d N]
                                   methods a change touches, their callers, and the tests among them
  graph.py dead [--keep REGEX]     internal methods with no static caller
  graph.py status                  what is loaded and from where

Every query accepts --json. The database lives in .harness/graph.db under the repo
root; delete it any time, `build` recreates it. Only the standard library is used.

What the graph cannot see: reflection, dependency injection, routing tables, dynamic
dispatch the frontend cannot resolve, and calls across services. Treat `dead` as a
list of candidates and `impact` as a lower bound.

Exit codes: 0 ok, 2 bad input or empty graph, 3 Joern missing.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|specs)/|[._-](test|spec)s?\.[a-z]+$|Tests?\.[a-z]+$|_test\.go$")
NOISE = re.compile(r"^<|^:program$|^<module>$|^<clinit>$|lambda|\$anon|^anonymous")
ENTRY = re.compile(r"^(main|__init__|__main__|<init>|constructor|init|setUp|tearDown)$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS methods (
  id INTEGER PRIMARY KEY, full TEXT UNIQUE, name TEXT, file TEXT, line INT, line_end INT);
CREATE TABLE IF NOT EXISTS calls (caller INT, callee INT, how TEXT, PRIMARY KEY (caller, callee));
CREATE INDEX IF NOT EXISTS methods_name ON methods(name);
CREATE INDEX IF NOT EXISTS methods_file ON methods(file);
CREATE INDEX IF NOT EXISTS calls_callee ON calls(callee);
"""


class Fail(Exception):
    def __init__(self, msg: str, code: int = 2):
        super().__init__(msg)
        self.code = code


def repo_root() -> Path:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True)
        return Path(out.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return Path.cwd()


def db_path(root: Path) -> Path:
    return Path(os.environ.get("HARNESS_GRAPH_DB", root / ".harness" / "graph.db"))


def connect(root: Path, fresh: bool = False) -> sqlite3.Connection:
    p = db_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    gi = p.parent / ".gitignore"
    if p.parent.name == ".harness" and not gi.exists():
        gi.write_text("*\n")
    if fresh and p.exists():
        p.unlink()
    con = sqlite3.connect(p)
    con.executescript(SCHEMA)
    return con


def rel(path: str, base: Path, root: Path | None = None) -> str:
    """Repo-relative path. Joern reports paths relative to the directory it parsed (base)."""
    if not path:
        return ""
    p = Path(path)
    if not p.is_absolute():
        p = base / p
    try:
        return p.resolve().relative_to((root or base).resolve()).as_posix()
    except ValueError:
        return p.as_posix()


# ---------------------------------------------------------------- loading


def load_jsonl(con: sqlite3.Connection, lines, base: Path, root: Path, source: str) -> tuple[int, int]:
    records = []
    for i, raw in enumerate(lines, 1):
        raw = raw.strip()
        if not raw:
            continue
        try:
            records.append(json.loads(raw))
        except json.JSONDecodeError as e:
            raise Fail(f"line {i} of the call graph is not JSON: {e}") from e

    ids: dict[str, int] = {}
    for r in records:
        full = r["m"]
        if full in ids:
            continue
        line = int(r.get("l", -1))
        cur = con.execute(
            "INSERT OR IGNORE INTO methods(full, name, file, line, line_end) VALUES (?,?,?,?,?)",
            (full, r.get("n", ""), rel(r.get("f", ""), base, root), line, int(r.get("e", line))),
        )
        ids[full] = cur.lastrowid or con.execute("SELECT id FROM methods WHERE full=?", (full,)).fetchone()[0]

    by_name = collections.defaultdict(list)
    for r in records:
        by_name[r.get("n", "")].append(ids[r["m"]])

    edges = 0
    for r in records:
        caller = ids[r["m"]]
        for c in r.get("c", []):
            full, name = (c[0], c[1]) if isinstance(c, list) else (c, c.rsplit(".", 1)[-1].split(":")[0])
            if full in ids:
                callee, how = ids[full], "exact"
            elif len(by_name.get(name, [])) == 1:
                callee, how = by_name[name][0], "name"
            else:
                continue
            if callee != caller:
                edges += con.execute(
                    "INSERT OR IGNORE INTO calls(caller, callee, how) VALUES (?,?,?)", (caller, callee, how)
                ).rowcount
    con.execute("INSERT OR REPLACE INTO meta VALUES ('source', ?)", (source,))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('base', ?)", (str(base),))
    con.commit()
    return len(ids), edges


def joern_bins() -> tuple[str, str]:
    parse, joern = shutil.which("joern-parse"), shutil.which("joern")
    if not (parse and joern):
        raise Fail(
            "Joern is not installed. Install it with `brew install joern` or from "
            "https://docs.joern.io/installation, then run build again.",
            3,
        )
    return parse, joern


def cmd_build(a, root: Path) -> dict:
    target = Path(a.path or root).resolve()
    if not target.is_dir():
        raise Fail(f"{target} is not a directory")
    parse, joern = joern_bins()
    with tempfile.TemporaryDirectory(prefix="harness-graph-") as tmp:
        cpg, out = Path(tmp) / "cpg.bin", Path(tmp) / "callgraph.jsonl"
        cmd = [parse, str(target), "--output", str(cpg)]
        if a.language:
            cmd += ["--language", a.language]
        if a.frontend_args:
            cmd += ["--frontend-args", *a.frontend_args.split()]
        run(cmd, "joern-parse")
        run(
            [joern, "--script", str(HERE / "callgraph.sc"), "--param", f"cpgPath={cpg}", "--param", f"out={out}"],
            "joern export",
        )
        if not out.exists():
            raise Fail("Joern ran but wrote no call graph; rerun with JOERN_VERBOSE=1 to see why")
        con = connect(root, fresh=True)
        with out.open() as f:
            n, e = load_jsonl(con, f, target, root, f"joern:{target}")
    return {"methods": n, "calls": e, "db": str(db_path(root))}


def run(cmd: list[str], label: str) -> None:
    quiet = not os.environ.get("JOERN_VERBOSE")
    p = subprocess.run(cmd, capture_output=quiet, text=True)
    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "")[-1500:] if quiet else ""
        raise Fail(f"{label} failed (exit {p.returncode}).\n{tail}")


def cmd_load(a, root: Path) -> dict:
    src = Path(a.file)
    if not src.exists():
        raise Fail(f"{src} not found")
    con = connect(root, fresh=True)
    with src.open() as f:
        n, e = load_jsonl(con, f, Path(a.base).resolve() if a.base else root, root, f"file:{src}")
    return {"methods": n, "calls": e, "db": str(db_path(root))}


# ---------------------------------------------------------------- queries


def open_graph(root: Path) -> sqlite3.Connection:
    p = db_path(root)
    if not p.exists():
        raise Fail("no graph yet: run `graph.py build` first")
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    if con.execute("SELECT count(*) FROM methods").fetchone()[0] == 0:
        raise Fail("the graph is empty: the build found no methods in this language or path")
    return con


def method(row) -> dict:
    return {"name": row["name"], "full": row["full"], "file": row["file"], "line": row["line"]}


def resolve(con, symbol: str) -> list:
    for sql in (
        "SELECT * FROM methods WHERE full = ?",
        "SELECT * FROM methods WHERE name = ?",
        "SELECT * FROM methods WHERE full LIKE '%' || ? || '%'",
    ):
        rows = con.execute(sql, (symbol,)).fetchall()
        if rows:
            return rows
    raise Fail(f"no method matches {symbol!r}; try `graph.py find {symbol}`")


def walk(con, starts: list[int], depth: int, up: bool) -> list[dict]:
    q = (
        "SELECT m.*, c.how FROM calls c JOIN methods m ON m.id = c.caller WHERE c.callee = ?"
        if up
        else "SELECT m.*, c.how FROM calls c JOIN methods m ON m.id = c.callee WHERE c.caller = ?"
    )
    seen, frontier, out = set(starts), list(starts), []
    for d in range(1, depth + 1):
        nxt = []
        for mid in frontier:
            for row in con.execute(q, (mid,)):
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                nxt.append(row["id"])
                out.append({**method(row), "depth": d, "resolved": row["how"]})
        frontier = nxt
        if not frontier:
            break
    return out


def cmd_find(a, root: Path) -> dict:
    con = open_graph(root)
    rows = con.execute(
        "SELECT * FROM methods WHERE name LIKE '%' || ? || '%' ORDER BY file, line LIMIT ?", (a.text, a.limit)
    ).fetchall()
    return {"matches": [method(r) for r in rows]}


def cmd_edges(a, root: Path, up: bool) -> dict:
    con = open_graph(root)
    targets = resolve(con, a.symbol)
    return {
        "symbol": a.symbol,
        "matched": [method(t) for t in targets],
        ("callers" if up else "callees"): walk(con, [t["id"] for t in targets], a.depth, up),
    }


def changed_lines(ref: str | None, files: list[str] | None, root: Path) -> dict[str, list[tuple[int, int]]]:
    if files:
        return {rel(f, Path.cwd(), root): [(1, 10**9)] for f in files}
    cmd = ["git", "-C", str(root), "diff", "-U0", "--no-color", "--no-ext-diff"]
    if ref:
        cmd.append(ref)
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        raise Fail(f"git diff failed: {out.stderr.strip()}")
    ranges: dict[str, list[tuple[int, int]]] = collections.defaultdict(list)
    current = None
    for line in out.stdout.splitlines():
        if line.startswith("+++ "):
            current = None if line[4:] == "/dev/null" else line[4:].removeprefix("b/")
        elif line.startswith("@@") and current:
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
            if m:
                start, count = int(m.group(1)), int(m.group(2) or 1)
                ranges[current].append((start, start + max(count, 1) - 1))
    return dict(ranges)


def cmd_impact(a, root: Path) -> dict:
    con = open_graph(root)
    ranges = changed_lines(a.diff, a.files, root)
    if not ranges:
        return {"changed": [], "callers": [], "tests": [], "note": "no changes found"}
    touched = []
    for file, spans in ranges.items():
        rows = con.execute("SELECT * FROM methods WHERE file = ? OR file LIKE '%/' || ?", (file, file)).fetchall()
        hits = [r for r in rows if any(r["line"] <= hi and r["line_end"] >= lo for lo, hi in spans)]
        # keep the innermost methods: a file-level wrapper (<module>, :program) always overlaps
        named = [r for r in hits if not NOISE.search(r["name"])] or hits
        inner = [
            r
            for r in named
            if not any(
                o["id"] != r["id"]
                and r["line"] <= o["line"]
                and o["line_end"] <= r["line_end"]
                and (o["line"], o["line_end"]) != (r["line"], r["line_end"])
                for o in named
            )
        ]
        touched += inner
    callers = walk(con, [t["id"] for t in touched], a.depth, up=True)
    tests = [c for c in callers if TEST_FILE.search(c["file"] or "")]
    return {
        "changed": [method(t) for t in touched],
        "callers": [c for c in callers if c not in tests],
        "tests": tests,
        "tests_mentioning": tests_mentioning(
            root, touched + [c for c in callers if c not in tests], {t["file"] for t in tests}
        ),
        "unmapped_files": sorted(f for f in ranges if not any(t["file"].endswith(f) for t in touched)),
    }


def tests_mentioning(root: Path, methods: list, known: set) -> list[str]:
    """Test files that name a touched method or caller. Some frontends skip test sources
    (javasrc ignores them by default), so the call graph alone under-reports tests."""
    names = sorted({m["name"] for m in methods if len(m["name"]) >= 4 and not NOISE.search(m["name"])})
    if not names:
        return []
    cmd = ["git", "-C", str(root), "grep", "-l", "-w"]
    for n in names:
        cmd += ["-e", n]
    out = subprocess.run(cmd, capture_output=True, text=True)
    return sorted(f for f in out.stdout.splitlines() if TEST_FILE.search(f) and f not in known)


def jsx_component(r) -> bool:
    """JSX usage (<App />) is not a call in the CPG, so components always look unused."""
    return (r["file"] or "").endswith((".jsx", ".tsx")) and r["name"][:1].isupper()


def cmd_dead(a, root: Path) -> dict:
    con = open_graph(root)
    keep = re.compile(a.keep) if a.keep else None
    rows = con.execute(
        "SELECT * FROM methods m WHERE NOT EXISTS (SELECT 1 FROM calls c WHERE c.callee = m.id) ORDER BY file, line"
    ).fetchall()
    out = [
        method(r)
        for r in rows
        if not NOISE.search(r["name"])
        and not ENTRY.match(r["name"])
        and not TEST_FILE.search(r["file"] or "")
        and not (keep and keep.search(r["full"]))
        and not jsx_component(r)
    ]
    return {
        "candidates": out,
        "note": "no static caller found; reflection, frameworks and exports can still reach these",
    }


def cmd_status(a, root: Path) -> dict:
    p = db_path(root)
    if not p.exists():
        return {"db": str(p), "built": False, "joern": bool(shutil.which("joern"))}
    con = sqlite3.connect(p)
    meta = dict(con.execute("SELECT k, v FROM meta").fetchall())
    by_how = dict(con.execute("SELECT how, count(*) FROM calls GROUP BY how").fetchall())
    return {
        "db": str(p),
        "built": True,
        "source": meta.get("source"),
        "methods": con.execute("SELECT count(*) FROM methods").fetchone()[0],
        "calls_exact": by_how.get("exact", 0),
        "calls_by_name": by_how.get("name", 0),
        "joern": bool(shutil.which("joern")),
    }


# ---------------------------------------------------------------- output


def show(cmd: str, res: dict) -> None:
    def line(m: dict) -> str:
        loc = f"{m['file']}:{m['line']}" if m.get("file") else "?"
        tag = f"  [d{m['depth']}{', by name' if m.get('resolved') == 'name' else ''}]" if "depth" in m else ""
        return f"  {m['name']:<32} {loc}{tag}"

    if cmd in ("build", "load", "status"):
        for k, v in res.items():
            print(f"{k}: {v}")
        return
    for key, items in res.items():
        if isinstance(items, list):
            print(f"{key} ({len(items)})")
            for it in items:
                print(line(it) if isinstance(it, dict) else f"  {it}")
        elif key not in ("symbol",):
            print(f"{key}: {items}")


def main(argv=None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print JSON")
    ap = argparse.ArgumentParser(prog="graph.py", description=__doc__.split("\n")[0], parents=[common])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", parents=[common])
    b.add_argument("path", nargs="?")
    b.add_argument("--language", help="force a Joern frontend (javasrc, pythonsrc, jssrc, golang, ...)")
    b.add_argument("--frontend-args", help='extra frontend flags, quoted, e.g. "--exclude-regex .*/vendor/.*"')
    ld = sub.add_parser("load", parents=[common])
    ld.add_argument("file")
    ld.add_argument("--base", help="directory the file paths in the export are relative to")
    f = sub.add_parser("find", parents=[common])
    f.add_argument("text")
    f.add_argument("--limit", type=int, default=50)
    for name in ("callers", "callees"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("symbol")
        p.add_argument("-d", "--depth", type=int, default=1)
    im = sub.add_parser("impact", parents=[common])
    g = im.add_mutually_exclusive_group()
    g.add_argument("--diff", metavar="REF", help="compare the working tree with REF (default: uncommitted changes)")
    g.add_argument("--files", nargs="+")
    im.add_argument("-d", "--depth", type=int, default=3)
    d = sub.add_parser("dead", parents=[common])
    d.add_argument("--keep", help="regex of full names to never report (framework entry points)")
    sub.add_parser("status", parents=[common])
    a = ap.parse_args(argv)

    root = repo_root()
    handlers = {
        "build": cmd_build,
        "load": cmd_load,
        "find": cmd_find,
        "impact": cmd_impact,
        "dead": cmd_dead,
        "status": cmd_status,
        "callers": lambda a, r: cmd_edges(a, r, up=True),
        "callees": lambda a, r: cmd_edges(a, r, up=False),
    }
    try:
        res = handlers[a.cmd](a, root)
    except Fail as e:
        print(f"graph: {e}", file=sys.stderr)
        return e.code
    if getattr(a, "json", False):
        print(json.dumps(res, indent=2))
    else:
        show(a.cmd, res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
