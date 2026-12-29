# SEO Content Engine

[![smoke](https://github.com/ai-theresa-lab/seo-content-engine/actions/workflows/smoke.yml/badge.svg)](https://github.com/ai-theresa-lab/seo-content-engine/actions/workflows/smoke.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**An open-source content engine for young websites: it finds the searches you can actually win, writes
researched and fact-checked articles for them, and keeps a person in charge of every publish.**

Built on [Claude Code](https://claude.com/claude-code) workflows. Point it at your site with one config folder.
In daily production on a B2B blog since late 2026: one new article a day, plus weekly refreshes.

---

## Why

A new site cannot win "best CRM software". It can win searches where the first page is held by pages as weak as
its own. Most AI writing tools skip that question and produce generic text for any keyword you give them. This
pipeline treats keyword choice, accuracy and editorial control as the hard parts:

- **Pick winnable keywords, not popular ones.** Every candidate is checked against the live first page for
  "weak slots" (low-authority pages that rank anyway) and an estimate of the clicks a #1 to #10 spot brings.
- **Only say what is true.** Drafts are fact-checked against sources, product prices and claims are tracked
  for staleness, and anything the article says about your company must come from your own facts file.
- **People decide, agents do the work.** Nothing is committed, pushed or published until an editor approves.

## What it does

| Stage | What happens | Human step |
|---|---|---|
| **Select** | Pulls candidates from seed topics, low-authority competitors, trends and your own Search Console. Filters by difficulty, volume and fit, then checks the first page of each one. The number of checks adapts to how many drafts you still have in reserve. | Editor picks the briefs |
| **Write** | Researches the topic, studies the current top results, and plans the article. After approval it drafts, adds figures, fact-checks, gets an expert-style review, revises until hard checks pass, runs an adversarial audit against the #1 result, and adds links to it from 2-3 related posts. | Editor approves the plan, then reads a local preview |
| **Publish** | Rechecks the keyword, opens a pull request on your site repo, runs a review-bot fix loop, merges and confirms the page is live. | Runs only after an explicit "publish" |
| **Refresh** | Uses Search Console to find live posts that rank but under-deliver (low CTR, slipping position, queries the post does not answer) and plans targeted rewrites. | Editor picks posts and approves the plan |
| **Monitor** | A local one-page dashboard: search clicks, impressions, average position and visits for the last 7 or 28 days against the period before, top gaining pages and top searches. | - |

```mermaid
flowchart LR
  A[Select<br/>winnable keywords] --> B{{editor picks}}
  B --> C[Research + plan]
  C --> D{{editor approves}}
  D --> E[Draft, fact-check,<br/>review, audit]
  E --> F{{editor reads preview}}
  F --> G[Publish via<br/>reviewed PR]
  G --> H[Monitor + Search Console]
  H --> I[Refresh plans]
  I --> D
```

A keyword recheck runs before every stage; a keyword that became harder is held, not written.

## What you need

- **Claude Code** with the Workflow feature (Anthropic login or API key). A batch of three articles runs about
  40 subagents and takes a little over an hour from research to preview.
- **Ahrefs API** (Lite plan or above) for keyword and first-page data, under 25,000 units a week at one post a day (Lite includes 200,000 a month).
- **Your site in git**: markdown posts plus a static build for the local preview. A Next.js-style adapter is
  included; other setups need a small adapter (`docs/ADAPTERS.md`). `gh` with push rights for publishing.
- **Optional:** Google Search Console and GA4 (refresh lane, dashboard), a PR review bot.
- Python 3.11+, `pyyaml`, `playwright`, Node/npm for your site build, Git Bash on Windows.

## Quickstart

```bash
git clone https://github.com/ai-theresa-lab/seo-content-engine ~/blog-pipeline
pip install pyyaml playwright && python -m playwright install chromium

# 1. your config folder: site, authors, seed topics, and facts.md (the only claims allowed about you)
mkdir -p ~/blog-config && cp ~/blog-pipeline/config/site.example.yaml ~/blog-config/site.yaml
#    see examples/acme/ for a filled-in config of a fictional company

# 2. a workspace that links the pipeline, your config and your site
~/blog-pipeline/setup.sh ~/blog-ws ~/blog-config
git clone <your site repo> ~/blog-ws/<site.repo from site.yaml>
cp ~/blog-pipeline/.env.example ~/blog-ws/.env      # AHREFS_API_KEY, Search Console settings

# 3. checks
cd ~/blog-ws
python ~/blog-pipeline/tests/smoke.py              # offline, ~10 s
python tools/blog-pipeline/config.py               # what the agents will be told about your site
```

Then run the workflows from `claude` in the workspace:

```js
Workflow({scriptPath: ".claude/workflows/seo-select.js",  args: {run: "work/2027-01-05-select"}})
Workflow({scriptPath: ".claude/workflows/seo-article.js", args: {jobs: [{brief: "work/2027-01-05-select/briefs/x.txt",
  slug: "x", out: "work/2027-01-05/x", byline: "Jane Doe", date: "2027-01-05"}]}})   // rerun with approved: true
Workflow({scriptPath: ".claude/workflows/seo-publish.js", args: {dirs: ["work/2027-01-05/x"]}})  // only on "publish"
Workflow({scriptPath: ".claude/workflows/seo-refresh.js", args: {jobs: [{slug: "y", out: "work/2027-01-06-refresh/y"}]}})
```

```bash
python dashboard/serve.py      # traffic dashboard on http://127.0.0.1:8788
```

The weekly rhythm (full selection on Monday, a light one on Thursday, one new post a day, refreshes on top) and
every threshold are explained in [`docs/PROCESS.md`](docs/PROCESS.md).

## Repository layout

| Path | What |
|---|---|
| `.claude/workflows/` | `seo-select`, `seo-article`, `seo-publish`, `seo-refresh`, `seo-blind-compare` |
| `tools/blog-pipeline/` | keyword research and checks (`keywords.py`), draft gate (`gate.py`), Search Console reports (`gsc.py`), traffic digest, freshness register, figure rendering, Ahrefs client |
| `dashboard/` | local traffic dashboard |
| `adapters/nextjs-markdown/` | publishing adapter for a markdown + static-build site |
| `config/site.example.yaml` | config template with every key |
| `docs/` | process and thresholds, adapter guide, writing guide and article template |
| `examples/acme/` | a complete config for a fictional company |
| `tests/smoke.py` | one offline check per tool |

## Safety

Agents write only in their own run folder and treat your site checkout as read only. Publishing needs a
person's explicit OK and passes the review bot and required checks before merging. Secrets stay in the
environment or `.env`, never in config.

## Contributing

Issues and pull requests are welcome. Good first contributions: an adapter for another site generator
(Hugo, Astro, WordPress), a keyword data source other than Ahrefs, translations of the dashboard labels; see [`CONTRIBUTING.md`](CONTRIBUTING.md). Licensed under Apache-2.0.
