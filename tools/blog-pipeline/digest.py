"""Daily traffic digest: did blog traffic go up, and why. Read-only (GA4 Data API + Search Console).

  python tools/blog-pipeline/digest.py [--slack]   -> <workspace>/work/<today>-digest/digest.md (also printed);
                                                     --slack also posts it to SLACK_WEBHOOK_URL (.env)
Language: digest.lang in site.yaml (en | zh).

Verdict = last 7 days vs the 7 before, judged against the 4 weeks before that (normal range), so weekends
and single days do not trigger it. Search Console figures lag ~3 days and say so. Auth: as gsc.py (the same
service account needs the Viewer role on ga4.property).
"""
import datetime
import glob
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).absolute().parent))
import config  # noqa: E402
import gsc  # noqa: E402

GA_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
D = datetime.timedelta


def ga_daily(prop, tok, start, end, path=None, organic=False):
    """{date: sessions}; path limits to sessions that viewed a page under it."""
    filters = []
    if path:
        filters.append({"filter": {"fieldName": "pagePath", "stringFilter": {"matchType": "BEGINS_WITH", "value": path}}})
    if organic:
        filters.append({"filter": {"fieldName": "sessionDefaultChannelGroup", "stringFilter": {"value": "Organic Search"}}})
    body = {"dateRanges": [{"startDate": str(start), "endDate": str(end)}], "dimensions": [{"name": "date"}],
            "metrics": [{"name": "sessions"}], "limit": 1000}
    if filters:
        body["dimensionFilter"] = {"andGroup": {"expressions": filters}}
    req = urllib.request.Request(f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport",
                                 json.dumps(body).encode(), {"Authorization": f"Bearer {tok}",
                                                             "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        rows = json.load(r).get("rows", [])
    return {datetime.datetime.strptime(x["dimensionValues"][0]["value"], "%Y%m%d").date():
            int(x["metricValues"][0]["value"]) for x in rows}


def week(daily, end, k=0):
    """Sum of the 7 days ending k weeks before end."""
    e = end - D(days=7 * k)
    return sum(daily.get(e - D(days=i), 0) for i in range(7))


TEXT = {
    "en": dict(title="Traffic digest {d}", ses=("Blog sessions", "Blog sessions from organic search", "Site sessions"),
               v="{n}: {a} last 7 days vs {b} the 7 before ({p:+.0%}), {s} (prior 4 weeks {lo}-{hi})",
               st=("above normal range", "BELOW normal range", "within normal range"),
               yday="Yesterday ({y}): blog {a}, site {b}; same day last week: blog {c}, site {d}",
               search="Search (blog, {a} to {b}, data lags ~3 days)", clicks="Clicks {a:.0f} vs {b:.0f} ({p:+.0%}); impressions {c:.0f} vs {d:.0f} ({q:+.0%})",
               p1="Page one, primary keyword (28 days, avg position <= 10, >= 10 impressions): {a} of {n} posts 28+ days old (the 28 days before: {b})",
               p1q="Page one, any query (7 days, short queries only): {a} posts / {b} queries vs {c} / {d} the week before",
               up="Up", down="Down", none="none", tq="top query", cl="clicks",
               new="New posts (last 14 days)", pub="published", first="first click {d} (day {n})", nodata="no search data yet", noclk="no clicks yet",
               ref="Refreshed posts (clicks a day, before vs after the update)", upd="updated", flags="Red flags", zero="{p} went from {n} clicks to 0"),
    "zh": dict(title="流量简报 {d}", ses=("博客访问", "其中来自搜索的博客访问", "全站访问"),
               v="{n}：最近 7 天 {a}，前 7 天 {b}（{p:+.0%}），{s}（过去 4 周每周 {lo}–{hi}）",
               st=("高于正常范围", "低于正常范围", "在正常范围内"),
               yday="昨天（{y}）：博客 {a}，全站 {b}；上周同一天：博客 {c}，全站 {d}",
               search="搜索（博客，{a} 至 {b}，GSC 数据晚约 3 天）", clicks="点击 {a:.0f}，前一周 {b:.0f}（{p:+.0%}）；展示 {c:.0f}，前一周 {d:.0f}（{q:+.0%}）",
               p1="主关键词在第一页（28 天平均排名 ≤ 10，曝光 ≥ 10）：发布满 28 天的 {n} 篇中 {a} 篇（前 28 天：{b} 篇）",
               p1q="任意搜索词在第一页（7 天，不含长问句）：{a} 篇 / {b} 个词，前一周 {c} 篇 / {d} 个词",
               up="涨得最多", down="跌得最多", none="无", tq="主要搜索词", cl="次点击",
               new="新文章（最近 14 天）", pub="发布于", first="第一次点击 {d}（第 {n} 天）", nodata="还没有搜索数据", noclk="还没有点击",
               ref="改稿文章（每天点击，改稿前 → 改稿后）", upd="改稿于", flags="异常提醒", zero="{p} 点击从 {n} 次降到 0"),
}


def verdict(T, name, daily, end):
    now, prev = week(daily, end), week(daily, end, 1)
    base = [week(daily, end, k) for k in range(1, 5)]
    lo, hi = min(base), max(base)
    pct = (now - prev) / prev if prev else 0
    s = T["st"][0] if now > hi * 1.1 else T["st"][1] if now < lo * 0.9 else T["st"][2]
    return T["v"].format(n=name, a=now, b=prev, p=pct, s=s, lo=lo, hi=hi), now < lo * 0.9 and pct < -0.3


def primary_keywords():
    """{slug: primary keyword} from briefs in the workspace's run folders."""
    out = {}
    for f in glob.glob(str(config.ROOT / "work/*/*/brief.txt")) + glob.glob(str(config.ROOT / "work/*/briefs/*.txt")):
        t = Path(f).read_text(encoding="utf-8")
        m, k = re.search(r"^Slug:\s*(\S+)", t, re.M), re.search(r"^Primary Keyword:\s*(.+)$", t, re.M)
        if m and k:
            out.setdefault(m.group(1), k.group(1).strip().lower())
    return out


def main(slack=False):
    c = config.load()
    T = TEXT.get(c.get("digest", {}).get("lang", "en"), TEXT["en"])
    g, prop = gsc.settings(), c["ga4"]["property"] or sys.exit("set ga4.property in site.yaml")
    today = datetime.date.today()
    y = today - D(days=1)
    gt = gsc.token(g, GA_SCOPE)
    blog = c["site"]["blog_path"]
    site = ga_daily(prop, gt, y - D(days=34), y)
    bl = ga_daily(prop, gt, y - D(days=34), y, blog)
    org = ga_daily(prop, gt, y - D(days=34), y, blog, organic=True)

    out, flags = [f"# {T['title'].format(d=today)}", ""], []
    for name, d in zip(T["ses"], (bl, org, site)):
        line, bad = verdict(T, name, d, y)
        out.append(f"- {line}")
        flags += [line] if bad else []
    out += ["", T["yday"].format(y=f"{y:%m-%d}", a=bl.get(y, 0), b=site.get(y, 0), c=bl.get(y - D(days=7), 0),
                                 d=site.get(y - D(days=7), 0)), ""]

    # Search Console: blog pages, 7 days ending 3 days ago vs the 7 before
    st = gsc.token(g)
    e = today - D(days=3)
    path = lambda u: urllib.parse.urlparse(u).path
    slug = lambda u: path(u).strip("/").split("/")[-1]
    ex = [re.compile(x) for x in g.get("exclude_queries", [])]
    ok = lambda r: path(r["keys"][0]).startswith(blog) and not any(x.search(r["keys"][1]) for x in ex)
    rows = [r for r in gsc.query(g, st, e - D(days=13), e, ["date", "page"]) if path(r["keys"][1]).startswith(blog)]
    cur, pre, first = {}, {}, {}
    for r in rows:
        d, p = datetime.date.fromisoformat(r["keys"][0]), path(r["keys"][1])
        b = (cur if d > e - D(days=7) else pre).setdefault(p, [0, 0])
        b[0] += r["clicks"]; b[1] += r["impressions"]
        if r["clicks"] and (p not in first or d < first[p]):
            first[p] = d
    tc, pc = sum(v[0] for v in cur.values()), sum(v[0] for v in pre.values())
    ti, pi = sum(v[1] for v in cur.values()), sum(v[1] for v in pre.values())
    out += [f"## {T['search'].format(a=e - D(days=6), b=e)}", "",
            "- " + T["clicks"].format(a=tc, b=pc, p=(tc - pc) / pc if pc else 0, c=ti, d=pi, q=(ti - pi) / pi if pi else 0)]

    # page one: primary keyword (from the brief, else the post's top short query), 28 days vs the 28 before
    posts = gsc.live_posts()
    prim, short = primary_keywords(), lambda q: len(q.split()) <= 8
    def page_one(start, end):
        by = {}
        for r in gsc.query(g, st, start, end, ["page", "query"]):
            if ok(r):
                by.setdefault(slug(r["keys"][0]), []).append(r)
        old = [slug(u) for u, (pub, _) in posts.items() if pub and datetime.date.fromisoformat(pub) <= end - D(days=27)]
        hit = 0
        for s_ in old:
            rs = by.get(s_, [])
            kw = prim.get(s_) or next((r["keys"][1] for r in sorted(rs, key=lambda r: -r["impressions"]) if short(r["keys"][1])), None)
            hit += any(r["keys"][1] == kw and r["position"] <= 10 and r["impressions"] >= 10 for r in rs)
        return hit, len(old)
    a, n = page_one(e - D(days=27), e)
    b, _ = page_one(e - D(days=55), e - D(days=28))
    out.append("- " + T["p1"].format(a=a, n=n, b=b))

    qs = {}
    for r in gsc.query(g, st, e - D(days=6), e, ["page", "query"]):
        qs.setdefault(path(r["keys"][0]), []).append(r)
    def any_q(rs):
        hits = [r for r in rs if ok(r) and short(r["keys"][1]) and r["position"] <= 10 and r["impressions"] >= 10]
        return len({path(r["keys"][0]) for r in hits}), len(hits)
    n7, p7 = any_q([r for v in qs.values() for r in v]), any_q(gsc.query(g, st, e - D(days=13), e - D(days=7), ["page", "query"]))
    out.append("- " + T["p1q"].format(a=n7[0], b=n7[1], c=p7[0], d=p7[1]))
    top_q = lambda p: max(qs.get(p, [{"keys": ["", "-"], "clicks": 0}]), key=lambda r: r["clicks"])["keys"][1][:60]
    delta = {p: cur.get(p, [0, 0])[0] - pre.get(p, [0, 0])[0] for p in cur.keys() | pre.keys()}
    up = sorted((p for p in delta if delta[p] > 0), key=lambda p: -delta[p])[:3]
    down = sorted((p for p in delta if delta[p] < 0), key=lambda p: delta[p])[:3]
    fmt = lambda p: f"{p} {pre.get(p, [0])[0]:.0f}->{cur.get(p, [0])[0]:.0f} {T['cl']} ({T['tq']}: {top_q(p)})"
    out += [f"- {T['up']}: " + ("; ".join(map(fmt, up)) or T["none"]), f"- {T['down']}: " + ("; ".join(map(fmt, down)) or T["none"])]
    flags += [T["zero"].format(p=p, n=f"{pre[p][0]:.0f}") for p in pre if pre[p][0] >= 10 and p not in cur]

    # New and refreshed posts
    new = [(u, pub) for u, (pub, _) in posts.items() if pub and today - datetime.date.fromisoformat(pub) <= D(days=14)]
    out += ["", f"## {T['new']}", ""]
    for u, pub in sorted(new, key=lambda x: x[1], reverse=True):
        try:
            idx = gsc.inspect(g, st, u)
        except Exception as x:  # noqa: BLE001
            idx = f"inspect failed ({x})"
        fc = first.get(path(u))
        out.append(f"- {path(u)} {T['pub']} {pub}: {idx}; "
                   + (T["first"].format(d=fc, n=(fc - datetime.date.fromisoformat(pub)).days) if fc
                      else T["nodata"] if datetime.date.fromisoformat(pub) > e else T["noclk"]))
    out += [] if new else [f"({T['none']})"]
    ref = [(u, upd) for u, (pub, upd) in posts.items()
           if upd and upd != pub and D(days=7) <= today - datetime.date.fromisoformat(upd) <= D(days=42)]
    if ref:
        out += ["", f"## {T['ref']}", ""]
        for u, upd in ref:
            ud = datetime.date.fromisoformat(upd)
            daily = {}
            for r in gsc.query(g, st, ud - D(days=14), e, ["date", "page"]):
                if path(r["keys"][1]) == path(u):
                    k = datetime.date.fromisoformat(r["keys"][0])
                    daily[k] = daily.get(k, 0) + r["clicks"]
            b = sum(v for d, v in daily.items() if d < ud) / 14
            a = sum(v for d, v in daily.items() if d >= ud) / max((e - ud).days + 1, 1)
            out.append(f"- {path(u)} {T['upd']} {upd}: {b:.1f} -> {a:.1f}")

    out += ["", f"## {T['flags']}", ""] + ([f"- {f}" for f in flags] or [f"({T['none']})"])
    text = "\n".join(out) + "\n"
    f = config.ROOT / f"work/{today}-digest/digest.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    print(text)
    if slack:
        config.load_env()
        hook = os.environ.get("SLACK_WEBHOOK_URL") or sys.exit("set SLACK_WEBHOOK_URL in .env")
        msg = re.sub(r"^#+ (.+)$", r"*\1*", text, flags=re.M)
        urllib.request.urlopen(urllib.request.Request(hook, json.dumps({"text": msg}).encode(),
                                                      {"Content-Type": "application/json"}), timeout=30)
        print("posted to Slack")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main("--slack" in sys.argv)
