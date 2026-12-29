"""Move pipeline articles onto the site through the configured publishing adapter (site.yaml `adapter`).

An article dir is the seo-article output: <dir>/brief.txt, <dir>/article.md, <dir>/figures/*.png,
and the dir name is the slug.

  python tools/blog-pipeline/site.py preview <dir>...  build a local preview (never pushed) and serve it
  python tools/blog-pipeline/site.py pr <dir>...       gate, then one PR per article (+ review bot if configured)
  python tools/blog-pipeline/site.py land <pr>...      review clean + checks green -> squash merge -> live check
  python tools/blog-pipeline/site.py links <dir>...    check <dir>/backlinks.json applies to the base branch
  python tools/blog-pipeline/site.py overlap <brief>   top 5 live posts on the same topic (cannibalization)
  python tools/blog-pipeline/site.py posts             slugs of live posts
  python tools/blog-pipeline/site.py show <slug>       a live post's text (base branch)

backlinks.json (optional): [{"post": "<live slug>", "old": "<exact text, once in that post>", "new": "<same
text with a link to the new post>"}]. preview and pr apply it, so the new article ships with links into it.

`pr` and `land` publish: only the seo-publish workflow runs them, after the user's OK for that article.
`land` exit codes: 0 live; 2 review findings on the head commit (printed); 3 still waiting (rerun; it is
idempotent and returns within ~9 minutes so an agent's shell call never times out); 1 error.
`land <pr> --ack` merges despite findings on the head commit (after each was verified and declined).
"""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).absolute().parent))
import config  # noqa: E402

CFG = config.load()
ROOT = config.ROOT


def _adapter():
    a = CFG["adapter"]
    f = config.path(a["path"]) if a.get("path") else config.REPO / "adapters" / a["type"] / "adapter.py"
    spec = importlib.util.spec_from_file_location("blog_adapter", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.setup(CFG, ROOT)
    return mod


adapter = _adapter()

STOP = set("a an and are as at be best by can do does for from how in into is it its key of on or the their "
           "to vs what when where which why with you your conclusion final word guide".split())


def words(s):
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", (s or "").lower())]


def toks(*parts):
    return {w for p in parts for w in words(p)} - STOP


def read_brief(path):
    """Fields of a brief. Without a `Primary Keyword:` line kw is guessed from the Meta Title before ':' and
    kw_guessed is True (gate.py --strict FAILs then). `mention` is the placement line (none | link | list)."""
    b = Path(path).read_text(encoding="utf-8-sig")
    f = lambda k: (re.search(rf"^(?:Recommended )?{k}:\s*(.+)$", b, re.M | re.I) or [None, ""])[1].strip()
    title, mention = f("Meta Title"), f(re.escape(config.mention_field())) or f("Mention")
    return {"slug": f("Slug").strip("/").split("/")[-1], "title": title,
            "kw": (f("Primary Keyword") or title.split(":")[0]).strip().lower(),
            "kw_guessed": not f("Primary Keyword"),
            "mention": mention.split()[0].lower() if mention else "",  # none | link | list
            "kw2": [k.strip().lower() for k in f("Secondary Keywords?").split(",") if k.strip()],
            "lane": (f("Lane").split() or ["evergreen"])[0].lower(),
            "selected_on": f("Selected On"), "selected_kd": f("Selected KD"),
            "selected_weak": f("Selected Weak Slot"),
            "h2": [h.strip() for h in re.findall(r"^H2:\s*(.+)$", b, re.M)]}


OVERLAP = 15  # score at which a live post likely targets the same intent


def overlap(slug, title, kw, h2s, kw2=()):
    """Live posts (other than `slug`) ranked by topic overlap: [(score 0-100, post slug, title)].
    Score = token Jaccard of slug/title/keyword (weight 2) and of H2s (weight 1); words in over half
    of all live posts (e.g. "ai", "agent") are ignored."""
    fmk = CFG["site"]["frontmatter"]
    posts = []
    for stem, t in adapter.live_posts().items():
        fm = lambda k: (re.search(rf'^\s*{k}:\s*"(.*)"', t, re.M) or [None, ""])[1]
        posts.append((stem, fm(fmk["title"]), toks(stem.replace("-", " "), fm(fmk["title"]), fm(fmk["seo_title"])),
                      toks(*re.findall(r"^## (.+)$", t, re.M))))
    common = {w for w in {w for _, _, h, b in posts for w in h | b}
              if sum(w in h | b for _, _, h, b in posts) > len(posts) / 2}
    jac = lambda a, b: len(a & b) / len(a | b) if a | b else 0
    head, body = toks(slug.replace("-", " "), title, kw, *kw2) - common, toks(*h2s) - common
    return sorted(((round(100 * (2 * jac(head, h - common) + jac(body, b - common)) / 3), s, t)
                   for s, t, h, b in posts if s != slug), reverse=True)


def open_pr(d):
    art = Path(d).resolve()
    gate = subprocess.run([sys.executable, str(Path(__file__).absolute().with_name("gate.py")),
                           str(art / "brief.txt"), str(art / "article.md")],
                          capture_output=True, text=True, encoding="utf-8")
    if gate.returncode:
        sys.exit(f"{art.name}: gate FAIL, not opening a PR\n{gate.stdout}")
    adapter.pr(art, gate.stdout)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), [a for a in sys.argv[2:] if not a.startswith("--")]
    if cmd == "preview":
        adapter.preview(rest)
    elif cmd == "pr":
        for d in rest:
            open_pr(d)
    elif cmd == "links":
        import json
        bad = 0
        for d in rest:
            art = Path(d).resolve()
            n = len(json.loads((art / "backlinks.json").read_text(encoding="utf-8")))
            ok = adapter.backlinks(art, None)
            print(f"{art.name}: {len(ok)}/{n} backlinks apply")
            bad += len(ok) < n
        sys.exit(1 if bad else 0)
    elif cmd == "overlap":
        b = read_brief(rest[0])
        print(f"keyword: {b['kw']!r}")
        for score, s, t in overlap(b["slug"], b["title"], b["kw"], b["h2"], b["kw2"])[:5]:
            print(f"{score:3d}  {CFG['site']['blog_path']}{s}/  {t}"
                  f"{'  <- same intent? (>= ' + str(OVERLAP) + ')' if score >= OVERLAP else ''}")
    elif cmd == "posts":
        print("\n".join(sorted(adapter.live_posts())))
    elif cmd == "show":
        print(adapter.show(rest[0]) or f"(no live post {rest[0]!r})")
    elif cmd == "land":
        for n in rest:
            adapter.land(n, ack="--ack" in sys.argv)
    else:
        sys.exit(__doc__)
