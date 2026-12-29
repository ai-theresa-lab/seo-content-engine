# Pipeline reference

| File | What it is |
|---|---|
| `WRITING_GUIDE.md` | The rules: brief constraints, editorial defaults, structure, substance, voice, figures, checklist |
| `ARTICLE_TEMPLATE.md` | Plan file and article skeleton; figure recipe |
| `../../tools/blog-lint/blog_style_lint.py` | Style lint (banned words, em dashes, sentence length, filler phrases) |

Site-specific inputs come from `blog-config/` (`site.yaml`, the facts file, house rules); run
`python tools/blog-pipeline/config.py` to see them resolved. Selection rules: `docs/PROCESS.md` in the repo.

## seo-article

```
Workflow({scriptPath: ".claude/workflows/seo-article.js", args: {jobs: [{brief: "work/<date>/<slug>/brief.txt",
  slug: "<slug>", out: "work/<date>/<slug>", byline: "<author>", date: "YYYY-MM-DD", notes: "<editor decisions>"}]}})
```

- **Guard** (first step): claims each `out` folder with `.seo-article.lock` (skips folders locked by a run under 3
  hours old, or, for fresh jobs, folders that already hold `article.md`), then runs `keywords.py recheck` on each
  job's brief. HOLD stops that job and is reported in the result's `held` list. `force: true` on a job overwrites
  an existing `article.md` and skips the recheck; `force: true` in the args only skips the recheck (all jobs).
- **Editor gate:** a fresh job runs research + plan only and stops. Research writes `serp.json` (top results'
  length, H2s, unique points) and real public material; the plan names 2-3 information-gain items and a length
  target from the SERP. Read `<out>/plan-review.md`, edit `plan.md` if needed, then rerun the job with
  `approved: true` to draft (the recheck runs again).
- **Draft -> checks -> revise -> audit:** figures | fact-check | expert review in parallel; revise until `gate.py`
  passes; adversarial audit scored against the #1 result (information_gain < 4 or another score < 3.5 sends it
  back); up to 3 audit/revise rounds (trending lane: 1); a final polish; phone-figure QA; 2-3 backlinks from live
  posts (`backlinks.json`); a local preview.
- Other job flags: `reaudit: true` (audit loop on an existing draft), `replaces: true` (rewrite a live post blind).
- After editing a workflow mid-session, launch it by `scriptPath`: launching by name can run the copy cached when
  the session started.

Output per article: `brief.txt`, `recheck.json`, `research.md`, `serp.json`, `plan.md`, `plan-review.md`,
`article.md` (+ `.v1/.v2/.vfinal` backups), `figures/`, `changes.md`, `audit-<round>.json`
(`python tools/blog-pipeline/audits.py` tabulates every run), `backlinks.json`.

## Checks

- `gate.py <brief> <article> [--no-links] [--strict]`: FAIL on frontmatter/H2 mismatch with the brief, word count
  outside the range, lint FAIL lines, missing figures or phone versions, internal links to non-live posts, broken
  external links, too many company mentions for the brief's placement line. WARN on: primary keyword missing from
  title/description/first 100 words, title > 60 or description outside 120-160 chars, topic overlap with live
  posts, a future date, sentences copied from live posts, backlinks that won't apply.
- `site.py overlap <brief>`: top 5 live posts by topic overlap (cannibalization).
- `render_figs.py <dir>`: figure HTML -> PNG with layout checks.

## Human steps

1. Pick keywords from `SELECTION.md` (`seo-select`) and edit the draft briefs.
2. Approve each plan (`plan-review.md`).
3. Read the preview and say which articles to publish, and when.

## seo-publish

```
Workflow({scriptPath: ".claude/workflows/seo-publish.js", args: {dirs: ["work/<date>/<slug>"]}})
```

Per article: keyword recheck (HOLD = no PR, status `held`; `force: true` skips it) -> `site.py pr` (gate with
links, a PR branch from the base branch, date = today unless the post is already live, build + checks, commit, push,
PR, review bot) -> `site.py land` (waits for the review bot on the head commit; an agent verifies each finding,
fixes the PR and the work copy, replies, re-requests review; up to 3 rounds; findings it verified as wrong are
acknowledged with `--ack`) -> required checks -> squash merge -> live URL and sitemap check.

## Freshness

Prices, plan names, model versions and benchmark scores go stale. Once a month:
`python tools/blog-pipeline/freshness.py --older-than 60 --out work/<date>-freshness/register.md` lists each
time-sensitive sentence in live posts with the first external URL in it. Re-check each and fix stale ones with a
normal site PR. `python tools/blog-pipeline/keywords.py held "work/*/*"` rechecks drafts parked by a HOLD.
