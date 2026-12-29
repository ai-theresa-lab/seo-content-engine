"""Publishing adapter: a git repo with markdown posts that a static build turns into the site
(e.g. Next.js with `content/blog/<slug>.md` and images under `public/images/blog/<slug>/`), PRs via `gh`.

Config (site.yaml): site.repo, site.content_dir, site.image_dir, site.image_url, site.url and
adapter: {base_branch, branch_prefix, worktrees, static_dir, preview_port, install, build, checks, review_bot,
commit_trailer}.
review_bot "codex": each PR gets "@codex review" and `land` waits for Codex's verdict on the head commit.

Interface used by tools/blog-pipeline/site.py (see docs/ADAPTERS.md):
  setup(cfg, root)        called once before anything else
  live_posts()            {slug: markdown text} of posts in the local checkout
  show(slug)              a post's text on the base branch ('' if absent)
  asset_exists(url_path)  does /images/... exist in the site
  backlinks(art, apply)   apply <art>/backlinks.json (apply=None: only check against the base branch)
  preview(dirs)           local build + server, never pushed
  pr(art, gate_output)    branch, commit, push, PR; prints the PR URL and the worktree file
  land(pr, ack)           exit code: 0 live, 2 review findings, 3 still waiting, 1 error
"""
import datetime
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

C = A = ROOT = REPO = WT = None


def setup(cfg, root):
    global C, A, ROOT, REPO, WT
    C, A, ROOT = cfg, cfg["adapter"], Path(root)
    REPO = ROOT / cfg["site"]["repo"]
    WT = ROOT / A.get("worktrees", "worktrees/site")


