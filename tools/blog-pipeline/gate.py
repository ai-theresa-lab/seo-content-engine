"""Hard checks for a pipeline article. Prints FAIL/WARN lines; exit 1 on any FAIL.

Usage: python tools/blog-pipeline/gate.py <brief.txt> <article.md> [--no-links] [--strict]
--strict (new seo-article jobs): a brief without `Primary Keyword:` is a FAIL instead of a WARN.
Figures are expected in <article dir>/figures/<name>.png for <site.image_url><name>.png (site.yaml).
"""
import datetime
import importlib.util
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

brief_p, art_p = Path(sys.argv[1]), Path(sys.argv[2])
brief = brief_p.read_text(encoding="utf-8-sig")
text = art_p.read_text(encoding="utf-8")
fails, warns = [], []
sys.stdout.reconfigure(encoding="utf-8")  # warnings quote article text; cp1252 pipes crashed on it
spec = importlib.util.spec_from_file_location("blogsite", Path(__file__).absolute().with_name("site.py"))
blogsite = importlib.util.module_from_spec(spec)  # site.py: shares overlap/backlinks code (name clashes stdlib `site`)
spec.loader.exec_module(blogsite)
B = blogsite.read_brief(brief_p)
CFG, site = blogsite.CFG, blogsite.adapter
FM, CO = CFG["site"]["frontmatter"], CFG["company"]
IMG = CFG["site"]["image_url"]  # e.g. /images/blog/{slug}/


def field(name):
    m = re.search(rf"^(?:Recommended )?{name}:\s*(.+)$", brief, re.M | re.I)
    return m.group(1).strip() if m else None


fm = text.split("---", 2)[1] if text.startswith("---") else ""
fmv = lambda k: (re.search(rf'^\s*{k}:\s*"(.*)"\s*$', fm, re.M) or [None, None])[1]
slug = B["slug"]  # brief may write "/slug/"
for k, want in [(FM["title"], field("H1") or field("Meta Title")),  # refresh briefs may keep the live H1
                (FM["seo_title"], field("Meta Title")),
                (FM["seo_description"], field("Meta Description"))]:
    if want and k != FM["seo_description"]:
        want = re.sub(r"\s+\?", "?", want)  # brief typo "Title ? Guide" -> "Title? Guide"
    if want and fmv(k) != want:
        fails.append(f"frontmatter {k} != brief: {fmv(k)!r}")
for k in [FM["excerpt"], FM["date"], FM["author_name"], FM["author_image"]]:
    if k and not fmv(k):
        fails.append(f"frontmatter missing {k}")
if (fmv(FM["date"]) or "")[:10] > datetime.date.today().isoformat():
    warns.append(f"{FM['date']} {fmv(FM['date'])} is in the future: the site hides the post until then "
                 "(site.py pr resets it to today)")

# Search snippet checks (CTR): primary keyword in title/description/opening, Google's display lengths.
if B["kw_guessed"]:  # new briefs (workflow passes --strict) must name it; older drafts still publish
    (fails if "--strict" in sys.argv else warns).append(
        f"brief has no 'Primary Keyword:' line (guessed {B['kw']!r}); add it plus 'Secondary Keywords:'")
norm = lambda s: f" {' '.join(blogsite.words(s))} "  # lowercase, plural-insensitive
has_kw = lambda s: norm(B["kw"]) in norm(s)
for k in [FM["title"], FM["seo_title"]]:
    if fmv(k) and not has_kw(fmv(k)):
        warns.append(f"{k} lacks primary keyword {B['kw']!r}")
if len(fmv(FM["seo_title"]) or "") > 60:
    warns.append(f"{FM['seo_title']} is {len(fmv(FM['seo_title']))} chars; Google cuts titles near 60")
desc = fmv(FM["seo_description"]) or ""
if not 120 <= len(desc) <= 160:
    warns.append(f"{FM['seo_description']} is {len(desc)} chars (aim 120-160)")
if desc and not has_kw(desc):
    warns.append(f"{FM['seo_description']} lacks primary keyword {B['kw']!r}")
body = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text.split("---", 2)[-1])
if not has_kw(" ".join(re.findall(r"\S+", body)[:100])):
    warns.append(f"primary keyword {B['kw']!r} not in the first 100 words")

# Cannibalization: live posts on the same intent split clicks; link to or differentiate from them.
top = [f"{CFG['site']['blog_path']}{s}/ ({n})" for n, s, _ in blogsite.overlap(slug, B["title"], B["kw"], B["h2"], B["kw2"])[:3]
       if n >= blogsite.OVERLAP]
if top:
    warns.append(f"topic overlaps live posts (cannibalization risk): {', '.join(top)}")

img = fmv(FM["author_image"]) if FM["author_image"] else None
if img and not site.asset_exists(img):
    fails.append(f"author image missing: {img}")

want_h2 = [re.sub(r"\s+\?", "?", h.strip()) for h in re.findall(r"^H2:\s*(.+)$", brief, re.M)]  # "Hermes ?" typo
got_h2 = [h.strip() for h in re.findall(r"^## (.+)$", text, re.M)]
# A closing house H2 (Conclusion / Final words) after the brief's H2s is allowed (editor decision 2026-12-23).
if got_h2 and got_h2[-1].lower() in ("conclusion", "final words") and len(got_h2) == len(want_h2) + 1:
    got_h2 = got_h2[:-1]
