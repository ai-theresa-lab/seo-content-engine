"""Local traffic dashboard: Search Console + GA4, read live each time the page loads (10-minute cache).

  python dashboard/serve.py [--port 8788]     -> open http://127.0.0.1:8788

Listens on 127.0.0.1 only, so it needs no password. Uses the same Google access as gsc.py (site.yaml `gsc.auth`)
and digest.py (`ga4.property`); counts only pages under site.blog_path; labels follow digest.lang (en | zh).
"""
import argparse
import datetime
import json
import sys
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).absolute().parent.parent / "tools" / "blog-pipeline"))
import config  # noqa: E402
import digest  # noqa: E402
import gsc  # noqa: E402

D = datetime.timedelta
PAGE = (Path(__file__).absolute().parent / "page.html").read_text(encoding="utf-8")
CACHE = {}


def search(g, tok, start, end, dims, path, limit=1000):
    body = {"startDate": str(start), "endDate": str(end), "dimensions": dims, "rowLimit": limit, "dataState": "all"}
    if path:
        body["dimensionFilterGroups"] = [{"filters": [{"dimension": "page", "operator": "contains", "expression": path}]}]
    url = f"https://searchconsole.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(g['property'], safe='')}/searchAnalytics/query"
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("rows", [])


def data(days):
    c, g = config.load(), gsc.settings()
    path, tok = c["site"].get("blog_path", ""), gsc.token(g)
    end = datetime.date.today() - D(days=3)                      # Search Console lags 2-3 days
    cur, prev = (end - D(days=days - 1), end), (end - D(days=2 * days - 1), end - D(days=days))
    daily = search(g, tok, prev[0], cur[1], ["date"], path)
    pages_now, pages_prev = search(g, tok, *cur, ["page"], path), search(g, tok, *prev, ["page"], path)
    queries = search(g, tok, *cur, ["query"], path, 10)

    def totals(a, b):
        rs = [r for r in daily if str(a) <= r["keys"][0] <= str(b)]
        imp = sum(r["impressions"] for r in rs)
        return {"clicks": sum(r["clicks"] for r in rs), "impressions": imp,
                "position": sum(r["position"] * r["impressions"] for r in rs) / imp if imp else None}
    short = lambda u: urllib.parse.urlparse(u).path
    before = {short(r["keys"][0]): r["clicks"] for r in pages_prev}
    after = {short(r["keys"][0]): r["clicks"] for r in pages_now}
    moves = [{"page": p, "before": before.get(p, 0), "after": after.get(p, 0), "change": after.get(p, 0) - before.get(p, 0)}
             for p in before.keys() | after.keys()]

    ga = None
    if c["ga4"]["property"]:
        ge = datetime.date.today() - D(days=1)
        gt, start = gsc.token(g, digest.GA_SCOPE), ge - D(days=2 * days - 1)
        split = lambda m: [sum(m.get(ge - D(days=i), 0) for i in range(days)), sum(m.get(ge - D(days=i), 0) for i in range(days, 2 * days))]
        ga = {"sessions": split(digest.ga_daily(c["ga4"]["property"], gt, start, ge, path)),
              "organic": split(digest.ga_daily(c["ga4"]["property"], gt, start, ge, path, organic=True)),
              "range": [str(ge - D(days=days - 1)), str(ge)]}
    return {"days": days, "range": [str(x) for x in cur], "prevRange": [str(x) for x in prev], "path": path,
            "updated": datetime.datetime.now().astimezone().isoformat(), "search": {"now": totals(*cur), "prev": totals(*prev)},
            "daily": [{"date": r["keys"][0], "clicks": r["clicks"], "impressions": r["impressions"]} for r in daily],
            "up": sorted((m for m in moves if m["change"] > 0), key=lambda m: -m["change"])[:5],
            "queries": [{"query": r["keys"][0], "clicks": r["clicks"], "impressions": r["impressions"], "position": r["position"]} for r in queries],
            "ga": ga}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        c = config.load()
        if u.path in ("/", "/index.html"):
            title = c.get("company", {}).get("name") or c["site"].get("url", "Traffic")
            return self.send(200, PAGE.replace("__LANG__", c.get("digest", {}).get("lang", "en")).replace("__TITLE__", title), "text/html; charset=utf-8")
        if u.path == "/api/data":
            days = 28 if urllib.parse.parse_qs(u.query).get("days") == ["28"] else 7
            hit = CACHE.get(days)
            if not hit or time.time() - hit[0] > 600:
                try:
                    hit = CACHE[days] = (time.time(), json.dumps(data(days)))
                except (Exception, SystemExit) as e:  # noqa: BLE001  gcloud/HTTP errors -> shown on the page
                    return self.send(200, json.dumps({"error": str(e)}), "application/json")
            return self.send(200, hit[1], "application/json")
        self.send(404, "not found", "text/plain")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8788)
    port = p.parse_args().port
    print(f"dashboard on http://127.0.0.1:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
