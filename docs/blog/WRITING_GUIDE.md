# Writing guide

How the pipeline writes an SEO article from a brief. These rules are the defaults; a site's house rules file
(`house_rules` in `site.yaml`) adds to or overrides them. "The company" means `company.name` in `site.yaml`;
its products and allowed claims are in the facts file (`facts`). The rules were distilled from human editors'
revisions of pipeline drafts; treat them as good practice, not a proven ranking formula.

## 1. Inputs and fixed constraints

- **The brief is binding.** Keep the meta title, meta description, slug and H2 headings exactly, in order.
  Obvious typos in a brief (e.g. a statement heading ending in "?") may be fixed; note them. H3s are ours.
- **No H2 after the conclusion.** The last article H2 must be the last H2 on the page.
- **Length:** the median of the top 3 search results +-20%, inside the brief's range (up to 3,000 words when
  the range is tight for its H2 count). Trending-lane briefs aim at the bottom of the range.
- **Byline:** one of `authors` in `site.yaml`, as the editor assigns.
- **Format:** the site's frontmatter template (`python tools/blog-pipeline/config.py` prints it). Figures go to
  the article's `figures/` folder and are referenced with the site's image path.
- **Publishing path:** after the user's OK, the `seo-publish` workflow. The PR also carries 2-3 one-sentence
  links from related live posts to the new one (`backlinks.json`).

### Editorial defaults (apply to every article unless the house rules say otherwise)

1. **Title wins over brief notes.** If the brief's notes contradict its meta title (e.g. title "10 Best", notes
   "write 7 tools"), follow the title.
2. **Length can go to 3,000 words** when the brief's range leaves under ~250 words per H2. Do not pad.
3. **Overlap with our own posts is allowed.** Each article covers what its own title promises, even where a live
   post covers the same ground. Link related posts where they help.
4. **The company goes on a ranked or comparison list only when it is in the same category** as the other
   entries. Rank it #1 only when the brief asks; otherwise place it by stated criteria, describe competitors
   fairly, including who the company is not for, and add the disclosure line (`company.disclosure`) near the top.
5. **Company placement is set in the brief, not by the writer.** Each brief carries
   `<company.short>: none | link | list`. `none` (default): zero mentions; the page's own CTA does the selling.
   `link`: at most one plain sentence, where the reader would need help, linking a related live post, no product
   claims. `list`: one same-format entry plus the disclosure line. No closing sales paragraph in any mode.
   `gate.py` enforces the count (`company.mention_caps`).
6. **Build on real, public material.** No invented companies, customers or incidents as examples. Examples come
   from public, checkable sources: open-source repos and issues, official docs and pricing, public benchmarks,
   published postmortems, or a short command/snippet we run and show the output of.
7. **Every article must beat the current #1 result on something concrete** (information gain), named in the
   plan and checked by review and audit. The editor approves the plan (`plan-review.md`) before drafting.
8. **Keywords move.** A brief carries the keyword's selection snapshot (`Lane`, `Selected On`, `Selected KD`,
   `Selected Weak Slot`); the workflows recheck it before planning, drafting and publishing (docs/PROCESS.md).

## 2. Research before writing

1. Read the top 5 Google results for the target keyword. Record their intent, depth, subtopics, tools named,
   examples, and what none of them does well.
2. Collect primary sources: official product docs, papers, standards, first-party engineering blogs. Do not cite
   SEO listicles or competitors' marketing pages as evidence.
3. Verify every number on the source page itself. Label vendor-reported numbers as such. Drop numbers you cannot
   verify.
4. Find one real scenario that can carry the article (see section 4).

## 3. Structure

- **Opening (2-3 short paragraphs, no heading):** the first sentence answers the keyword directly. The second
  paragraph tells the reader when this matters and when it does not. No scene-setting cliches.
- **Figure 1** right after the opening; its caption is a full sentence stating the takeaway.
- **First H2:** a one-sentence definition, then context.
- **Body:** numbered H3s for procedures; tables for comparisons; prose for reasoning. Avoid walls of bullets or
  equally weighted cards.
- **Conclusion:** two short paragraphs: a general, method-level summary and the decision rule. Do not end on the
  running example's specific outcome. No CTA, no new material.
- **Rhythm:** keep each H2 section under about 400 words.

## 4. Substance (what makes it not read like a generic AI answer)

- **One running example.** Follow a concrete case through the article. Include what goes wrong and what the
  reader should do then, not only the happy path.