if [h.rstrip("?").lower() for h in got_h2] != [h.rstrip("?").lower() for h in want_h2]:
    fails.append(f"H2s differ from brief:\n  brief {want_h2}\n  draft {got_h2}")
elif got_h2 != want_h2:
    warns.append("H2s differ only in case/'?' (allowed typo fix? note it for the consultant)")
heads = re.findall(r"^#{2,4} (.+)$", text, re.M)
if len(heads) != len(set(heads)):
    fails.append("duplicate headings")

lint = subprocess.run([sys.executable, str(Path(__file__).absolute().parents[1] / "blog-lint/blog_style_lint.py"), str(art_p)],
                      capture_output=True, text=True, encoding="utf-8")
print(lint.stdout.strip())
if lint.returncode:
    fails.append("style lint has FAIL lines (see above)")
words = int(re.search(r"words=(\d+)", lint.stdout).group(1))
# Company placement is decided in the brief: none = 0 mentions (the page's own CTA sells), link = at most
# 1 sentence linking a related post, list = one entry among peers plus a disclosure line.
mentions = int(re.search(r"company_mentions=(\d+)", lint.stdout).group(1))
cap, label = CO["mention_caps"].get(B["mention"]), blogsite.config.mention_field()
if B["mention"] and cap is None:
    fails.append(f"brief '{label}: {B['mention']}' must be none, link or list")
elif cap is not None and mentions > cap:
    fails.append(f"{mentions} mentions of {'/'.join(CO['mention_terms'])}; brief says '{label}: {B['mention']}' (max {cap})")
elif not B["mention"] and CO["mention_terms"]:
    (fails if "--strict" in sys.argv else warns).append(f"brief has no '{label}: none|link|list' line")
nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", field("Word Count") or "0")[:2]]
lo, hi = nums if len(nums) == 2 else (round(nums[0] * 0.9), round(nums[0] * 1.1))  # "2,500 words" = +-10%
if want_h2 and hi / len(want_h2) <= 250 and hi < 3000:
    hi = 3000  # editorial default 2 (WRITING_GUIDE): tight ranges may go to 3,000
if not lo <= words <= hi:
    fails.append(f"words={words} outside brief range {lo}-{hi}")

for name in re.findall(rf"\({re.escape(IMG.format(slug=slug))}([^)]+)\)", text):
    if not (art_p.parent / "figures" / name).exists():
        fails.append(f"figure missing: figures/{name}")
    elif not (art_p.parent / "figures" / name.replace(".png", ".m.png")).exists() \
            and not site.asset_exists(IMG.format(slug=slug) + name):  # live figures predate phone versions
        fails.append(f"mobile figure missing: figures/{name.replace('.png', '.m.png')}")
if len(re.findall(r"^!\[", text, re.M)) < 2:
    warns.append("fewer than 2 figures")
posts = site.live_posts()
bp = CFG["site"]["blog_path"]
for s in re.findall(rf"\]\({re.escape(bp)}([^/)#]+)/?\)", text):
    if s not in posts:
        fails.append(f"internal link to non-live post {bp}{s}/")

# Boilerplate guard: sentences sharing a 10-word run with a live post (table rows, link URLs ignored).
def sentences(t):
    t = re.sub(r"\]\([^)]*\)", "]", t.split("---", 2)[-1])
    return [s for ln in t.splitlines() if not ln.lstrip().startswith("|")
            for s in re.split(r"(?<=[.!?])\s+", ln) if s.strip()]
def grams(s):
    w = re.findall(r"[a-z0-9$']+", s.lower())
    return {" ".join(w[i:i + 10]) for i in range(len(w) - 9)}
seen = {g for stem, t in posts.items() if stem != slug for s in sentences(t) for g in grams(s)}
for s in sentences(text):
    if grams(s) & seen:
        warns.append(f"copies a live post, rephrase for this topic: {s.strip()[:120]}")

ext = sorted(set(re.findall(r"\]\((https?://[^)\s]+)\)", text)))
if not 5 <= len(ext) <= 20:
    warns.append(f"{len(ext)} external links (guide: 5-20)")
if "--no-links" not in sys.argv:
    def code(u):
        r = subprocess.run(["curl", "-sL", "-o", "/dev/null", "-m", "25", "-w", "%{http_code}",
                            "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130", u],
                           capture_output=True, text=True)
        return u, r.stdout.strip()
    bad = [(u, c) for u, c in ThreadPoolExecutor(8).map(code, ext) if c != "200"]
    if bad:  # many sites block curl; retry in a real browser before failing
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            pg = p.chromium.launch().new_page()
            for u, c in bad:
                try:
                    r = pg.goto(u, timeout=30000)
                    s = r.status if r else 0
                except Exception:
                    s = 0
                if s == 200:
                    warns.append(f"link {c} to curl but 200 in browser: {u}")
                elif s in (0, 403, 429, 999) or c in ("403", "429", "999"):
                    warns.append(f"link blocked ({c}/{s}), open it by hand: {u}")
                else:
                    fails.append(f"link {c}/{s}: {u}")
    if (art_p.parent / "backlinks.json").exists():  # prints WARN for entries that won't apply on the base branch
        site.backlinks(art_p.absolute().parent, None)

for w in warns:
    print("WARN", w)
for f in fails:
    print("FAIL", f)
print("GATE", "FAIL" if fails else "PASS")
sys.exit(1 if fails else 0)
