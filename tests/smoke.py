"""Offline smoke checks: one per tool, fixture data only (no Ahrefs, GSC, network or site build).

  python tests/smoke.py
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "tests/fixtures"
os.environ.update(BLOG_WORKSPACE=str(REPO), BLOG_CONFIG=str(FIX / "site.yaml"))
sys.path.insert(0, str(REPO / "tools/blog-pipeline"))
TOOLS = REPO / "tools/blog-pipeline"
BRIEF, ART = FIX / "run/acme-widgets/brief.txt", FIX / "run/acme-widgets/article.md"


def run(*cmd, env=None):
    return subprocess.run([sys.executable, *map(str, cmd)], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, **(env or {})})


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else ': ' + detail[-600:]}")
    return ok


results = []

# config.py: fixture and the worked example both load
r = run(TOOLS / "config.py")
results.append(check("config summary", "Placement line in briefs: 'Acme:" in r.stdout, r.stdout + r.stderr))
r = run(TOOLS / "config.py", "--json", env={"BLOG_CONFIG": str(REPO / "examples/acme")})
results.append(check("example config", r.returncode == 0 and json.loads(r.stdout)["adapter"]["type"] == "nextjs-markdown", r.stderr))

# site.py: brief fields, overlap via the adapter
import importlib.util  # noqa: E402
spec = importlib.util.spec_from_file_location("blogsite", TOOLS / "site.py")
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)
b = site.read_brief(BRIEF)
results.append(check("read_brief", (b["kw"], b["mention"], b["lane"], b["selected_kd"]) == ("widget testing", "none", "trending", "3"), str(b)))
top = site.overlap("widget-testing", "Widget inspection", "widget inspection", [])
results.append(check("overlap", top and top[0][1] == "hello-widgets", str(top)))

# gate.py (+ lint): passes; a mention over the brief's cap fails
r = run(TOOLS / "gate.py", BRIEF, ART, "--no-links", "--strict")
results.append(check("gate pass", "GATE PASS" in r.stdout, r.stdout + r.stderr))
with tempfile.TemporaryDirectory() as t:
    bad = Path(t) / "article.md"
    bad.write_text(ART.read_text(encoding="utf-8") + "\nAcme sells inspection rigs.\n", encoding="utf-8")
    r = run(TOOLS / "gate.py", BRIEF, bad, "--no-links")
    results.append(check("gate mention cap", "mentions of Acme" in r.stdout and r.returncode == 1, r.stdout))

# keywords.py rules: the 2026-12-23 recheck of "claude sonnet vs opus" (real numbers), lanes, scoring, briefs
import keywords as kw  # noqa: E402
serp = [{"position": 9, "url": "https://weak.example/a", "domain_rating": 14, "refdomains": 10, "traffic": 256,
         "title": "Claude Sonnet vs Opus"},
        {"position": 1, "url": "https://big.example/b", "domain_rating": 91, "refdomains": 400, "traffic": 900,
         "title": "Sonnet vs Opus", "page_type": "/Article"}]
primary = {"keyword": "claude sonnet vs opus", "difficulty": 12, "parent_topic": "sonnet vs opus"}
secs = [{"keyword": "claude opus vs sonnet", "difficulty": 8, "parent_topic": "claude sonnet vs opus"},
        {"keyword": "sonnet vs opus", "difficulty": 12, "parent_topic": "opus vs sonnet"}]
v, why, _ = kw.verdict(primary, secs, serp, sel={"kd": "3", "on": "2026-12-21", "url": "https://weak.example/a"})
results.append(check("recheck PASS + WARN (KD 3 -> 12, slot kept)", v == "PASS" and sum(w.startswith("WARN") for w in why) == 1, str(why)))
v, why, _ = kw.verdict({**primary, "difficulty": 31}, secs, serp)
results.append(check("recheck HOLD (KD > kd_hold)", v == "HOLD", str(why)))
v, why, _ = kw.verdict(primary, secs + [{"keyword": "sonnet or opus", "difficulty": 4, "parent_topic": "sonnet vs opus"}], serp)
results.append(check("recheck PASS via same-parent variant", v == "PASS", str(why)))
v, why, _ = kw.verdict({**primary, "difficulty": 3}, [], serp[1:])
results.append(check("recheck HOLD (no weak slot)", v == "HOLD" and "no weak slot" in why[-1], str(why)))
I = kw.intent
results.append(check("intent groups variants", I("best free coding ai") == I("free ai coding") and I("claude cost") == I("how much does claude cost")
                     == I("claude pricing") and I("claude code pricing") != I("claude pricing") and I("gemini vs chatgpt") == I("chatgpt vs gemini")))
row = {"keyword": "claude sonnet vs opus", "volume": 1000, "volume_monthly": 2000, "difficulty": 3, "serp_features": []}
a = kw.assess(row, 2, serp, {"https://big.example/b", "https://weak.example/a"})
results.append(check("assess", a["lane"] == "trending" and a["score"] == round(256 * 1.1 * 1.5) and not a["fragile"]
                     and "trending SERP" in a["reject"][0], str(a)))
a = kw.assess({**row, "volume_monthly": 1000}, 2, serp, {"https://big.example/b"})
results.append(check("assess fragile (new weak page)", a["lane"] == "evergreen" and a["fragile"] and a["score"] == round(256 * 1.1 * .5) and not a["reject"], str(a)))
zero = [{**serp[0], "traffic": 0}, serp[1]]
a = kw.assess({**row, "volume_monthly": 1000, "traffic_potential": 2100, "serp_features": ["ai_overview"]}, 2, zero, {"https://big.example/b"})
results.append(check("assess TP estimate + AIO", a["estimated"] and a["expected_clicks"] == 150 and a["aio"] and not a["reject"], str(a)))
results.append(check("one-liner filter", kw.one_liner("is claude code free", kw.K["one_liners"])))
with tempfile.TemporaryDirectory() as t:
    kw.write_brief(Path(t), {**a, "parent_topic": "sonnet vs opus"}, {"date": "2026-12-21", "candidates": []})
    nb = site.read_brief(Path(t) / "briefs/claude-sonnet-vs-opus.txt")
    results.append(check("draft brief snapshot", (nb["lane"], nb["selected_kd"], nb["selected_on"]) == ("evergreen", "3", "2026-12-21")
                         and "https://weak.example/a" in nb["selected_weak"], str(nb)))

# gsc.py: striking distance rows
import gsc  # noqa: E402
U, V = "https://example.com/blog/a/", "https://example.com/blog/b/"
q = lambda k, u, i, c, pos: {"keys": [k, u], "impressions": i, "clicks": c, "ctr": c / i, "position": pos}
qrows = [q("a1", U, 400, 1, 12), q("otherbrand ai", U, 9000, 0, 4), q("b1", V, 800, 2, 3)] + \
        [q(f"x{n}", V, 200, 30, 3) for n in range(3)]
cands = gsc.refresh_candidates(qrows, {V: {"clicks": 10}}, {V: {"clicks": 12}}, {V: {"clicks": 40}},
                               {U: ("2026-10-01", None), V: ("2026-10-01", None)}, gsc.config.DEFAULTS["gsc"]["refresh"],
                               [r"\botherbrand\b"], datetime.date(2026, 12, 26))
results.append(check("gsc refresh triggers", [k for k, _ in cands.get(U, [])] == ["striking"]
                     and sorted(k for k, _ in cands.get(V, [])) == ["ctr", "decay"], str(cands)))
rows = [{"keys": ["q1", "https://example.com/blog/a/"], "impressions": 300, "clicks": 2, "position": 11.2},
        {"keys": ["q2", "https://example.com/blog/b/"], "impressions": 900, "clicks": 50, "position": 3.1},
        {"keys": ["q3", "https://example.com/blog/c/"], "impressions": 20, "clicks": 0, "position": 15}]
results.append(check("gsc striking", [x[0] for x in gsc.striking_rows(rows)] == ["q1"]))

# audits.py on the worked example run
for runs in sorted(REPO.glob("examples/*/runs"))[:1]:  # none in the public export
    r = run(TOOLS / "audits.py", str(runs.relative_to(REPO)))
    results.append(check("audits", "round 1" in r.stdout and "company_fit" in r.stdout, r.stdout + r.stderr))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
