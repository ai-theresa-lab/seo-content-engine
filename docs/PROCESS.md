# Keyword selection, timeliness and refreshes

How `seo-select` picks keywords, how the pipeline keeps a picked keyword from going stale before it ships, and
when an existing post gets refreshed instead. Thresholds are in `site.yaml` (`keywords`, `recheck`, `gsc.refresh`);
the code is `tools/blog-pipeline/keywords.py` and `gsc.py`.

The rules were built for a young site (Ahrefs Domain Rating near 2). At that authority, "KD <= 25" keywords are
still out of reach when their top 10 is all DR 70-90 brands. What works is keywords whose top 10 already holds a
weak page, i.e. a page we can plausibly displace. The goal is organic clicks.

**Method vs. our choices.** The selection logic (weak slots, rechecks, lanes, refresh triggers) is the method.
The numbers (thresholds in `site.yaml`), the cadence (one post a day, refresh weekdays) and the examples
("X vs <incumbent>") are what the first site to run it (DR ~2, AI/B2B topics) chose; tune them for yours. A newer or
slower site can start with 2-3 posts a week and the Monday run alone.

## Priorities

Reachable top 10 (weak slot) > expected clicks > not a one-liner > trend > business fit. Business fit is a gate
(0 = drop) and a small weight, not a multiplier that triples a score.

## Cadence

| When | What |
|---|---|
| Daily | Exactly one new article every day, published only on the editor's explicit OK. Nothing publishes automatically. A refresh never replaces the day's new article. |
| Monday | Full `seo-select` run (budget cap 15000). It checks candidates until it has enough picks for 7 days plus a 3-draft reserve, minus drafts not yet live; crowded picks with a fragile slot become backups. The editor approves the week's plans in one pass. GSC refresh report. |
| Thursday | Light `seo-select` run (`light: true`, budget cap 6000) to top up the reserve (target = 4 days + 3 - drafts not live): fewer rows per source, no auto peers, at most `light.serp_checks` SERP checks. Catches new trending keywords. |
| Tue, Wed, Fri (default) | Up to one deep refresh each (see Refresh lane), on the editor's OK, shipped **in addition to** that day's new article; may move to another day when ready. |
| Monday | `freshness.py` on all live posts with the GSC report: prices checked against vendor pages weekly, versions and benchmarks monthly; a wrong price is fixed within 3 days as a light (facts-only) fix. |

Keep at least 3 drafted, rechecked articles in reserve (3-5). Publish order: trending picks first, then evergreen
picks oldest selection first, so no draft waits long in the reserve. Each brief records its selection KD and each
recheck the KD and days waited: if evergreen picks held more than ~5 days often lose their weak slot, split selection
evenly (Monday 5, Thursday 4). Warn the editor as soon as
the reserve drops below 3, so plans get approved before a day goes empty. If it still runs dry, fill the day from
passing candidates lower in SELECTION.md; never publish a keyword that fails the hard filters.

## 1. Sources (`keywords.py pool`)

a. **Seed groups** (`keywords.seeds`): Ahrefs matching terms for each group, ordered by traffic potential. Give every
   seed a topic qualifier; generic seeds such as "vs" or "alternatives" return noise.
b. **Low-DR peers** (`keywords.peers`): keywords where sites of DR <= 20 in your space rank in the top 10. If they
   rank, you can. Their rows are filled from Keywords Explorer (trend, parent topic, first seen, TP), so every
   filter below applies to them too.
c. **Auto peers** (full runs): the `auto_peers` (6) domains that held weak slots most often in earlier runs, 10
   keywords each.
d. **Trending**: computed on every candidate (see lanes below), not a separate source.
e. **Your own striking distance** (`gsc.py striking`): listed in `SELECTION.md` for the refresh lane, never new briefs.

## 2. Hard filters (inside the Ahrefs query, cheap)

