"""Keyword selection (docs/PROCESS.md) and timeliness rechecks, on the Ahrefs API. Thresholds: site.yaml
`keywords` and `recheck`. Every command prints the Ahrefs units it used; --budget N stops new calls after N.

  python tools/blog-pipeline/keywords.py ideas <seed>...           matching terms under the hard filters
  python tools/blog-pipeline/keywords.py serp <keyword>...         top-10 check with weak slots (~200 units each)
  python tools/blog-pipeline/keywords.py pool <run dir>            sources -> filters -> <run>/pool.json
  python tools/blog-pipeline/keywords.py check <run dir>           SERP check + score (needs <run>/fit.json)
                                                                   -> check.json, SELECTION.md, briefs/<slug>.txt
  python tools/blog-pipeline/keywords.py recheck <brief> [--out f] KD + weak slot again -> PASS / HOLD
  python tools/blog-pipeline/keywords.py held "<dir glob>" [--no-run]  held drafts, rechecked for release

recheck exit codes: 0 PASS (or SKIP: no key / no primary keyword), 4 HOLD.
fit.json (written by the seo-select workflow from company.description and keywords.business):
  {"<keyword>": {"fit": 0-3, "why": "..."}}
"""
import argparse
import datetime
import glob
import json
import re
import statistics
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).absolute().parent))
import ahrefs  # noqa: E402
import config  # noqa: E402

CFG = config.load()
K, RC = CFG["keywords"], CFG["recheck"]
TODAY = datetime.date.today()
UGC = ("reddit.com", "quora.com", "linkedin.com", "youtube.com", "medium.com", "facebook.com", "x.com",
       "substack.com", "dev.to", "stackexchange.com", "stackoverflow.com", "github.com")
KW_SEL = "keyword,volume,volume_monthly,difficulty,traffic_potential,parent_topic,serp_features,first_seen"
YEAR = re.compile(r"\b(19|20)\d\d\b")
# Share of position-1 clicks a page at position N gets (typical organic CTR curve); for TP-based estimates only.
CTR_RATIO = {1: 1, 2: .55, 3: .38, 4: .27, 5: .2, 6: .15, 7: .12, 8: .1, 9: .08, 10: .07}
SERP_SEL = "position,url,title,domain_rating,refdomains,traffic,page_type"