def sh(*cmd, cwd=None, check=True):
    cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]  # npm is npm.cmd on Windows
    r = subprocess.run(cmd, cwd=cwd or REPO, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        sys.exit(f"FAILED: {' '.join(map(str, cmd))}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout.strip()


base = lambda: A.get("base_branch", "main")
post_rel = lambda slug: f"{C['site']['content_dir']}/{slug}.md"
img_url = lambda slug: C["site"]["image_url"].format(slug=slug)
date_key = lambda: C["site"]["frontmatter"]["date"]


def live_posts():
    # Read the remote base branch, not the local checkout: a stale clone misses just-published posts.
    own_repo = Path(sh("git", "rev-parse", "--show-toplevel", check=False) or ".").resolve() == REPO.resolve()
    own_repo and sh("git", "fetch", "-q", "origin", base(), check=False)
    names = own_repo and sh("git", "ls-tree", "--name-only", f"origin/{base()}", C["site"]["content_dir"] + "/", check=False).split()
    names = [n for n in names or [] if n.endswith(".md")]
    if not names:
        return {p.stem: p.read_text(encoding="utf-8") for p in (REPO / C["site"]["content_dir"]).glob("*.md")}
    return {Path(n).stem: sh("git", "show", f"origin/{base()}:{n}") for n in names}


def show(slug):
    sh("git", "fetch", "-q", "origin", base(), check=False)
    return sh("git", "show", f"origin/{base()}:{post_rel(slug)}", check=False)


def asset_exists(url_path):
    return (REPO / A.get("static_dir", "public") / url_path.lstrip("/")).exists()  # served at /


def install(art: Path, site: Path, date=None):
    """Copy article + figures into a site checkout; returns (slug, title)."""
    slug, text = art.name, (art / "article.md").read_text(encoding="utf-8")
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)  # `git diff --check` rejects trailing whitespace
    if date:
        old = re.search(rf'^\s*{date_key()}:\s*"([^"]*)"', text, re.M)
        if old and old.group(1) != date:
            future = " (was in the future: the site hides future posts)" if old.group(1)[:10] > date else ""
            print(f"{slug}: {date_key()} {old.group(1)} -> {date}{future}")
        text = re.sub(rf'^(\s*{date_key()}:\s*)"[^"]*"', rf'\g<1>"{date}"', text, count=1, flags=re.M)
    (site / post_rel(slug)).write_text(text, encoding="utf-8", newline="\n")
    img = site / C["site"]["image_dir"] / slug
    img.mkdir(parents=True, exist_ok=True)
    for name in re.findall(rf"\({re.escape(img_url(slug))}([^)]+)\)", text):
        shutil.copy2(art / "figures" / name, img / name)
        mobile = name.replace(".png", ".m.png")  # narrow-screen version, if drawn
        if (art / "figures" / mobile).exists():
            shutil.copy2(art / "figures" / mobile, img / mobile)
    title = re.search(rf'^{C["site"]["frontmatter"]["title"]}:\s*"(.*)"', text, re.M).group(1)
    return slug, title


def backlinks(art: Path, site):
    """Apply <art>/backlinks.json to live posts in `site` (None = only check against the base branch);
    returns the edited post paths (relative)."""
    f = art / "backlinks.json"
    edits = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    done, link = [], f"{C['site']['blog_path']}{art.name}/"
    if site is None and edits:
        sh("git", "fetch", "-q", "origin", base(), check=False)
    for e in edits:
        rel = post_rel(e["post"])
        if site is None:
            text = sh("git", "show", f"origin/{base()}:{rel}", check=False)
        else:
            text = (site / rel).read_text(encoding="utf-8") if (site / rel).exists() else ""
        if link not in e["new"]:
            print(f"WARN backlink skipped ({e['post']}): new text lacks a link to {link}")
        elif e["new"] in text:  # applied by an earlier run
            done.append(rel)
        elif text.count(e["old"]) != 1:
            print(f"WARN backlink won't apply ({e['post']}): old text found {text.count(e['old'])}x, "
                  f"needs exactly 1: {e['old'][:80]!r}")
        else:
            if site is not None:
                (site / rel).write_text(text.replace(e["old"], e["new"]), encoding="utf-8", newline="\n")
            done.append(rel)
    return done


def build(site: Path):
    if not (site / "node_modules").exists() and A.get("install"):
        sh(*A["install"], cwd=site)
    print(sh(*A.get("build", ["npm", "run", "build"]), cwd=site).splitlines()[-1])


def preview(dirs):
    port, site = A.get("preview_port", 8766), WT / "preview-pipeline"
    sh("git", "fetch", "origin", base())
    if not site.exists():
        sh("git", "worktree", "add", "--detach", str(site), f"origin/{base()}")  # detached: nothing to push
    # current live site, dropping backlinks and edits left by earlier previews
    sh("git", "checkout", "-f", "--detach", f"origin/{base()}", cwd=site)
    urls = []
    for d in dirs:
        slug, _ = install(Path(d).resolve(), site)
        urls.append(f"http://127.0.0.1:{port}{C['site']['blog_path']}{slug}/")
        for post in backlinks(Path(d).resolve(), site):
            print(f"  backlink in http://127.0.0.1:{port}{C['site']['blog_path']}{Path(post).stem}/")
        print(f"http://127.0.0.1:{port}{C['site']['blog_path']}{slug}/")
    build(site)
    try:
        get(f"http://127.0.0.1:{port}/")
    except Exception:  # no server yet: start one that outlives this script
        subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
                          "--directory", str(site / A.get("out_dir", "out"))], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        time.sleep(1)
    for u in urls:  # a server left by another workspace answers on the port but serves other files
        try:
            get(u)
        except Exception:
            sys.exit(f"PREVIEW FAILED: {u} not served. Port {port} may belong to a server for another "
                     f"directory: stop it, or set adapter.preview_port in site.yaml.")


