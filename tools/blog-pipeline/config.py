"""Site config for the pipeline: <workspace>/blog-config/site.yaml (setup.sh links blog-config/ to your
config dir), or the file/dir in BLOG_CONFIG. Paths in it are relative to the config dir unless noted.

  python tools/blog-pipeline/config.py          summary for pipeline agents (resolved paths and rules)
  python tools/blog-pipeline/config.py --json   the merged config as JSON

Secrets never go in site.yaml: they come from the environment or <workspace>/.env (see .env.example).
"""
import copy
import json
import os
import sys
from pathlib import Path

import yaml

# Workspace root (holds repos/, work/, worktrees/). absolute(), not resolve(): the tools dir is usually a
# link into the pipeline repo. BLOG_WORKSPACE overrides.
ROOT = Path(os.environ.get("BLOG_WORKSPACE") or Path(__file__).absolute().parents[2])
REPO = Path(__file__).resolve().parents[2]  # the pipeline repo itself (adapters/ lives there)

DEFAULTS = {
    "company": {"name": "", "short": "", "mention_terms": [], "description": "", "disclosure": "",
                "mention_caps": {"none": 0, "link": 1, "list": 4}},
    "site": {"url": "", "blog_path": "/blog/", "repo": "repos/site", "content_dir": "content/blog",
             "image_dir": "public/images/blog", "image_url": "/images/blog/{slug}/", "voice_reference": "",
             "frontmatter": {"title": "title", "seo_title": "seoTitle", "seo_description": "seoDescription",
                             "excerpt": "excerpt", "date": "publishedAt", "author_name": "name",
                             "author_image": "image", "updated": "updatedAt"},
             "frontmatter_template": ""},
    "adapter": {"type": "nextjs-markdown"},
    "authors": [],
    "facts": "facts.md",
    "house_rules": "house-rules.md",
    "brand": {"label": "", "mark": ""},
    "keywords": {
        "country": "us", "seeds": {}, "peers": [], "business": "", "fit_tiers": {},
        "kd_max": 20, "weak_dr": 20, "weak_rd": 10, "min_weak_slots": 1, "min_volume": 100, "min_tp": 200,
        "min_expected_clicks": 30, "max_lookalikes": 3, "max_landing": 6, "pool_limit": 20, "serp_checks": 40,
        "briefs": 10, "reserve": 3, "reject_skip_days": 28, "trend_spike": 1.5, "churn_trending": 8, "churn_days": 90,
        "edge_dr": 15, "trending_min_weak": 2, "kd_hold": 30, "kd_jump": 4, "publish_days": 3,
        "fit_weight": {1: 1.0, 2: 1.1, 3: 1.2}, "aio_factor": 0.6, "est_cap": 150, "skip_days": 7,
        "auto_peers": 6, "light": {"pool_limit": 8, "serp_checks": 8},
        "one_liners": ["^is .+ free", " status$", " login$", "^how much is ", "^who (created|owns|founded) ",
                       " translate", " stock price$", " near me$", " download$", " sign ?in$",
                       " (down|logo|icon|hq|careers?|jobs?|salary|ipo.*|interview questions)$", "^status "],
    },
    "recheck": {"kd_max": None, "kd_hold": None, "weak_dr": None, "weak_rd": None},  # None = same as keywords.*
    "ga4": {"property": ""},
    "digest": {"lang": "en"},
    "freshness": {"version_regex": ""},   # product/version names freshness.py tracks; empty = AI model names
    "gsc": {"property": "", "auth": "gcloud", "min_impressions": 50, "striking": [8, 20], "exclude_queries": [],
            "refresh": {"min_age_days": 28, "positions": [8, 30], "min_impressions": 300, "ctr_min_impressions": 500, "ctr_max_position": 10,
                        "decay_min_clicks": 20, "decay_drop": 0.3, "cooldown_days": 56, "index_alarm": 0.2}},
}


def _merge(a, b):
    for k, v in (b or {}).items():
        a[k] = _merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return a


def load_env():
    """KEY=VALUE lines of <workspace>/.env into os.environ (existing variables win)."""
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


_CACHE = {}


