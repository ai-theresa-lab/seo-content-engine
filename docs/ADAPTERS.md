# Publishing adapters

Everything site-specific about getting an article onto your site lives in one Python module. The rest of the
pipeline (research, drafting, checks, keyword selection) only needs markdown text of your live posts.

`site.yaml`:

```yaml
adapter:
  type: nextjs-markdown        # loads adapters/nextjs-markdown/adapter.py from this repo
  # path: my_adapter.py        # or your own module, relative to your config dir
  ...                          # any options your adapter reads from cfg["adapter"]
```

## Interface

A module with these functions. `tools/blog-pipeline/site.py` loads it and calls `setup` first.

| Function | Used by | Must do |
|---|---|---|
| `setup(cfg, root)` | everything | keep the merged config and the workspace root |
| `live_posts() -> {slug: text}` | gate (overlap, internal links, copy check), `site.py posts`, selection | markdown with frontmatter; H2s as `## ` lines |
| `show(slug) -> str` | backlinks stage, `site.py show` | the published text of one post, `''` if absent |
| `asset_exists(url_path) -> bool` | gate (author image, live figures) | does `/images/...` exist on the site |
| `backlinks(art, site) -> [paths]` | gate, `site.py links`, preview, pr | apply `<art>/backlinks.json` to posts in checkout `site`; `site=None` only checks against the published text |
| `preview(dirs)` | end of `seo-article` | a local build of the site with the new articles, never pushed; print the URLs |
| `pr(art, gate_output)` | `seo-publish` | branch, commit, push, open a reviewable change; print the URL and a line `worktree file: <path of the post in that checkout>` |
| `land(pr, ack) -> None` | `seo-publish` | wait for review and checks, merge, wait until live; exit 0 live, 2 review findings (print them), 3 still waiting (must return within ~9 minutes), 1 error |

An article dir passed to `preview`/`pr` holds `brief.txt`, `article.md` (frontmatter per your template) and
`figures/*.png` (plus `*.m.png` phone versions); the dir name is the slug. Figures are referenced in the article as
`site.image_url` with the slug filled in.

## Writing one

Start from `adapters/nextjs-markdown/adapter.py` (about 250 lines). Typical changes:

- **Hugo / Jekyll / Astro in git**: usually config only: `content_dir`, `image_dir`, `image_url`, `static_dir`,
  `build` (the preview server serves `<worktree>/out`; point `build` at a command that writes there, or change
  the directory in `preview`).
- **A CMS with an API** (WordPress, Ghost, Contentful): `live_posts`/`show` fetch posts and convert to markdown;
  `preview` creates a draft or preview link; `pr` creates an unpublished draft and prints its URL; `land` publishes
  it once a human approves in the CMS (exit 3 while waiting). Keep secrets in the environment, not `site.yaml`.
- **No review bot**: leave `review_bot: null`; `land` then waits only for required checks.

Check it with `python tools/blog-pipeline/site.py posts`, `site.py show <slug>`, `site.py overlap <brief>`, then
`site.py preview <a finished article dir>`.