KD <= `kd_max` (20, a prefilter only); a DR <= `weak_dr` (20) page somewhere in the top 10; volume >= `min_volume`
(100); traffic potential >= `min_tp` (200); not navigational. Branded keywords stay in: "X vs <incumbent>" comparisons
carried about 44% of the first site's clicks, at Ahrefs volumes under 300. After the query: last month's volume >= half
the 12-month average (drops dead spikes), and a keyword with a year ("... 2026") is replaced by its yearless form
(titles carry no year, and the year's volume dies with it), or dropped if that form has no data.

## 3. One-liner filter

Drop query shapes Google answers in one line (`keywords.one_liners`: "is X free", "X status", "X login",
"how much is", "who created", ...). SERPs where `max_landing` or more of the top 10 are official landing pages
are rejected in the SERP check.

## 4. Business fit (`seo-select` Fit stage)

An agent scores each candidate 0-3 from `company.description` and the tiers in `keywords.business` and writes
`fit.json`. Fit 0 is dropped; 1-3 weigh `fit_weight` (1.0 / 1.1 / 1.2).

## 5. SERP check (`keywords.py check`, ~260 units per keyword)

Candidates go in order of their own volume x fit weight x trend (a big parent-topic TP does not make a 100-search
variant win clicks). The run stops once it has **`target` picks** (`--target`, default: days to cover + `reserve`
- drafts not live, at most `briefs`) or hits `serp_checks` / the budget; SELECTION.md says when it came up short.
Before any SERP call:

- **Covered**: a keyword with the same intent as a live post's slug or any article job's primary or secondary
  keyword (`work/*/*/brief.txt`) is skipped and listed for the refresh lane. Intent = the keyword's words minus
  filler (best, free, top, list, vs, how...), plurals folded, price words as one ("claude cost" = "claude pricing").
- **Same intent this run**: only the first of a group is SERP-checked; the rest become its secondary keywords.
- **Recent verdicts**: keywords checked in the last `skip_days` (7), or rejected for no usable weak slot in the last
  `reject_skip_days` (28), are skipped.

Each checked keyword:

- **Weak slots**: top-10 organic pages with DR <= `weak_dr` and referring domains <= `weak_rd`. Need
  >= `min_weak_slots`, and **expected clicks** >= `min_expected_clicks`. Expected clicks = the median Ahrefs
  traffic of the weak slots. Ahrefs shows 0 traffic for many new small-site pages (it may see 1 of a new site's
  ranking keywords where Search Console shows dozens), so when the best weak page is new and shows 0, expected clicks =
  TP x the CTR share of its position, capped at `est_cap` (150), marked `~` in the table.
- **AI Overview**: when the SERP has one, the score is multiplied by `aio_factor` (0.6). Ahrefs measured AI
  Overviews cutting position-1 CTR by 58% and position-10 CTR by 19% (December 2025).
- **Crowd**: third-party pages with every keyword word in the title ("lookalikes"); over `max_lookalikes` is marked
  crowded. Product-name keywords inflate this; judge those by the weak slot.
- **Churn**: top-10 URLs that were not there `churn_days` ago. High churn means newcomers get in.
- **Fragile**: the slot may be gone before a new page ranks (indexing takes days, ranking weeks). Fragile when the
  only weak slot sits at the DR edge (DR > `edge_dr`) or was not in the top 10 `churn_days` ago (with two or more
  weak slots newness is ignored: most weak pages in AI SERPs are new), or when KD rose by `kd_jump` or more since
  an earlier run. Fragile picks keep their place with the score halved. A trending SERP needs `trending_min_weak`
  weak slots.
- **Cannibalization**: live posts scoring >= 15 on `site.py overlap` for the keyword (including a post with the
  keyword's exact slug): refresh that post instead of opening a second URL.
- **Same intent**: keywords sharing a weak-slot page or parent topic fold into one brief (the weaker one becomes a
  secondary keyword).

**Score = expected clicks x fit weight x trend x AIO factor** (x 0.5 when fragile), trend = last month / 12-month
average volume, clamped to 0.5-1.5. Picks and backups (crowded SERP plus a fragile slot) become draft briefs in `<run>/briefs/`; `SELECTION.md` lists
picks, backups, rejects with reasons, skipped (recently checked) keywords and refresh candidates.

## 6. Lanes

Each pick is tagged `Lane: trending | evergreen`. Trending means any of: last month >= `trend_spike` (1.5) x the
12-month average; >= `churn_trending` (8) of the top-10 pages new within `churn_days` (at 5, 9 of 12 AI keywords
came out trending); a news box in the SERP. A trending brief is written fast (bottom of the word range, one revise
round) and published within `publish_days` (3).

## 7. The brief's selection snapshot

`keywords.py check` writes `Lane`, `Selected On`, `Selected KD` and `Selected Weak Slot` lines into each draft
brief; `recheck` compares against them.

## 8. Recheck before work and before publishing

`python tools/blog-pipeline/keywords.py recheck <brief>` re-queries KD for the primary and secondary keywords
and the current top 10 (~190 units) and writes `recheck.json`. KD counts links to the top-10 pages, not the
authority of their sites, so the weak slot is the gate and KD is a band with hysteresis:

- **HOLD** (exit 4) if no weak slot is left in the top 10, or the primary's KD > `kd_hold` (30) and no secondary in
  the **same parent topic** is at or under `kd_max`;
- **PASS** otherwise, with `WARN` lines for: KD over `kd_max` (20); KD up `kd_jump` (4) or more since selection;
  the selected weak slot gone (others remain); a lone weak slot at the DR edge; a trending pick older than
  `publish_days`. Warnings mean "publish now or drop"; the editor decides;
- **SKIP** when there is no Ahrefs key or the brief has no `Primary Keyword:` line.

It runs before planning and drafting (`seo-article`) and before the PR (`seo-publish`); `force: true` skips it.
Held drafts keep `recheck.json` verdict HOLD; `keywords.py held "work/*/*"` rechecks them for release.

Example: "claude sonnet vs opus", selected 2026-12-21 at KD 3 with one weak slot, read KD 12 two days later after
a model launch (a WARN under these rules: up 9); the HOLD came when its last weak slot left the top 10.

## 9. Refresh lane (`gsc.py refresh --serp`, weekly)

Search Console decides, per query (a page's average position mixes all its queries), with other brands'
navigational searches removed (`gsc.exclude_queries`; they inflate impressions and never click):

| Trigger | Rule (`gsc.refresh`) | Work |
|---|---|---|
| Striking | page >= 28 days old; queries at positions 8-30 with >= 300 impressions in 28 days | deep: a section for each query the page shows for but does not answer (see "Not answered" below), a direct answer up top, internal links from strong posts |
| Low CTR | position <= 10 (`ctr_max_position`), >= 500 impressions, CTR under half of **your own** CTR at that position | title and description only |
| Decay | >= 20 clicks two windows ago, then down 30%+ in each of the next two 28-day windows | deep: see who passed it, update content and data |
| Stale facts | `freshness.py` (prices weekly, the rest monthly) | facts only; prices within 3 days |
| Cannibalization | two of your URLs swap for one query | merge, 301 the weaker (site change: editor's OK) |

Do not refresh: posts under 28 days old; posts refreshed within `cooldown_days` (56); posts with no impressions (a
keyword problem: merge or retire); top-3 posts except for facts. Keep the URL, keep every section that has
impressions (add, do not cut), bring company mentions within the post's cap (no separate cleanup pass), and set `updatedAt` in the frontmatter only for a real refresh: it drives the
page's dateModified and sitemap lastmod.

`--serp` adds the weak slots in each page's top striking query (~150 units a page) and sorts the list
most winnable first: a page among DR 90 brands climbs a little; one next to weak pages can reach the top 5.

**Not answered.** For queries at positions 5-30 with >= 30 impressions in 28 days (long prompt-like queries
skipped), a query is not answered well when: (a) no section covers its entity or question; (b) it is mentioned in
passing with no specifics; (c) the answer is buried, not in the first 2-3 sentences under a heading worded the
way searchers word it; (d) its top-3 pages cover points the post lacks; (e) it is a main traffic source but the
title and description miss its wording. Each change in a refresh plan names its query and which case it fixes.

**Weak slots, trial.** `SELECTION.md` also lists rejected keywords whose top 10 holds "thin" pages: any DR, RD <= 2,
~0 traffic (auto-made compare pages). Report only: one comparison keyword had no weak slot, yet a DR ~2 post
ranked #3 next to such pages. Adopt as a weak-slot type only after a few runs show such picks rank.

**Deep refresh flow** (`seo-refresh` workflow, `{jobs:[{slug, out}]}`):
1. Plan: `gsc.py page <slug> --serp` (queries now vs before, posts shown for the same queries, weak slots) ->
   `<out>/plan.md` for the editor plus `<out>/brief.txt` (`Lane: refresh`, live H2s + new ones). Stops here.
2. Rerun with `approved: true`: revised `article.md` (add, do not cut; fact pass), `backlinks.json`, independent
   fact check, fixes, `gate.py` PASS, local preview.
3. On the editor's "publish": `seo-publish` as for a new post. `Lane: refresh` skips the keyword hold; the
   adapter keeps `publishedAt`, sets `updatedAt` to the merge day and titles the PR "Refresh ...".

Frequency: 3 deep refreshes a week (Tue, Wed, Fri), up to 3 title/fact fixes on top; 4 deep a week past 100 posts. Measure a
refresh by the post's **share** of blog clicks, 28 days before vs after (seasonality hits every post alike).

**Indexing alarm**: the same report inspects posts 14-42 days old. If more than `index_alarm` (20%) are not
indexed, slow new posts to 3 a week until they are.

## 10. Other after-publish checks

`gsc.py` weekly report; `keywords.py held` for parked drafts.

## Ahrefs units

Units per call are rows x fields (the minimum is 50 per call). Rough costs: matching terms ~38 units a row; a
peer's organic keywords ~23 a row; a SERP check ~260 per keyword; a recheck ~190. A full run spends about 12000,
a light run about 4000; with daily rechecks that is ~18000 a week. Every command prints `Ahrefs units used: N`;
`--budget N` stops new calls once N is reached (the last call may overshoot).
