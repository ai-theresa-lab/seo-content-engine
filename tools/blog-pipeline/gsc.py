"""Search Console for the configured property (site.yaml gsc.property).

  python tools/blog-pipeline/gsc.py                  weekly report, last 28 days vs the 28 before
                                                     -> <workspace>/work/<today>-gsc/report.md
  python tools/blog-pipeline/gsc.py refresh [--serp]       refresh candidates (docs/PROCESS.md, refresh lane) and
                                                     the indexing check -> <workspace>/work/<today>-gsc/refresh.md
                                                     --serp: weak slots in each page's top striking query
                                                     (~150 Ahrefs units a page), sorted most winnable first
  python tools/blog-pipeline/gsc.py page <slug> [--serp] one post's queries (last 28 days vs the 28 before), the
                                                     posts that share them, and with --serp the weak slots in
                                                     its top query (seo-refresh plan input)
  python tools/blog-pipeline/gsc.py striking [--json <file>]
      queries at average position 8-20 (gsc.striking) with >= gsc.min_impressions impressions, and their
      page. These route to "refresh the existing page", not to new briefs (seo-select lists them).

Auth (gsc.auth; no key files):
  impersonate  gcloud mints a short-lived token as the service account in env GSC_SERVICE_ACCOUNT. That SA
               must be a (Restricted) user of the property; you need Token Creator on it.
  gcloud       your own login: gcloud auth application-default login
               --scopes=https://www.googleapis.com/auth/webmasters.readonly,https://www.googleapis.com/auth/cloud-platform
  token        an OAuth access token in env GSC_ACCESS_TOKEN.
"""
import datetime
import json
import os
import re
import statistics
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).absolute().parent))
import config  # noqa: E402

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def settings():
    g = config.load()["gsc"]
    if not g.get("property"):
        sys.exit("set gsc.property in site.yaml (e.g. sc-domain:example.com)")
    return g


def token(g, scope=SCOPE):
    if g["auth"] == "token":
        return os.environ.get("GSC_ACCESS_TOKEN") or sys.exit("set GSC_ACCESS_TOKEN")
    gcloud = shutil.which("gcloud") or "gcloud"
    if g["auth"] == "impersonate":
        sa = os.environ.get("GSC_SERVICE_ACCOUNT") or sys.exit("set GSC_SERVICE_ACCOUNT (in .env)")
        cmd = [gcloud, "auth", "print-access-token", f"--impersonate-service-account={sa}", f"--scopes={scope}"]
    else:
        cmd = [gcloud, "auth", "application-default", "print-access-token"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"gcloud could not get a token ({g['auth']}):\n{r.stderr.strip()[-800:]}")
    return r.stdout.strip().splitlines()[-1]


