"""Summarise seo-article audit history: one row per article per audit round, then averages per round.

Usage: python tools/blog-pipeline/audits.py [work dir or glob, default work/*/*]
Reads <article dir>/audit-<round>.json, which the workflow's audit stage writes.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("BLOG_WORKSPACE") or Path(__file__).absolute().parents[2])
KEYS = ["natural_voice", "citations", "accuracy", "company_fit", "depth", "figures",
        "information_gain", "intent_match", "skimmability", "title_ctr"]  # last 4 since 2026-12-21
pattern = sys.argv[1] if len(sys.argv) > 1 else "work/*/*"
pattern = pattern.rstrip("/")
files = sorted(set(ROOT.glob(f"{pattern}/audit-*.json")) | set(ROOT.glob(f"{pattern}/*/audit-*.json")))
if not files:
    sys.exit(f"no audit-*.json under {ROOT / pattern}")

rows = []
for f in files:
    a = json.loads(f.read_text(encoding="utf-8"))
    for k in [k for k in a["scores"] if k.endswith("_fit") and k != "company_fit"]:  # older runs: <company>_fit
        a["scores"]["company_fit"] = a["scores"].pop(k)
    must = sum(b.get("severity") == "must-fix" for b in a.get("blockers", []))
    rows.append((f.parent.parent.name, f.parent.name, int(f.stem.split("-")[1]), a["scores"],
                 len(a.get("blockers", [])), must))

print(f"{'batch':<24} {'slug':<42} rd  " + " ".join(k[:6] for k in KEYS) + "  mean  blk(must)")
for batch, slug, rd, s, blk, must in rows:
    vals = [s.get(k) for k in KEYS]
    got = [v for v in vals if v is not None]
    print(f"{batch:<24} {slug[:42]:<42} {rd:>2}  " + " ".join(f"{v:>6g}" if v is not None else f"{'-':>6}" for v in vals)
          + f"  {sum(got) / len(got):4.2f}  {blk}({must})")

print("\nmean per round:")
for rd in sorted({r[2] for r in rows}):
    rs = [r for r in rows if r[2] == rd]
    per = [[r[3][k] for r in rs if k in r[3]] for k in KEYS]
    print(f"  round {rd} (n={len(rs)}): " + "  ".join(f"{k}={sum(v) / len(v):.2f}" for k, v in zip(KEYS, per) if v))