def load():
    if "cfg" in _CACHE:
        return _CACHE["cfg"]
    load_env()
    p = Path(os.environ.get("BLOG_CONFIG") or ROOT / "blog-config")
    p = p / "site.yaml" if p.is_dir() else p
    if not p.exists():
        sys.exit(f"no site config at {p}: run setup.sh <workspace> <config dir>, or set BLOG_CONFIG")
    cfg = _merge(copy.deepcopy(DEFAULTS), yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    for k in ("kd_max", "kd_hold", "weak_dr", "weak_rd"):
        if cfg["recheck"].get(k) is None:
            cfg["recheck"][k] = cfg["keywords"][k]
    cfg["_file"], cfg["_dir"] = str(p.absolute()), str(p.absolute().parent)
    _CACHE["cfg"] = cfg
    return cfg


def path(rel, base="config"):
    """A config path as an absolute Path: relative to the config dir ("config") or the workspace ("root")."""
    if not rel:
        return None
    p = Path(rel)
    return p if p.is_absolute() else (Path(load()["_dir"]) if base == "config" else ROOT) / p


def rel(p):
    """Path for prompts: relative to the workspace root when it lies inside it."""
    try:
        return Path(os.path.relpath(Path(p).absolute(), ROOT.absolute())).as_posix()
    except ValueError:  # another drive
        return Path(p).as_posix()


def mention_field():
    """The brief line that sets company placement: '<company.short>:' (or 'Mention:')."""
    return load()["company"]["short"] or "Mention"


def post_url(slug):
    c = load()["site"]
    return f"{c['url'].rstrip('/')}{c['blog_path']}{slug}/"


def summary():
    c = load()
    co, s, fm = c["company"], c["site"], c["site"]["frontmatter"]
    caps = co["mention_caps"]
    out = [
        f"Blog config: {rel(c['_file'])}",
        f"Company: {co['name'] or '(none)'}. Placement line in briefs: '{mention_field()}: none | link | list' "
        f"(max counted mentions {caps.get('none')} / {caps.get('link')} / {caps.get('list')}); "
        f"words counted as mentions: {', '.join(co['mention_terms']) or '(none)'}.",
        f"Disclosure line for list mode: {co['disclosure']!r}" if co["disclosure"] else "",
        f"What the company does: {' '.join(co['description'].split())}" if co["description"] else "",
        f"Site: {s['url']}; posts live at {s['blog_path']}<slug>/; internal links are written as {s['blog_path']}<slug>/.",
        f"Facts file (the only company/product claims an article may make): {rel(path(c['facts']))}",
        f"House rules (override the writing guide's editorial defaults): {rel(path(c['house_rules']))}"
        if path(c["house_rules"]) and path(c["house_rules"]).exists() else "",
        "Authors (byline -> author image): " + "; ".join(f"{a['name']} -> {a.get('image', '')}" for a in c["authors"]),
        f"Figures in articles: ![Figure N. <takeaway>]({s['image_url'].format(slug='<slug>')}<name>.png).",
        "Live posts: python tools/blog-pipeline/site.py posts ; read one: python tools/blog-pipeline/site.py show <slug>",
        f"House-voice reference post: python tools/blog-pipeline/site.py show {s['voice_reference']}" if s["voice_reference"] else "",
        f"Frontmatter keys: title={fm['title']}, seo title={fm['seo_title']}, description={fm['seo_description']}, "
        f"date={fm['date']}, author name={fm['author_name']}, author image={fm['author_image']}.",
        "Frontmatter template:\n" + s["frontmatter_template"].rstrip() if s["frontmatter_template"] else "",
    ]
    return "\n".join(x for x in out if x)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(load(), indent=2) if "--json" in sys.argv else summary())
    if "--json" not in sys.argv:
        c, f = load(), path(load()["facts"])
        if not f.exists():
            print(f"WARNING: facts file {f} is missing: articles may make no claims about the company", file=sys.stderr)
        if "<" in json.dumps({k: c[k] for k in ("company", "keywords")}):
            print("WARNING: site.yaml still has <placeholders> in company/keywords", file=sys.stderr)