def query(g, tok, start, end, dims):
    site = urllib.parse.quote(g["property"], safe="")
    url = f"https://searchconsole.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
    body = json.dumps({"startDate": str(start), "endDate": str(end), "dimensions": dims, "rowLimit": 25000})
    req = urllib.request.Request(url, body.encode(), {"Authorization": f"Bearer {tok}",
                                                      "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r).get("rows", [])
    except urllib.error.HTTPError as e:
        if e.code == 403:
            sys.exit(f"Search Console 403: the account is not a user of {g['property']} "
                     "(Settings > Users and permissions)")
        sys.exit(f"Search Console API {e.code}: {e.read().decode()[:800]}")


def windows():
    end = datetime.date.today() - datetime.timedelta(days=3)  # GSC data lags ~2-3 days
    cur = (end - datetime.timedelta(days=27), end)
    return cur, (cur[0] - datetime.timedelta(days=28), cur[0] - datetime.timedelta(days=1))


def striking_rows(rows, lo=8, hi=20, min_impr=50):
    """[(query, page, impressions, clicks, position)] for query+page rows at position lo-hi."""
    out = [(r["keys"][0], r["keys"][1], r["impressions"], r["clicks"], r["position"]) for r in rows
           if lo <= r["position"] <= hi and r["impressions"] >= min_impr]
    return sorted(out, key=lambda x: -x[2])


def striking(as_json=None):
    g = settings()
    cur, _ = windows()
    lo, hi = g["striking"]
    rows = striking_rows(query(g, token(g), *cur, ["query", "page"]), lo, hi, g["min_impressions"])
    path = lambda u: urllib.parse.urlparse(u).path
    if as_json:
        Path(as_json).write_text(json.dumps([dict(zip(["query", "page", "impressions", "clicks", "position"], r))
                                             for r in rows], indent=1), encoding="utf-8")
    print(f"# Striking distance ({cur[0]} to {cur[1]}, position {lo}-{hi}, >= {g['min_impressions']} impressions)")
    print("Route: refresh the existing page (title/H2/section for the query), not a new brief.\n")
    print("| Query | Page | Impr. | Clicks | Pos. |\n|---|---|---|---|---|")
    for q, u, i, c, p in rows:
        print(f"| {q} | {path(u)} | {i:.0f} | {c:.0f} | {p:.1f} |")
    print(f"\n{len(rows)} queries")


def ctr_curve(qrows):
    """Our own CTR by rounded position (1-10), median over queries with >= 100 impressions."""
    by = {}
    for r in qrows:
        if r["impressions"] >= 100 and r["position"] < 10.5:
            by.setdefault(max(1, round(r["position"])), []).append(r["ctr"])
    return {p: statistics.median(v) for p, v in by.items() if len(v) >= 3}


def refresh_candidates(qrows, now, prev, prev2, posts, rc, exclude=(), today=None):
    """Refresh triggers, judged per query (a page's average position mixes all its queries).
    qrows: query+page rows (28 days); now/prev/prev2: page rows for this and the two earlier 28-day windows;
    posts: {url: (published, updated or None)}. Returns {url: [(kind, reason)]}, kinds: striking (deep),
    ctr (title/meta), decay (deep). Pages younger than min_age_days or refreshed within cooldown_days skip."""
    today = today or datetime.date.today()
    keep = [r for r in qrows if not any(re.search(x, r["keys"][0], re.I) for x in exclude)]
    curve, lo, hi = ctr_curve(keep), *rc["positions"]
    out = {}
    for url, (pub, upd) in posts.items():
        age = (today - datetime.date.fromisoformat(pub)).days
        if age < rc["min_age_days"] or (upd and (today - datetime.date.fromisoformat(upd)).days < rc["cooldown_days"]):
            continue
        q = [r for r in keep if r["keys"][1] == url]
        near = sorted([r for r in q if lo <= r["position"] <= hi], key=lambda r: -r["impressions"])
        if sum(r["impressions"] for r in near) >= rc["min_impressions"]:
            out.setdefault(url, []).append(("striking", f"{sum(r['impressions'] for r in near):.0f} impressions at "
                                            f"positions {lo}-{hi}: " + ", ".join(f"{r['keys'][0]} ({r['impressions']:.0f}, "
                                                                                f"#{r['position']:.0f})" for r in near[:5])))
        for r in q:
            exp = curve.get(max(1, round(r["position"])))
            if r["position"] <= rc.get("ctr_max_position", 10) and r["impressions"] >= rc["ctr_min_impressions"] and exp and r["ctr"] < exp / 2:
                out.setdefault(url, []).append(("ctr", f"'{r['keys'][0]}' #{r['position']:.1f}, CTR {r['ctr']:.1%} vs "
                                                f"our {exp:.1%} at that position: rewrite title/description"))
        c = [w.get(url, {}).get("clicks", 0) for w in (prev2, prev, now)]
        if c[0] >= rc["decay_min_clicks"] and c[1] <= c[0] * (1 - rc["decay_drop"]) and c[2] <= c[0] * (1 - rc["decay_drop"]):
            out.setdefault(url, []).append(("decay", f"clicks {c[0]:.0f} -> {c[1]:.0f} -> {c[2]:.0f} over three 28-day windows"))
    return out


def inspect(g, tok, url):
    """Index coverage of one URL (URL Inspection API)."""
    body = json.dumps({"inspectionUrl": url, "siteUrl": g["property"]}).encode()
    req = urllib.request.Request("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", body,
                                 {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["inspectionResult"]["indexStatusResult"].get("coverageState", "?")


def live_posts():
    """{url: (published, updated or None)} from the site checkout's frontmatter."""
    c = config.load()
    fm = lambda t, k: (re.search(rf'^{k}:\s*"?([0-9-]{{10}})', t, re.M) or [None, None])[1]
    out = {}
    for f in (config.ROOT / c["site"]["repo"] / c["site"]["content_dir"]).glob("*.md"):
        t = f.read_text(encoding="utf-8")
        if fm(t, c["site"]["frontmatter"]["date"]):
            out[f"{c['site']['url'].rstrip('/')}{c['site']['blog_path']}{f.stem}/"] = (
                fm(t, c["site"]["frontmatter"]["date"]), fm(t, c["site"]["frontmatter"]["updated"]))
    return out


def winnable(cands):
    """Weak slots (keywords.py rule) in the SERP of each page's top striking query: a page among DR 90 brands
    climbs a little; one next to weak pages can reach the top 5. Returns {url: line}."""
    import keywords as kw
    out = {}
    for u, why in cands.items():
        m = next((re.search(r": (.+?) \(\d+, #", w) for k, w in why if k == "striking"), None)
        if m:
            rows = kw.serp_top10(m.group(1), select="position,url,domain_rating,refdomains")
            weak = [w for w in kw.weak_slots(rows, kw.K["weak_dr"], kw.K["weak_rd"]) if g_own() not in w["url"]]
            out[u] = (len(weak), f"'{m.group(1)}': {len(weak)} weak slot(s) besides ours"
                      + (f", best #{min(w['position'] for w in weak)}" if weak else " (top 10 all strong: modest gain)"))
    return out


def page(slug, serp=False):
    """Queries of one post: impressions, clicks, position now and before, and other posts showing for them."""
    c, g = config.load(), settings()
    tok, (cur, prev) = token(g), windows()
    url = c["site"]["url"].rstrip("/") + c["site"]["blog_path"] + slug + "/"
    now, before = (query(g, tok, *w, ["page", "query"]) for w in (cur, prev))
    old = {r["keys"][1]: r for r in before if r["keys"][0] == url}
    mine = sorted((r for r in now if r["keys"][0] == url), key=lambda r: -r["impressions"])
    shared, own = {}, urllib.parse.urlparse(url).path  # GSC also reports #fragment and ?query variants
    for r in now:
        other = urllib.parse.urlparse(r["keys"][0]).path
        if other != own and r["keys"][1] in {m["keys"][1] for m in mine}:
            shared.setdefault(r["keys"][1], set()).add(other)
    print(f"# {url}  {cur[0]}..{cur[1]}: {len(mine)} queries, {sum(r['clicks'] for r in mine):.0f} clicks, "
          f"{sum(r['impressions'] for r in mine):.0f} impressions")
    print("query | impr | clicks | pos | pos 28d before | also shown")
    for r in mine[:40]:
        q, o = r["keys"][1], old.get(r["keys"][1])
        print(f"{q} | {r['impressions']:.0f} | {r['clicks']:.0f} | {r['position']:.1f} | "
              f"{o['position']:.1f} | " if o else f"{q} | {r['impressions']:.0f} | {r['clicks']:.0f} | "
              f"{r['position']:.1f} | - | ", ", ".join(sorted(shared.get(q, ()))), sep="")
    if serp and mine:
        top = next((r for r in mine if r["position"] > 3), mine[0])["keys"][1]
        print("SERP:", winnable({url: [("striking", f": {top} (0, #0")]})[url][1])


def g_own():
    return urllib.parse.urlparse(config.load()["site"]["url"]).netloc.removeprefix("www.")


def refresh(serp=False):
    g = settings()
    rc, tok = g["refresh"], token(g)
    cur, prev = windows()
    prev2 = (prev[0] - datetime.timedelta(days=28), prev[0] - datetime.timedelta(days=1))
    pages = lambda w: {r["keys"][0]: r for r in query(g, tok, *w, ["page"])}
    posts = live_posts()
    cands = refresh_candidates(query(g, tok, *cur, ["query", "page"]), pages(cur), pages(prev), pages(prev2),
                               posts, rc, g["exclude_queries"])
    path = lambda u: urllib.parse.urlparse(u).path
    win = winnable(cands) if serp else {}
    for u, (_, line) in win.items():
        cands[u].append(("winnable", line))
    out = [f"# Refresh candidates ({cur[0]} to {cur[1]})", "",
           "Deep refresh (striking, decay): 3 a week. Title/description (ctr): up to 3 a week. Rules: docs/PROCESS.md.", ""]
    for u, why in sorted(cands.items(), key=lambda x: (-win.get(x[0], (0,))[0], -len(x[1]))):
        out += [f"## {path(u)}", *[f"- **{k}**: {w}" for k, w in why], ""]
    out += ["(none)", ""] if not cands else []
    today = datetime.date.today()  # indexing check: posts 14-42 days old
    recent = [u for u, (pub, _) in posts.items() if 14 <= (today - datetime.date.fromisoformat(pub)).days <= 42]
    states = {u: inspect(g, tok, u) for u in recent}
    missing = [u for u, s in states.items() if "indexed" not in s.lower() or "not indexed" in s.lower()]
    share = len(missing) / len(recent) if recent else 0
    out += ["## Indexing (posts 14-42 days old)", "",
            f"{len(recent) - len(missing)}/{len(recent)} indexed."
            + (f" **ALARM: {share:.0%} not indexed (> {rc['index_alarm']:.0%}): slow new posts to 3 a week.**"
               if share > rc["index_alarm"] else ""), *[f"- {path(u)}: {states[u]}" for u in missing]]
    f = config.ROOT / f"work/{today}-gsc/refresh.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{f}: {len(cands)} pages to refresh; indexing {len(recent) - len(missing)}/{len(recent)}")


def report():
    g = settings()
    cur, prev = windows()
    tok = token(g)
    now = {r["keys"][0]: r for r in query(g, tok, *cur, ["page"])}
    before = {r["keys"][0]: r for r in query(g, tok, *prev, ["page"])}
    if not now and not before:
        sys.exit(f"Search Console returned no rows for {g['property']}: is the account a user of it?")
    queries = {}
    for r in query(g, tok, *cur, ["page", "query"]):
        queries.setdefault(r["keys"][0], []).append(r)

    z = {"clicks": 0, "impressions": 0, "ctr": 0, "position": 0}
    path = lambda u: urllib.parse.urlparse(u).path
    out = [f"# Search Console: {g['property']}", "",
           f"{cur[0]} to {cur[1]} vs {prev[0]} to {prev[1]}. Delta = current - previous.", "",
           "## Pages", "", "| Page | Clicks | Impr. | CTR | Pos. |", "|---|---|---|---|---|"]
    for u in sorted(now.keys() | before.keys(), key=lambda u: -now.get(u, z)["impressions"]):
        a, b = now.get(u, z), before.get(u, z)
        out.append(f"| {path(u)} | {a['clicks']:.0f} ({a['clicks'] - b['clicks']:+.0f}) "
                   f"| {a['impressions']:.0f} ({a['impressions'] - b['impressions']:+.0f}) "
                   f"| {a['ctr']:.1%} ({a['ctr'] - b['ctr']:+.1%}) "
                   f"| {a['position']:.1f} ({a['position'] - b['position']:+.1f}) |")

    out += ["", "## Striking distance (position 5-20, impressions >= 200)", ""]
    near = [u for u, r in now.items() if 5 <= r["position"] <= 20 and r["impressions"] >= 200]
    for u in sorted(near, key=lambda u: -now[u]["impressions"]):
        out += [f"### {path(u)} (pos {now[u]['position']:.1f}, {now[u]['impressions']:.0f} impr.)", "",
                "| Query | Impr. | Clicks | Pos. |", "|---|---|---|---|"]
        for q in sorted(queries.get(u, []), key=lambda q: -q["impressions"])[:10]:
            out.append(f"| {q['keys'][1]} | {q['impressions']:.0f} | {q['clicks']:.0f} | {q['position']:.1f} |")
        out.append("")
    out += ["(none)"] if not near else []

    out += ["", "## Impressions down more than 50%", ""]
    drops = [u for u, b in before.items() if now.get(u, z)["impressions"] < 0.5 * b["impressions"]]
    out += [f"- {path(u)}: {before[u]['impressions']:.0f} -> {now.get(u, z)['impressions']:.0f}"
            for u in sorted(drops, key=lambda u: -before[u]["impressions"])] or ["(none)"]

    f = config.ROOT / f"work/{datetime.date.today()}-gsc/report.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{f}: {len(now)} pages, {len(near)} striking distance, {len(drops)} drops")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["refresh"]:
        refresh("--serp" in sys.argv)
    elif sys.argv[1:2] == ["page"]:
        page(sys.argv[2], "--serp" in sys.argv)
    elif sys.argv[1:2] == ["striking"]:
        striking(sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None)
    else:
        report()