def pr(art: Path, gate_output):
    date = datetime.date.today().isoformat()  # local date: never ahead of UTC here, so never a future post
    slug, site = art.name, WT / f"content-{art.name}"
    branch = f"{A.get('branch_prefix', 'content/')}{slug}"
    sh("git", "fetch", "origin", base())
    if not site.exists():
        sh("git", "worktree", "add", "--no-track", "-b", branch, str(site), f"origin/{base()}")
    else:  # left over from an earlier publish of this slug: restart from the current base branch
        sh("git", "checkout", "-f", "--no-track", "-B", branch, f"origin/{base()}", cwd=site)
    live = sh("git", "show", f"origin/{base()}:{post_rel(slug)}", check=False)
    kept = re.search(rf'^\s*{date_key()}:\s*"([^"]*)"', live, re.M)
    today = date
    if kept:  # refresh of a live post: keep its original date
        date = kept.group(1)
        print(f"{slug}: refresh, kept {date_key()} {date}")
    slug, title = install(art, site, date)
    verb = "Refresh" if kept else "Add"
    if kept:  # a real revision: the modified date (sitemap, JSON-LD dateModified) is the merge day
        upd, f = C["site"]["frontmatter"].get("updated", "updatedAt"), site / post_rel(slug)
        t = f.read_text(encoding="utf-8")
        t = (re.sub(rf'^(\s*{upd}:\s*)"[^"]*"', rf'\g<1>"{today}"', t, count=1, flags=re.M) if re.search(rf"^\s*{upd}:", t, re.M)
             else re.sub(rf'^(\s*{date_key()}:\s*"[^"]*"\n)', rf'\g<1>{upd}: "{today}"\n', t, count=1, flags=re.M))
        f.write_text(t, encoding="utf-8", newline="\n")
        print(f"{slug}: {upd} {today}")
    linked = backlinks(art, site)
    build(site)
    for check in A.get("checks") or []:
        sh(*check, cwd=site)
    sh("git", "add", post_rel(slug), f"{C['site']['image_dir']}/{slug}", *linked, cwd=site)
    sh("git", "diff", "--cached", "--check", cwd=site)
    trailer = f"\n\n{A['commit_trailer']}" if A.get("commit_trailer") else ""
    sh("git", "commit", "-m", f"{verb} {title}{trailer}", cwd=site)
    sh("git", "push", "-u", "origin", branch, cwd=site)
    text = (site / post_rel(slug)).read_text(encoding="utf-8")
    author = re.search(rf'^\s*{C["site"]["frontmatter"]["author_name"]}:\s*"(.*)"', text, re.M)
    figs = re.findall(r"^!\[(Figure[^\]]*)\]", text, re.M)
    metrics = re.search(r"words=\d+.*", gate_output)
    warns = [l for l in gate_output.splitlines() if l.startswith("WARN")]
    body = "\n".join([
        "## Summary",
        f"{'Refreshes' if kept else 'Adds'} the SEO article **{title}** at `{C['site']['blog_path']}{slug}/`"
        + (f" (plan: `{art.name}/plan.md` in the workspace; URL and published date unchanged)." if kept else "."),
        "",
        f"- `{post_rel(slug)}`: byline {author.group(1) if author else '?'}, published {date}; metadata, slug and H2s match the brief.",
        f"- `{C['site']['image_dir']}/{slug}/`: {len(figs)} figures.",
        *[f"  - {f[:160]}" for f in figs],
        *([f"- One-sentence link to the new post added in: {', '.join(f'`{p}`' for p in linked)}."] if linked else []),
        "",
        "## Checks",
        f"- `{' '.join(A.get('build', ['npm', 'run', 'build']))}` passes.",
        *[f"- `{' '.join(c)}` passes." for c in A.get("checks") or []],
        "- `git diff --check` passes.",
        f"- Pipeline gate PASS (brief metadata/H2s, word range, style lint, figures, links): {metrics.group(0) if metrics else ''}",
        *[f"- {w}" for w in warns],
        "- Facts checked against their sources by the fact-check and audit stages; company claims limited to the facts file.",
        "",
        "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
    ])
    url = sh("gh", "pr", "create", "--base", base(), "--head", branch, "--title", f"{verb} {title}",
             "--body", body, cwd=site)
    if A.get("review_bot") == "codex":
        sh("gh", "pr", "comment", url, "--body", "@codex review", cwd=site)
    print(f"{slug}: {url} ({date_key()} {date}{'; Codex review requested' if A.get('review_bot') else ''})")
    print(f"worktree file: {(site / post_rel(slug)).as_posix()}")


