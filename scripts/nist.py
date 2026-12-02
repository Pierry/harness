#!/usr/bin/env python3
"""Look up NIST references for a security finding.

  nist.py control AC-3            control text from NIST SP 800-53 Rev 5 (official OSCAL catalog)
  nist.py search access object    controls whose title or statement match every word
  nist.py cve CVE-2021-44228      CVSS, CWE and CISA KEV status from the NIST NVD API

The catalog is downloaded once from usnistgov/oscal-content at a pinned commit and cached in
.harness/nist/. Standard library only. Exit codes: 2 bad input, 4 network or data error.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

OSCAL_SHA = "f0de6d8d8c059d374f15e0ae07508d82e370fc1d"
CATALOG_URL = (
    "https://raw.githubusercontent.com/usnistgov/oscal-content/"
    f"{OSCAL_SHA}/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json"
)
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,}$", re.I)
UA = {"User-Agent": "harness-nist/1"}


def fail(msg, code):
    print(msg, file=sys.stderr)
    sys.exit(code)


def cache_dir():
    base = os.environ.get("HARNESS_NIST_DIR")
    if base:
        return Path(base)
    try:
        import subprocess

        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        root = os.getcwd()
    d = Path(root) / ".harness" / "nist"
    d.mkdir(parents=True, exist_ok=True)
    gi = d.parent / ".gitignore"
    if not gi.exists():
        gi.write_text("*\n")
    return d


def fetch(url, timeout=60):
    if urllib.parse.urlsplit(url).scheme != "https":
        fail(f"refusing non-https url: {url}", 2)
    # An opener with only the HTTPS handler: file://, ftp:// and plain http:// cannot be opened.
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPRedirectHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)
    try:
        with opener.open(urllib.request.Request(url, headers=UA), timeout=timeout) as r:  # noqa: S310
            return r.read()
    except (urllib.error.URLError, TimeoutError) as e:
        fail(f"could not reach {urllib.parse.urlsplit(url).netloc}: {e}", 4)


def load_catalog():
    path = os.environ.get("HARNESS_NIST_CATALOG")
    if path:
        return json.loads(Path(path).read_text())["catalog"]
    f = cache_dir() / f"sp800-53r5-{OSCAL_SHA[:12]}.json"
    if not f.exists():
        f.write_bytes(fetch(CATALOG_URL, timeout=120))
    return json.loads(f.read_text())["catalog"]


def label(cid):
    """ac-2.1 -> AC-2(1)"""
    m = re.match(r"^([a-z]{2})-(\d+)(?:\.(\d+))?$", cid)
    if not m:
        return cid.upper()
    fam, num, enh = m.groups()
    return f"{fam.upper()}-{num}" + (f"({enh})" if enh else "")


def norm(text):
    """AC-2(1), ac-2.1, AC 2 (1) -> ac-2.1"""
    m = re.match(r"^\s*([A-Za-z]{2})[-\s]?(\d+)\s*(?:[.(]\s*(\d+)\s*\)?)?\s*$", text)
    if not m:
        fail(f"not a control id: {text!r} (expected like AC-3 or AC-2(1))", 2)
    fam, num, enh = m.groups()
    return f"{fam.lower()}-{int(num)}" + (f".{int(enh)}" if enh else "")


def prose(part):
    """Flatten a statement part and its items into readable text."""
    out = []
    text = part.get("prose", "")
    if text:
        text = re.sub(r"\{\{\s*insert:\s*param,\s*[^}]+\}\}", "[organization-defined]", text)
        lbl = next((p["value"] for p in part.get("props", []) if p.get("name") == "label"), "")
        out.append(f"{lbl} {text}".strip())
    for sub in part.get("parts", []):
        out.extend(prose(sub))
    return out


def walk(catalog):
    for group in catalog.get("groups", []):
        stack = [(c, group["title"]) for c in group.get("controls", [])]
        while stack:
            ctl, fam = stack.pop(0)
            yield ctl, fam
            stack[0:0] = [(c, fam) for c in ctl.get("controls", [])]


def describe(ctl, fam):
    stmt = next((p for p in ctl.get("parts", []) if p.get("name") == "statement"), {})
    withdrawn = any(p.get("name") == "status" and p.get("value") == "withdrawn" for p in ctl.get("props", []))
    return {
        "id": label(ctl["id"]),
        "title": ctl["title"],
        "family": fam,
        "statement": " ".join(prose(stmt)),
        "withdrawn": withdrawn,
        "source": "NIST SP 800-53 Rev 5",
        "url": "https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final",
    }


def cmd_control(args):
    want = norm(args.id)
    for ctl, fam in walk(load_catalog()):
        if ctl["id"] == want:
            return describe(ctl, fam)
    fail(f"{label(want)} is not in SP 800-53 Rev 5", 2)


def cmd_search(args):
    words = [w.lower() for w in args.words]
    hits = []
    for ctl, fam in walk(load_catalog()):
        d = describe(ctl, fam)
        if d["withdrawn"]:
            continue
        title, body = d["title"].lower(), d["statement"].lower()
        if all(w in title or w in body for w in words):
            hits.append((sum(w in title for w in words), d))
    hits.sort(key=lambda h: -h[0])
    return [{"id": d["id"], "title": d["title"], "family": d["family"]} for _, d in hits[: args.limit]]


def summarize_cve(data):
    vulns = data.get("vulnerabilities", [])
    if not vulns:
        return None
    cve = vulns[0]["cve"]
    metrics = cve.get("metrics", {})
    score = severity = vector = None
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        if metrics.get(key):
            m = next((x for x in metrics[key] if x.get("type") == "Primary"), metrics[key][0])
            score = m["cvssData"]["baseScore"]
            severity = m["cvssData"].get("baseSeverity") or m.get("baseSeverity")
            vector = m["cvssData"].get("vectorString")
            break
    found = (d["value"] for w in cve.get("weaknesses", []) for d in w.get("description", []))
    cwes = sorted({v for v in found if v.startswith("CWE-")})
    desc = next((d["value"] for d in cve.get("descriptions", []) if d.get("lang") == "en"), "")
    return {
        "id": cve["id"],
        "score": score,
        "severity": severity,
        "vector": vector,
        "cwe": cwes,
        "known_exploited": bool(cve.get("cisaExploitAdd")),
        "description": desc[:400],
        "source": "NIST NVD",
        "url": f"https://nvd.nist.gov/vuln/detail/{cve['id']}",
    }


def cmd_cve(args):
    out = []
    for cid in args.ids:
        if not CVE_RE.match(cid):
            fail(f"not a CVE id: {cid!r}", 2)
        raw = fetch(f"{NVD_URL}?{urllib.parse.urlencode({'cveId': cid.upper()})}")
        try:
            s = summarize_cve(json.loads(raw))
        except (ValueError, KeyError) as e:
            fail(f"unexpected NVD response for {cid}: {e}", 4)
        out.append(s or {"id": cid.upper(), "error": "not found in NVD"})
    return out


def show(result, as_json):
    if as_json:
        print(json.dumps(result, indent=2))
        return
    items = result if isinstance(result, list) else [result]
    for r in items:
        if "statement" in r:
            flag = " (withdrawn)" if r["withdrawn"] else ""
            print(f"{r['id']} {r['title']}{flag}  [{r['family']}, {r['source']}]\n  {r['statement']}")
        elif "score" in r:
            kev = "  KNOWN EXPLOITED (CISA KEV)" if r["known_exploited"] else ""
            print(f"{r['id']}  CVSS {r['score']} {r['severity']}  {' '.join(r['cwe'])}{kev}\n  {r['description']}")
        else:
            print(f"{r['id']}  {r.get('title') or r.get('error')}  {r.get('family', '')}".rstrip())


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("control", parents=[common])
    p.add_argument("id")
    p.set_defaults(fn=cmd_control)
    p = sub.add_parser("search", parents=[common])
    p.add_argument("words", nargs="+")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("cve", parents=[common])
    p.add_argument("ids", nargs="+")
    p.set_defaults(fn=cmd_cve)
    args = ap.parse_args(argv)
    show(args.fn(args), args.json)


if __name__ == "__main__":
    main()