- **Decision tables.** Column headers name the reader's question ("What to measure", "Sensible starting point"),
  not abstract feature labels.
- **Honest limits.** Every major claim gets its cost or failure mode. Say what a tool or approach does *not* do.
- **Label illustrations.** Hypothetical numbers and scenarios are marked as such.
- **Every H2 carries something specific:** a number with its source and date, a named product or version, a table
  built from primary sources, a quote, or a command with its output. A sentence that would read the same in an
  article about any other product is filler: replace it with the fact or cut it.
- **Original synthesis counts as information gain**: a table or calculation built from public primary data (e.g.
  official prices turned into cost per task) is ours even though every number in it is public.
- **Every paragraph earns its place.** Include a fact only if it helps the reader understand, decide or act.
- **Practise what the article preaches.** If the running example did something the article warns against, say so.
- **Attribute detection precisely.** Say who or what found a problem (a person running tests, an AI agent, a
  product scan). Never credit the company's product with a result a person found.
- **A news hook (optional, small).** One recent public event may return in the section it fits best (3-5
  sentences). Quote only what the parties themselves confirmed, with a link. Never in the opening.
- **Real cases must be checkable.** Verify every detail against the public source.

## 5. Sources and links

- 5-20 external links, mostly primary. Put the link on the claim it supports, with descriptive anchor text.
- 1-2 internal links to related live posts.
- Every price, plan, model-version or benchmark claim sits in a sentence that links its source and says
  "as of <Month YYYY>", so `tools/blog-pipeline/freshness.py` can find and re-check it.

## 6. Mentioning the company

- The brief's placement line decides (editorial defaults 4-5); most articles have none.
- Write a mention as a case: the problem, what the product does (facts file only), its limit. No superlatives.
- Phrase every mention for this article's topic, in new words; never copy it from an earlier post. `gate.py`
  warns on any sentence that shares a 10-word run with a live post.

## 7. Style

- Short paragraphs (2-4 sentences), plain words, specific actors and verbs.
- Define a technical term the first time it appears, in the same sentence.
- Use the target keyword naturally in the opening, the first H2 section and the conclusion; do not stuff it.
- Code, commands and file names in code style.

### Voice baseline

| Measure | Rule |
|---|---|
| Percent figures | Write them as "74%"; never rephrase as "74 of 100" or "74 percent" |
| Sentence / paragraph length | ~14 words / 2-4 sentences; vary length |
| Bullets, bold, em dashes | Prose by default; bullets only for a real list of 3-5 parallel items; no em dashes |
| Code blocks | A short fenced block only where code is clearer than prose |
| Examples | 1 running scenario in most sections, 2-3 doc-backed named examples; depth over count |
| Points per post | about 12-15 |

### Avoiding an AI-generated voice

- No em dashes, "not just X but Y", reflexive triplets, rhetorical questions, or "In today's..." openers.
- No closing summary sentence on each paragraph ("This means...", "In short..."). End on the fact.
- No "**Label:** text" bullets. Write a sentence with a subject and a verb.
- Banned words (the lint fails on them): crucial, leverage, robust, seamless, delve, landscape, unlock, empower,
  streamline, pivotal, navigate, realm, elevate, comprehensive, holistic, furthermore, moreover, game-changer.
- Name who did what. Prefer the concrete noun to the category. Hedge only where the evidence is uncertain.
- `tools/blog-lint/blog_style_lint.py <file>` must show no FAIL lines.

## 8. Figures

- Two figures per article: one overview near the top, one on the running example or a key process.
- Each must be legible on a phone (the pipeline draws a 900x1200 `.m.png` version) and have a caption that states
  its point.
- Draw from real artifacts: actual output, a diff, a log line, a table of values. Left-aligned sentence-case
  title, one plain line under it, brand mark small in a corner (`tools/blog-pipeline/fig-base.html`; edit its
  palette for your site). No centered poster title, numbered circles or slogan bars; that reads as AI-made.

## 9. Before publishing

- [ ] Metadata, slug and H2s match the brief.
- [ ] Every number checked against its source; vendor numbers labelled; the scope of each number stated correctly.
- [ ] Products, prices and benchmarks current as of the drafting date; every link returns 200.
- [ ] Expert review and audit must-fix items resolved; `gate.py` passes.
- [ ] Company claims match the facts file.
- [ ] Keyword recheck PASS (or the editor forced it knowingly).
- [ ] The user has read the preview and decided to publish.