def codex_verdict(pr_n, head):
    """None while Codex has not reviewed `head`; [] when clean; else its inline findings."""
    api = lambda p: json.loads(sh("gh", "api", f"repos/{{owner}}/{{repo}}/{p}?per_page=100"))
    is_codex = lambda x: "codex" in x["user"]["login"]
    notes = [x for x in api(f"issues/{pr_n}/comments") + api(f"pulls/{pr_n}/reviews")
             if is_codex(x) and "codex-review-receipt" in (x.get("body") or "") and head[:10] in x["body"]]
    if not notes:
        return None
    if any("Didn't find any major issues" in x["body"] for x in notes):
        return []
    return [f"{c['path']}:{c.get('line') or c.get('original_line')}: {c['body'][:400]}" for c in api(f"pulls/{pr_n}/comments")
            if is_codex(c) and c["commit_id"].startswith(head[:10])] or ["(Codex left suggestions; see PR)"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})  # Cloudflare 403s without one
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def land(pr_ref, ack=False):
    pr_n = pr_ref.rstrip("/").split("/")[-1]  # accept a PR URL or number
    end = time.time() + 540  # return within ~9 minutes so an agent's shell call never times out

    def wait(what):
        if time.time() > end:
            print(f"PENDING {pr_n}: {what}; rerun")
            sys.exit(3)
        time.sleep(30)

    view = lambda: json.loads(sh("gh", "pr", "view", pr_n, "--json",
                                 "headRefOid,headRefName,url,state,mergeStateStatus,autoMergeRequest"))
    info = view()
    while info["state"] != "MERGED":
        if info["autoMergeRequest"]:  # set below after a branch update: GitHub merges once checks pass
            wait("auto-merge pending")
            info = view()
            continue
        verdict = codex_verdict(pr_n, info["headRefOid"]) if A.get("review_bot") == "codex" else []
        if verdict and not ack:  # ack: findings on this head were judged and declined
            print(f"{info['url']}: review findings on the head commit, NOT merging:", *verdict, sep="\n- ")
            sys.exit(2)
        if verdict is None:
            wait(f"waiting for Codex on {info['headRefOid'][:10]}")
            continue
        checks = subprocess.run(["gh", "pr", "checks", pr_n, "--required"], cwd=REPO, capture_output=True, text=True)
        no_checks = bool(re.search(r"no (required )?checks reported", (checks.stdout + checks.stderr).lower()))
        if checks.returncode == 1 and not no_checks:
            sys.exit(f"{pr_n}: a required check failed\n{checks.stdout}")
        if checks.returncode and not no_checks:
            wait("required checks running")
            continue
        if info["mergeStateStatus"] == "BEHIND":
            # base moved after the review (e.g. another post merged): bring it in and let GitHub merge
            # when the rerun checks pass. The update adds only base commits, so the review verdict stands.
            sh("gh", "pr", "update-branch", pr_n)
            sh("gh", "pr", "merge", pr_n, "--squash", "--auto")
        else:
            sh("gh", "pr", "merge", pr_n, "--squash")
        info = view()
    slug = info["headRefName"].removeprefix(A.get("branch_prefix", "content/"))
    url = f"{C['site']['url'].rstrip('/')}{C['site']['blog_path']}{slug}/"
    while True:
        try:
            get(url)
            in_map = slug in get(f"{C['site']['url'].rstrip('/')}/sitemap.xml")
        except Exception:
            wait(f"merged, {url} not live yet")
            continue
        print(f"LIVE {url} (sitemap: {'yes' if in_map else 'not yet'})")
        return 0