def blogsite():
    import importlib.util
    spec = importlib.util.spec_from_file_location("blogsite", Path(__file__).absolute().with_name("site.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------- pure rules (tests/smoke.py runs these offline) ----------

def thin_slots(rows, weak):
    """Trial, report only: high-DR pages nobody links to or visits (auto-generated compare pages and the like)."""
    ugc = lambda u: any(urlparse(u).netloc.removeprefix("www.").endswith(d) for d in UGC)
    return [r for r in rows if r not in weak and (r.get("refdomains") or 0) <= 2 and (r.get("traffic") or 0) <= 5
            and not ugc(r["url"])]


def weak_slots(rows, dr, rd):
    """Top-10 organic results a low-DR site can displace: DR <= dr and referring domains <= rd."""
    return [r for r in rows if (r.get("domain_rating") or 0) <= dr and (r.get("refdomains") or 0) <= rd]


def one_liner(kw, patterns):
    return any(re.search(p, kw) for p in patterns)


def trend(row):
    """Multiplier from last month vs the 12-month average volume, 0.5-1.5; keywords first seen in the last
    year count as rising (1.2) at least."""
    v, vm = row.get("volume") or 0, row.get("volume_monthly")
    t = min(1.5, max(0.5, vm / v)) if v and vm is not None else 1.0
    seen = (row.get("first_seen") or "")[:10]
    if seen and (TODAY - datetime.date.fromisoformat(seen)).days < 365:
        t = max(t, 1.2)
    return round(t, 2)


def lane(row, new_in_window, k=K):
    """trending | evergreen, with reasons: volume spike vs the 12-month average, many top-10 pages new in the
    churn window, or a news box in the SERP."""
    why = []
    v, vm = row.get("volume") or 0, row.get("volume_monthly") or 0
    if v and vm / v >= k["trend_spike"]:
        why.append(f"volume {vm} last month = {vm / v:.1f}x the 12-mo average {v}")
    if new_in_window is not None and new_in_window >= k["churn_trending"]:
        why.append(f"{new_in_window}/10 top-10 pages new in {k['churn_days']} days")
    if "news" in (row.get("serp_features") or []):
        why.append("news box in the SERP")
    return ("trending" if why else "evergreen"), why


def fragile(weak, old_urls, k=K):
    """Why a lone weak slot may not last until a new page ranks (weeks): it sits at the DR edge, or it was not in
    the top 10 churn_days ago (a newcomer may only have a freshness boost). Two or more weak slots are not fragile:
    in AI SERPs most weak pages are new, so newness alone says little."""
    why = []
    if len(weak) == 1 and (weak[0].get("domain_rating") or 0) > k["edge_dr"]:
        why.append(f"only weak slot is at the edge (DR {weak[0].get('domain_rating'):g} > {k['edge_dr']})")
    if len(weak) == 1 and old_urls is not None and weak[0]["url"] not in old_urls:
        why.append(f"the only weak page was not in the top 10 {k['churn_days']} days ago")
    return why


def assess(row, fit, now, old_urls, k=K):
    """SERP check + score for one candidate. now = current organic top 10, old_urls = top-10 URLs churn_days ago
    (None if unknown). Returns a dict with score and reject reasons."""
    weak = weak_slots(now, k["weak_dr"], k["weak_rd"])
    words = row["keyword"].lower().split()
    look = [r for r in now if all(w in (r.get("title") or "").lower() for w in words) and (r.get("domain_rating") or 0) < 90]
    landing = [r for r in now if re.search(r"Landing_Page|Core_Page", r.get("page_type") or "")]
    new = len({r["url"] for r in now} - old_urls) if old_urls is not None else None
    clicks = int(statistics.median([r.get("traffic") or 0 for r in weak])) if weak else 0
    best = min(weak, key=lambda r: r["position"]) if weak else None
    est = None  # Ahrefs shows 0 traffic for many new small-site pages (ours included): estimate from TP instead
    if best and clicks < k["min_expected_clicks"] and not best.get("traffic") and row.get("traffic_potential") \
            and old_urls is not None and best["url"] not in old_urls:
        est = min(k["est_cap"], round(row["traffic_potential"] * CTR_RATIO.get(best["position"], .05)))
        clicks = max(clicks, est)
    aio = "ai_overview" in (row.get("serp_features") or [])
    ln, why = lane(row, new, k)
    t = trend(row)
    reject = []
    if len(weak) < k["min_weak_slots"]:
        reject.append(f"weak slots {len(weak)} < {k['min_weak_slots']}")
    elif clicks < k["min_expected_clicks"]:
        reject.append(f"weak slots get ~{clicks} clicks < {k['min_expected_clicks']}")
    if len(landing) >= k["max_landing"]:
        reject.append(f"{len(landing)}/{len(now)} official landing pages")
    if ln == "trending" and weak and len(weak) < k["trending_min_weak"]:
        reject.append(f"trending SERP with {len(weak)} weak slot < {k['trending_min_weak']}: likely gone before we rank")
    if fit <= 0:
        reject.append("fit 0")
    frag = fragile(weak, old_urls, k)
    mult = k["fit_weight"].get(fit, 1) * t * (k["aio_factor"] if aio else 1) * (0.5 if frag else 1)
    return {"keyword": row["keyword"], "kd": row.get("difficulty"), "volume": row.get("volume"),
            "volume_monthly": row.get("volume_monthly"), "parent_topic": row.get("parent_topic"),
            "weak": len(weak), "thin": len(thin_slots(now, weak)), "weak_slot": best and {k2: best.get(k2) for k2 in ("domain_rating", "refdomains", "position", "url")},
            "expected_clicks": clicks, "estimated": est is not None, "tp": row.get("traffic_potential"), "aio": aio,
            "lookalikes": len(look), "crowded": len(look) > k["max_lookalikes"],
            "landing": len(landing), "new_in_window": new, "fit": fit, "trend": t, "lane": ln, "lane_why": why,
            "fragile": frag, "score": round(clicks * mult), "reject": reject}


def verdict(primary, secondaries, serp_rows, rc=RC, sel=None, k=K):
    """Recheck rule. The weak slot is the real gate (KD ignores domain authority); KD is a warning band with
    hysteresis: select at <= kd_max, HOLD only above kd_hold. HOLD if no weak slot is left, or the primary's
    KD > kd_hold and no same-parent secondary is <= kd_max. WARN lines: KD over kd_max, KD up >= kd_jump since
    selection, selected slot gone, lone edge slot, trending pick older than publish_days.
    sel = {"kd", "url", "on", "lane"} from the brief. Returns (PASS|HOLD, reasons, weak slots)."""
    hold, reasons, sel = False, [], sel or {}
    kd, kmax, khold = primary.get("difficulty"), rc["kd_max"], rc["kd_hold"]
    parent = (primary.get("parent_topic") or primary["keyword"]).lower()
    easy = [s for s in secondaries if s.get("difficulty") is not None and s["difficulty"] <= kmax]
    same = [s for s in easy if (s.get("parent_topic") or "").lower() == parent]
    if kd is None:
        reasons.append(f"no KD data for {primary['keyword']!r}")
    elif kd > kmax and same:
        reasons.append(f"primary {primary['keyword']!r} KD {kd} > {kmax}, but {same[0]['keyword']!r} (KD "
                       f"{same[0]['difficulty']}, same parent topic {parent!r}) is still in reach: lead with it")
    elif kd > khold:
        hold = True
        reasons.append(f"primary {primary['keyword']!r} KD {kd} > {khold} and no secondary keyword in parent "
                       f"topic {parent!r} is at KD <= {kmax}")
        if easy:  # other parent topic = another SERP: a new angle for the editor, not an automatic pass
            reasons.append("in reach but under other parent topics (re-brief to target one?): " + ", ".join(
                f"{s['keyword']!r} KD {s['difficulty']} ({s.get('parent_topic')!r})" for s in easy))
    elif kd > kmax:
        reasons.append(f"WARN primary {primary['keyword']!r} KD {kd} > {kmax} (HOLD above {khold})")
    else:
        reasons.append(f"primary {primary['keyword']!r} KD {kd} <= {kmax}")
    skd = int(sel["kd"]) if str(sel.get("kd") or "").isdigit() else None
    if skd is not None and kd is not None:
        rose = kd - skd >= k["kd_jump"]
        reasons.append(f"{'WARN ' if rose else ''}KD at selection {skd} ({sel.get('on')}), now {kd}"
                       + (": rising fast, publish now or drop" if rose else ""))
    weak = weak_slots(serp_rows, rc["weak_dr"], rc["weak_rd"])
    if not weak:
        hold = True
        reasons.append(f"no weak slot (DR <= {rc['weak_dr']}, RD <= {rc['weak_rd']}) left in the top 10")
    else:
        w = min(weak, key=lambda r: r["position"])
        reasons.append(f"{len(weak)} weak slot(s); best #{w['position']} DR {w.get('domain_rating')} "
                       f"RD {w.get('refdomains')} {w['url']}")
        reasons += [f"WARN {f}" for f in fragile(weak, None, k)]
    if sel.get("url"):
        kept = any(r["url"] == sel["url"] for r in serp_rows)
        reasons.append(f"{'' if kept else 'WARN '}selected weak slot {'still' if kept else 'no longer'} in the top 10")
    if sel.get("lane") == "trending" and re.match(r"\d{4}-\d\d-\d\d$", sel.get("on") or ""):
        age = (TODAY - datetime.date.fromisoformat(sel["on"])).days
        if age > k["publish_days"]:
            reasons.append(f"WARN trending pick selected {age} days ago (> {k['publish_days']}): publish now or re-select")
    return ("HOLD" if hold else "PASS"), reasons, weak


def slugify(s):
    s = re.sub(r"\b(19|20)\d\d\b", " ", s.lower())  # no year in slugs (it dates the URL)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


# ---------- Ahrefs calls ----------

def matching(seeds, limit, where_extra=()):
    where = {"and": [{"field": "difficulty", "is": ["lte", K["kd_max"]]},
                     {"field": "volume", "is": ["gte", K["min_volume"]]},
                     {"field": "traffic_potential", "is": ["gte", K["min_tp"]]},
                     {"field": "serp_domain_rating_top10_min", "is": ["lte", K["weak_dr"]]},
                     {"field": "intents.navigational", "is": ["eq", False]}, *where_extra]}
    return ahrefs.get("/keywords-explorer/matching-terms", select=KW_SEL, country=K["country"],
                      keywords=",".join(seeds), limit=limit, order_by="traffic_potential:desc",
                      where=json.dumps(where)).get("keywords", [])


def overview(kws):
    """Keywords Explorer rows for kws (batches of 50), keyed by lowercase keyword."""
    out = {}
    for i in range(0, len(kws), 50):
        for r in ahrefs.get("/keywords-explorer/overview", select=KW_SEL, country=K["country"],
                            keywords=",".join(kws[i:i + 50])).get("keywords", []):
            out[r["keyword"].lower()] = r
    return out


def enrich(rows, dropped):
    """Peer rows come from site-explorer without trend, parent topic or first-seen: fill them from Keywords
    Explorer. Keywords with a year ("... 2026") are judged by their yearless form (titles carry no year, and the
    year's volume dies with it); the yearless row replaces them, or they are dropped."""
    bare = [k for k, r in rows.items() if r.get("volume_monthly") is None and not r.get("parent_topic")]
    years = {k: " ".join(YEAR.sub(" ", k).split()) for k in rows if YEAR.search(k)}
    got = overview(sorted(set(bare) | set(years.values()) - set(years)))
    for k in bare:
        rows[k].update({f: got[k].get(f) for f in KW_SEL.split(",")[1:]} if k in got else {})
    for k, plain in years.items():
        r = rows.pop(k)
        if plain in got:
            rows.setdefault(plain, {**got[plain], "sources": []})["sources"] += r["sources"] + [f"year-stripped:{k}"]
        else:
            dropped["year"].append(k)
    return len(bare), len(years)


def serp_top10(kw, date=None, select=SERP_SEL):
    out = ahrefs.get("/serp-overview/serp-overview", select=select, country=K["country"], keyword=kw,
                     top_positions=10, type="organic", date=date and f"{date}T00:00:00")
    return [r for r in out.get("positions", []) if r.get("url")]


def peer_keywords(domain, limit):
    where = {"and": [{"field": "best_position", "is": ["lte", 10]}, {"field": "volume", "is": ["gte", K["min_volume"]]},
                     {"field": "keyword_difficulty", "is": ["lte", K["kd_max"]]}]}
    out = ahrefs.get("/site-explorer/organic-keywords", select="keyword,volume,keyword_difficulty,best_position",
                     target=domain, mode="subdomains", date=str(TODAY - datetime.timedelta(days=3)),
                     country=K["country"], limit=limit, order_by="volume:desc", where=json.dumps(where))
    return [{"keyword": r["keyword"], "volume": r.get("volume"), "difficulty": r.get("keyword_difficulty"),
             "volume_monthly": None, "parent_topic": None, "serp_features": [], "first_seen": None}
            for r in out.get("keywords", [])]


# ---------- commands ----------

def auto_peers(run, n):
    """Low-DR domains that held weak slots in earlier runs: they rank where we can, so their keywords are
    candidates too. Most frequent first, at most n, configured peers and UGC excluded."""
    seen = []
    for f in run.parent.glob("*/check.json"):
        seen += [urlparse(a["weak_slot"]["url"]).netloc.removeprefix("www.")
                 for a in json.loads(f.read_text(encoding="utf-8")) if a.get("weak_slot")]
    own = urlparse(CFG["site"]["url"]).netloc.removeprefix("www.")
    skip = set(K["peers"]) | {own} | set(UGC)
    return [d for d, _ in sorted(((d, seen.count(d)) for d in set(seen) if d not in skip), key=lambda x: -x[1])][:n]


def cmd_pool(run, limit, light=False):
    """light: the mid-week run (fewer rows per source, no auto peers): fresh trending keywords at low cost."""
    run.mkdir(parents=True, exist_ok=True)
    rows, notes = {}, []
    limit = K["light"]["pool_limit"] if light else limit
    extra = [] if light else auto_peers(run, K["auto_peers"])
    sources = [(f"seed:{g}", lambda s=s: matching(s, limit)) for g, s in K["seeds"].items()]
    sources += [(f"peer:{d}", lambda d=d: peer_keywords(d, limit)) for d in K["peers"]]
    sources += [(f"auto-peer:{d}", lambda d=d: peer_keywords(d, min(limit, 10))) for d in extra]
    for name, fetch in sources:
        try:
            got = fetch()
        except ahrefs.BudgetSpent as e:
            notes.append(f"{e}; skipped {name} and later sources")
            break
        for r in got:
            rows.setdefault(r["keyword"].lower(), {**r, "sources": []})["sources"].append(name)
        print(f"{name}: {len(got)} rows", file=sys.stderr)
    dropped = {"one-liner": [], "dead spike": [], "kd": [], "year": []}
    try:
        print("enriched %d peer rows, %d year keywords" % enrich(rows, dropped), file=sys.stderr)
    except ahrefs.BudgetSpent as e:
        notes.append(f"{e}; peer rows not enriched (no trend / parent topic)")
    keep = []
    for kw, r in rows.items():
        if one_liner(kw, K["one_liners"]):
            dropped["one-liner"].append(kw)
        elif r.get("volume_monthly") is not None and r["volume_monthly"] < 0.5 * (r.get("volume") or 0):
            dropped["dead spike"].append(kw)
        elif r.get("difficulty") is None or r["difficulty"] > K["kd_max"]:
            dropped["kd"].append(kw)
        else:
            keep.append({**r, "trend": trend(r)})
    keep.sort(key=lambda r: -(r.get("traffic_potential") or r.get("volume") or 0))
    striking = None
    if CFG["gsc"].get("property"):  # our own near-misses: refresh candidates, never new briefs
        import subprocess
        f = run / "striking.json"
        p = subprocess.run([sys.executable, str(Path(__file__).absolute().with_name("gsc.py")), "striking",
                            "--json", str(f)], capture_output=True, text=True, encoding="utf-8")
        striking = json.loads(f.read_text(encoding="utf-8")) if p.returncode == 0 and f.exists() else \
            {"error": (p.stderr or p.stdout).strip()[-300:]}
    out = {"date": str(TODAY), "light": light, "units": ahrefs.UNITS["used"], "notes": notes, "candidates": keep,
           "dropped": dropped, "striking": striking}
    (run / "pool.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{run / 'pool.json'}: {len(keep)} candidates, dropped "
          + ", ".join(f"{k} {len(v)}" for k, v in dropped.items()) + (f"; {'; '.join(notes)}" if notes else ""))


# words that do not change the searcher's intent; price words fold into one token ("claude cost" = "claude pricing")
ISTOP = set("a an and are as at be best by can do does for from how in into is it its of on or the to vs what when "
            "where which why with you your much get list top free comparison compared".split())
PRICE = {"price", "pricing", "cost", "plan", "subscription", "fee"}


def intent(kw):
    """Order-free key of a keyword's intent: 'best free coding ai' == 'free ai coding'."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", (kw or "").lower()):
        if w in ISTOP:
            continue
        w = w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        out.add("PRICE" if w in PRICE else w)
    return frozenset(out - {"ai"} if len(out) > 2 else out)  # "claude ai pricing" = "claude pricing"; "ai coding" keeps "ai"


def taken(site):
    """{intent: slug} for every live post (slug words) and every article job in the workspace (brief primary and
    secondary keywords), so a candidate already covered goes to the refresh lane instead of a new brief."""
    reg = {}
    for f in glob.glob(str(config.ROOT / "work/*/*/brief.txt")):
        b = site.read_brief(f)
        for k in [b["kw"], *b["kw2"]] if b["slug"] else []:
            reg.setdefault(intent(k), b["slug"])
    for stem in site.adapter.live_posts():
        reg.setdefault(intent(stem.replace("-", " ")), stem)
    return {k: v for k, v in reg.items() if len(k) >= 2}


def reserve(site):
    """Drafts not live yet: job folders (work/<date>-*/<slug>) under 14 days old with an article or a plan,
    minus drafts a recheck HOLDs."""
    live, out = set(site.adapter.live_posts()), set()
    for pat in ("work/*/*/article.md", "work/*/*/plan-review.md"):
        for f in glob.glob(str(config.ROOT / pat)):
            d = Path(f).parent
            m = re.match(r"(\d{4}-\d\d-\d\d)", d.parent.name)
            held = (d / "recheck.json").exists() and '"HOLD"' in (d / "recheck.json").read_text(encoding="utf-8")
            if m and (TODAY - datetime.date.fromisoformat(m[1])).days < 14 and d.name not in live and not held:
                out.add(d.name)
    return sorted(out)


def cmd_check(run, target=None):
    pool = json.loads((run / "pool.json").read_text(encoding="utf-8"))
    light = bool(pool.get("light"))
    max_checks = K["light"]["serp_checks"] if light else K["serp_checks"]
    site = blogsite()
    res = reserve(site)
    # enough picks to publish daily until the run after next (Thursday tops up), plus the reserve
    need = target if target is not None else max(0, min(K["briefs"], (4 if light else 7) + K["reserve"] - len(res)))
    fits = json.loads((run / "fit.json").read_text(encoding="utf-8")) if (run / "fit.json").exists() else {}
    fit = lambda kw: (fits.get(kw) or fits.get(kw.lower()) or {"fit": 1}).get("fit", 1)
    cands = [r for r in pool["candidates"] if fit(r["keyword"]) > 0]
    # own volume first: a big parent-topic TP does not make a 100-search variant win clicks
    cands.sort(key=lambda r: (-(r.get("volume") or 0) * K["fit_weight"].get(fit(r["keyword"]), 1) * r["trend"],
                              -(r.get("traffic_potential") or 0)))
    then = str(TODAY - datetime.timedelta(days=K["churn_days"]))
    prev = {}  # earlier runs next to this one (oldest first): KD drift and recent verdicts
    for f in sorted(run.parent.glob("*/check.json")):
        if f.parent != run and re.match(r"\d{4}-\d\d-\d\d", f.parent.name):
            for x in json.loads(f.read_text(encoding="utf-8")):
                prev.setdefault(x["keyword"].lower(), []).append((f.parent.name, x))
    def recent(kw):  # checked within skip_days, or rejected for no usable weak slot within reject_skip_days
        for d, x in reversed(prev.get(kw.lower(), [])):
            age = (TODAY - datetime.date.fromisoformat(d[:10])).days
            if age < K["skip_days"] or (age < K["reject_skip_days"] and any(y.startswith("weak slots") for y in x.get("reject", []))):
                return d
    skipped = [(r["keyword"], recent(r["keyword"])) for r in cands if recent(r["keyword"])]
    cands = [r for r in cands if not recent(r["keyword"])]
    reg, results, notes, picks, backups, heads, folded = taken(site), [], [], [], [], {}, []
    for r in cands:
        if len(picks) >= need or len(results) >= max_checks:
            break
        key = intent(r["keyword"])
        if key in reg:
            folded.append(f"{r['keyword']}: covered by {CFG['site']['blog_path']}{reg[key]}/ (refresh it)")
            continue
        if key in heads:  # same intent as a keyword already checked this run: no second SERP check
            h = heads[key]
            if h in picks or h in backups:
                h.setdefault("merged", []).append(r["keyword"])
            folded.append(f"{r['keyword']}: same intent as '{h['keyword']}'")
            continue
        try:
            now = serp_top10(r["keyword"])
            old = {x["url"] for x in serp_top10(r["keyword"], then, select="position,url")}
        except ahrefs.BudgetSpent as e:
            notes.append(f"{e}: stopped after {len(results)} SERP checks")
            break
        a = assess(r, fit(r["keyword"]), now, old)
        heads[key] = a
        a["why_fit"] = (fits.get(r["keyword"]) or {}).get("why", "")
        kd0 = [(d, x.get("kd")) for d, x in prev.get(r["keyword"].lower(), []) if x.get("kd") is not None]
        if kd0 and a["kd"] is not None and a["kd"] - kd0[0][1] >= K["kd_jump"]:
            a["fragile"].append(f"KD {kd0[0][1]} -> {a['kd']} since {kd0[0][0]}")
            a["score"] = round(a["expected_clicks"] * a["fit"] * a["trend"] * 0.5)
        # Keyword-only overlap is noisy: drop only when a live post's slug words all appear in the keyword
        # (ai-bubble vs "ai bubble burst") or the score is high; mid scores become a note for the editor.
        kw_words = set(re.findall(r"[a-z0-9]+", r["keyword"].lower()))
        near = [(n, s) for n, s, _ in site.overlap("", r["keyword"], r["keyword"], [])
                if n >= site.OVERLAP]
        same = [(n, s) for n, s in near if n >= K.get("cannibal_min", 40) or set(s.split("-")) <= kw_words]
        a["cannibal"] = [f"{CFG['site']['blog_path']}{s}/ ({n})" for n, s in same]
        a["near"] = [f"{CFG['site']['blog_path']}{s}/ ({n})" for n, s in near if (n, s) not in same]
        results.append(a)
        if a["reject"] or a["cannibal"]:
            continue
        # one article per search intent: same weak-slot page or parent topic -> fold into the earlier pick
        twin = next((p for p in picks + backups if (a["weak_slot"] and p["weak_slot"] and a["weak_slot"]["url"] == p["weak_slot"]["url"])
                     or (a.get("parent_topic") and (a["parent_topic"].lower() in (p["keyword"], (p.get("parent_topic") or "").lower())))), None)
        if twin:
            twin.setdefault("merged", []).append(a["keyword"])
            a["reject"] = [f"same intent as '{twin['keyword']}': merged into its brief"]
        elif a["crowded"] and a["fragile"]:  # many lookalikes and a weak slot that may not last: spare only
            a["backup"] = "crowded SERP and a fragile weak slot"
            backups.append(a)
        else:
            picks.append(a)
    picks.sort(key=lambda a: -a["score"])
    notes.append(f"target {need} picks = {4 if light else 7} days + reserve {K['reserve']} - {len(res)} drafts not live"
                 f" ({', '.join(res) or 'none'}); got {len(picks)} after {len(results)} SERP checks"
                 + ("" if len(picks) >= need else f": SHORT by {need - len(picks)}, widen seeds or the budget"))
    notes += [f"not SERP-checked: {x}" for x in folded]
    (run / "check.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    notes += [f"skipped {len(skipped)} keywords checked in the last {K['skip_days']} days (or rejected for no weak slot in the last {K['reject_skip_days']}): "
              + ", ".join(f"{k} ({d})" for k, d in skipped)] if skipped else []
    write_selection(run, pool, results, picks, notes, backups)
    for a in picks + backups:
        write_brief(run, a, pool)
    print(f"{run / 'SELECTION.md'}: {len(picks)} picks (target {need}), {len(backups)} backups, {len(results)} checked; "
          f"briefs in {run / 'briefs'}")


def secondaries(a, pool, n=5):
    pt = (a.get("parent_topic") or a["keyword"]).lower()
    rest = [r["keyword"] for r in pool["candidates"] if r["keyword"] != a["keyword"] and r["keyword"] not in a.get("merged", [])
            and ((r.get("parent_topic") or "").lower() == pt or a["keyword"] in r["keyword"])]
    return (a.get("merged", []) + rest)[:n]


def weak_text(w):
    return f"DR {w['domain_rating']:g}, RD {w['refdomains']}, #{w['position']}, {w['url']}" if w else "none"


def write_selection(run, pool, results, picks, notes, backups=()):
    row = lambda a: (f"| {a['keyword']} | {a['volume']} / {a['volume_monthly'] if a['volume_monthly'] is not None else '-'} "
                     f"| {a['kd']} | {weak_text(a['weak_slot'])} -> {'~' if a.get('estimated') else ''}{a['expected_clicks']}{' (AIO)' if a.get('aio') else ''} | {a['lookalikes']}"
                     f"{' (crowded)' if a['crowded'] else ''} | {a['new_in_window']} | {a['fit']} | {a['trend']} "
                     f"| {a['lane']} | {a['score']} |")
    head = ["| Keyword | SV / last month | KD | Weak slot (DR, RD, pos) -> its clicks | Lookalikes | New in window "
            "| Fit | Trend | Lane | Score |", "|---|---|---|---|---|---|---|---|---|---|"]
    out = [f"# Keyword selection ({pool['date']})", "",
           f"Rules: docs/PROCESS.md. Hard filters: KD <= {K['kd_max']}, a DR <= {K['weak_dr']} page in the top 10, "
           f"volume >= {K['min_volume']}, TP >= {K['min_tp']}. Weak slot = DR <= {K['weak_dr']} and RD <= {K['weak_rd']}. "
           f"Score = expected clicks x fit weight x trend x {K['aio_factor']} with an AI Overview, halved when fragile; ~ = clicks estimated from TP. New in window = top-10 URLs not there {K['churn_days']} days ago.",
           f"Ahrefs units: pool {pool['units']}, check {ahrefs.UNITS['used']}.", "", "## Picks", "", *head,
           *[row(a) for a in picks], ""]
    for a in picks:
        out.append(f"- **{a['keyword']}**: lane {a['lane']}" + (f" ({'; '.join(a['lane_why'])})" if a["lane_why"] else "")
                   + (f"; fit: {a['why_fit']}" if a.get("why_fit") else "")
                   + (f"; check overlap with {', '.join(a['near'])}" if a.get("near") else "")
                   + (f"; FRAGILE (score halved): {'; '.join(a['fragile'])}" if a.get("fragile") else ""))
    out += ["## Backups (briefs drafted; use when a pick is dropped)", "", *head, *[row(a) for a in backups], ""]
    out += [f"- **{a['keyword']}**: {a['backup']}; {'; '.join(a['fragile'])}" for a in backups] or ["(none)"]
    rest = [a for a in results if a not in picks and a not in backups]
    out += ["", "## Checked, not picked", "", *head, *[row(a) for a in rest], ""]
    out += [f"- {a['keyword']}: " + "; ".join(a["reject"] + [f"live post on this intent {c}: refresh it instead"
                                                             for c in a["cannibal"]] or ["ranked below the picks"])
            for a in rest]
    trial = [a for a in rest if a.get("thin") and any(x.startswith("weak slots 0") for x in a["reject"])]
    out += ["", "## Trial: thin slots (report only, not used in the score)", "",
            "Rejected for no weak slot, but the top 10 holds pages with RD <= 2 and ~0 traffic on any DR (e.g. auto-made",
            "compare pages). The pool's DR filter already removed keywords with no DR <= 20 page, so this undercounts.", ""]
    out += [f"- {a['keyword']}: {a['thin']} thin slot(s), volume {a['volume']}, KD {a['kd']}" for a in trial] or ["(none)"]
    st = pool.get("striking")
    out += ["", "## Refresh existing pages (GSC striking distance)", ""]
    if isinstance(st, list) and st:
        out += ["| Query | Page | Impr. | Pos. |", "|---|---|---|---|"]
        out += [f"| {s['query']} | {urlparse(s['page']).path} | {s['impressions']:.0f} | {s['position']:.1f} |" for s in st[:20]]
    else:
        out.append(f"(none{': ' + st['error'] if isinstance(st, dict) else ''})")
    out += ["", "## Notes", "", *([f"- {n}" for n in pool.get("notes", []) + notes] or ["(none)"])]
    (run / "SELECTION.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def write_brief(run, a, pool):
    (run / "briefs").mkdir(exist_ok=True)
    slug = slugify(a["keyword"])
    text = f"""Primary Keyword: {a['keyword']}
Secondary Keywords: {', '.join(secondaries(a, pool)) or '<2-5 variants>'}

{config.mention_field()}: none

Lane: {a['lane']}
Selected On: {pool['date']}
Selected KD: {a['kd']}
Selected Weak Slot: {weak_text(a['weak_slot'])}
Why We Win: <one line: what this article will have that the top 3 lack>

Meta Title: <title with the primary keyword, <= 60 chars>

Meta Description: <120-160 chars with the primary keyword>

Slug: {slug}

Word Count: <lo>-<hi> words

H2: <first H2: the short answer>
"""
    (run / "briefs" / f"{slug}.txt").write_text(text, encoding="utf-8")


def cmd_recheck(brief, out):
    b = blogsite().read_brief(brief)
    out = Path(out) if out else Path(brief).with_name("recheck.json")
    res = {"brief": str(brief), "date": str(TODAY), "lane": b["lane"], "selected_on": b["selected_on"],
           "selected_kd": b["selected_kd"], "selected_weak_slot": b["selected_weak"]}
    if b["kw_guessed"] or not ahrefs.has_key():
        res.update(verdict="SKIP", reasons=["brief has no Primary Keyword line" if b["kw_guessed"] else "no Ahrefs key"])
    else:
        kws = [b["kw"], *b["kw2"]][:8]
        ov = overview(kws)
        rows = [ov.get(k, {"keyword": k, "difficulty": None}) for k in kws]
        serp = serp_top10(b["kw"], select="position,url,domain_rating,refdomains")
        sel = {"kd": b["selected_kd"], "on": b["selected_on"], "lane": b["lane"],
               "url": (re.search(r"https?://\S+", b["selected_weak"] or "") or [None])[0]}
        v, reasons, weak = verdict(rows[0], rows[1:], serp, sel=sel)
        res.update(verdict=v, reasons=reasons, keywords=rows, weak_slots=weak, units=ahrefs.UNITS["used"])
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    warns = sum(r.startswith("WARN") for r in res["reasons"])
    print(f"RECHECK {res['verdict']} {b['kw']!r} (lane {b['lane']}){f' ({warns} warnings)' if warns else ''} -> {out}")
    for r in res["reasons"]:
        print(f"  - {r}")
    return res["verdict"]


def cmd_held(pattern, run):
    dirs = [Path(d) for d in glob.glob(str(config.ROOT / pattern) if not Path(pattern).is_absolute() else pattern)]
    held = [d for d in dirs if (d / "recheck.json").exists()
            and json.loads((d / "recheck.json").read_text(encoding="utf-8")).get("verdict") == "HOLD"]
    if not held:
        print(f"no held drafts under {pattern}")
    for d in held:
        old = json.loads((d / "recheck.json").read_text(encoding="utf-8"))
        print(f"{d.name}: HOLD since {old['date']}: {'; '.join(old['reasons'])[:200]}")
        if run:
            try:
                v = cmd_recheck(d / "brief.txt", d / "recheck.json")
            except ahrefs.BudgetSpent as e:
                print(f"  {e}; stopped")
                break
            print(f"  -> {v}{': can be released (rerun seo-article / seo-publish)' if v == 'PASS' else ''}")


def cmd_serp(kw):
    site_dir = config.ROOT / CFG["site"]["repo"]
    if not site_dir.is_dir():  # checked before any Ahrefs call
        sys.exit(f"site checkout not found: {site_dir} (clone your site repo there first)")
    rows = serp_top10(kw)
    weak = weak_slots(rows, K["weak_dr"], K["weak_rd"])
    print(f"\n== {kw}")
    for r in rows:
        host = urlparse(r["url"]).netloc.removeprefix("www.")
        tag = "weak" if r in weak else "ugc" if any(host == d or host.endswith("." + d) for d in UGC) else ""
        print(f"  {r['position']:>2}  DR {r.get('domain_rating') or 0:>4g}  RD {r.get('refdomains') or 0:>5}  "
              f"traffic {r.get('traffic') or 0:>6}  {tag:<4}  {r['url'][:90]}")
    print(f"  weak slots: {len(weak)} (DR <= {K['weak_dr']}, RD <= {K['weak_rd']}; need >= {K['min_weak_slots']})")
    s = blogsite()
    same = [(n, x) for n, x, _ in s.overlap("", kw, kw, [])[:3] if n >= s.OVERLAP]
    if same:
        print("  live posts on this intent (refresh one instead of a new URL?): "
              + ", ".join(f"{CFG['site']['blog_path']}{x}/ ({n})" for n, x in same))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["ideas", "serp", "pool", "check", "recheck", "held"])
    p.add_argument("args", nargs="+")
    p.add_argument("--budget", type=int, help="stop new Ahrefs calls after this many units")
    p.add_argument("--limit", type=int, default=K["pool_limit"], help="rows per source call (pool, ideas)")
    p.add_argument("--out", help="recheck: output file (default <brief dir>/recheck.json)")
    p.add_argument("--target", type=int, help="check: picks wanted (default: days to cover + reserve - drafts not live)")
    p.add_argument("--no-run", action="store_true", help="held: list only, no recheck")
    p.add_argument("--light", action="store_true", help="pool: mid-week run (fewer rows, no auto peers; check caps SERP checks)")
    a = p.parse_args()
    ahrefs.UNITS["budget"] = a.budget
    code = 0
    try:
        if a.cmd == "ideas":
            for r in matching(a.args, a.limit):
                print(f"{r['keyword']:<50} SV {r.get('volume') or 0:>7}  KD {r.get('difficulty')!s:>4}  "
                      f"last month {r.get('volume_monthly') or 0:>7}  parent: {r.get('parent_topic') or '-'}")
        elif a.cmd == "serp":
            for t in a.args:
                cmd_serp(t)
        elif a.cmd == "pool":
            cmd_pool(Path(a.args[0]), a.limit, a.light)
        elif a.cmd == "check":
            cmd_check(Path(a.args[0]), a.target)
        elif a.cmd == "recheck":
            code = 4 if cmd_recheck(a.args[0], a.out) == "HOLD" else 0
        else:
            cmd_held(a.args[0], not a.no_run)
    except ahrefs.BudgetSpent as e:
        print(e)
    print(f"Ahrefs units used: {ahrefs.UNITS['used']}")
    sys.exit(code)
