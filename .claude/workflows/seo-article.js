export const meta = {
  name: 'seo-article',
  description: 'SEO brief -> researched, drafted, illustrated, fact-checked blog article for the configured site (never publishes)',
  whenToUse: 'Turn one or more SEO briefs into ready-to-review blog articles. args: {jobs:[{brief, slug, out, byline, date, notes?, replaces?, reaudit?, force?, approved?}], root?}. Fresh jobs stop after the plan for the editor (plan-review.md); rerun with approved: true to draft from the approved plan. A keyword recheck runs first and holds a job whose keyword got harder (force: true overrides).',
  phases: [
    { title: 'Guard', detail: 'locks + keyword recheck' }, { title: 'Research' }, { title: 'Plan' }, { title: 'Draft' },
    { title: 'Check', detail: 'figures, fact-check and expert review in parallel' },
    { title: 'Revise' }, { title: 'Audit' }, { title: 'Figure QA', detail: 'phone figures vs desktop' }, { title: 'Backlinks', detail: '2-3 live posts link to the new one' }, { title: 'Preview', detail: 'local build + server on :8766' },
  ],
}

// Paths are relative to the blog workspace (setup.sh). The site, company, facts file, house rules, authors and
// frontmatter come from blog-config/site.yaml; `python tools/blog-pipeline/config.py` prints them for agents.
// Docs: docs/blog/WRITING_GUIDE.md (rules), tools/blog-pipeline/gate.py (hard checks).
const R = (args && args.root) || ''  // workspace root; default: the directory Claude Code was started in
const WHERE = R ? R : 'the current directory (the blog workspace root)'
const jobs = Array.isArray(args) ? args : (args.jobs || [args])
const FORCE = !Array.isArray(args) && !!args.force

const ctx = j => `You are one stage of an SEO article pipeline for the blog configured in blog-config/site.yaml. Work in ${WHERE}.
Brief (binding): ${j.brief}. Slug: ${j.slug}. Byline: ${j.byline}. Drafting date: ${j.date}.
Your folder: ${j.out}/ (write only there). First run python tools/blog-pipeline/config.py: it names the company, the site, the facts file (the only company/product claims allowed), the house rules, the authors, the frontmatter template and the figure path. Read the facts file, docs/blog/WRITING_GUIDE.md (its 'Editorial defaults') and the house rules file (which override those defaults) before acting.
"The company" below means company.name from that summary; its placement in this article is set by the brief's placement line (named in the summary, e.g. '<Company>: none | link | list').
Never touch repos/ or worktrees/ (read only), never commit, push or publish anything. Never call the Artifact, ArtifactData, Slack, Docs or any other publishing/sharing tool; output is local files only.
${j.replaces ? `Isolation: you are writing "${j.slug}" from scratch. Do NOT open the live version of ${j.slug} in any form (site.py show ${j.slug}, its files in the site checkout under repos/, its images, its live URL), or anything under work/ except your own folder and the brief. Treat ${j.slug} as not yet live (do not link to it; a note in the facts file that the cluster "owns" this topic refers to your article).` : ''}
${j.notes ? `Editor notes: ${j.notes}` : ''}`

const ISSUES = {
  type: 'object',
  properties: {
    issues: { type: 'array', items: { type: 'object', properties: {
      severity: { enum: ['must-fix', 'should-fix', 'nice'] }, location: { type: 'string' },
      problem: { type: 'string' }, fix: { type: 'string' }, evidence: { type: 'string' } },
      required: ['severity', 'location', 'problem', 'fix'] } },
    summary: { type: 'string' },
  },
  required: ['issues', 'summary'],
}

const research = j => agent(`${ctx(j)}

STAGE: research. Do not write the article. First copy the brief file to ${j.out}/brief.txt unless it is already there (publishing reads it from there).
A. SERP: search the main keyword (from the slug/meta title) and read the top 6-8 results. Per page: intent, depth, subtopics, tools and examples named, weaknesses. Then the gaps none covers well.
B. Primary sources for every H2: official docs, papers, standards, first-party engineering blogs, vendor pricing pages. For each: URL, the exact sentence or number you verified on the page, date. Label vendor-reported numbers. Note products renamed or discontinued in the last 12 months. No SEO listicles as evidence. If curl gets 403, try WebFetch or a browser; drop what you cannot open.
B2. Research and studies: if the topic has a research or survey literature, find 2-8 papers, studies or official surveys (recent preferred) whose findings bear on specific H2s; if it has none, write "none applies" and lean on B. For each: link, the one finding with its number as stated in the paper (read the abstract and the relevant section, not just the title), and which H2 it supports. Prefer papers with a measured result over position papers.
C. News hook (optional): 1-3 public events from the last ~4 months that map onto the article's point, with what the parties themselves confirmed (quote + link). Skip partisan or contested events. "None fits" is a valid answer. A hook never opens the article.
D. Company: read the brief's placement line (none | link | list). none: skip this section. link: name the 1-2 live posts (python tools/blog-pipeline/site.py posts) a reader would follow from this topic. list: the facts for one list entry from the facts file and the public site only, plus who the company is NOT a fit for.
E. Real material (no invented companies, customers or incidents as examples; build on public, checkable material). Find 2-4 public, checkable artifacts the article can be built on: an open-source repo or issue thread, an official doc or pricing page, a public benchmark or leaderboard, a published postmortem, or a short command/code snippet you run yourself (record the exact output). For each: link, what it shows, which H2 it serves.
F. SERP benchmark: write ${j.out}/serp.json = {"dominant_intent": "...", "top": [{"url", "words", "h2s": [...], "unique_points": [...], "has_code": bool, "has_original_data": bool, "has_screenshots": bool}], "median_words_top3": N} for the top 3-5 organic pages (skip forums and videos), from the pages you read in A.
Mark each item [V] verified on the page or [U] unverified.
Write ${j.out}/research.md (sections A-F). Return a 150-word summary.`, { label: `research:${j.slug}`, phase: 'Research' })

const plan = j => agent(`${ctx(j)}

STAGE: plan. Read ${j.out}/research.md, docs/blog/ARTICLE_TEMPLATE.md section 1, the list of live posts (python tools/blog-pipeline/site.py posts), and the house-voice reference post named in the config summary.
Write ${j.out}/plan.md following ARTICLE_TEMPLATE section 1, plus:
- The reader question the meta title promises to answer. Cover everything the title promises even where a live post overlaps; link related live posts where they help (WRITING_GUIDE 'Editorial defaults' 3).
- Information gain (the reason this article should outrank the current top 3): from ${j.out}/serp.json, list 2-3 concrete things this article will have that none of the top 3 has (a worked artifact, a decision table, a current comparison, a runnable snippet with output, a sharper answer to the dominant intent). Name the section each one lands in. If you cannot find two, say so under "Open items for the editor"; do not invent filler.
- Cannibalization: run python tools/blog-pipeline/site.py overlap ${j.brief}. For each live post scoring 15+, one line on how this article's angle differs (same search intent splits clicks) and where it links to that post.
- Running example: one, carried through 4-6 sections, built on the real public material in research.md section E (or an approved real case from the facts file, using only details it states). Never an invented company, customer or incident. Record who found what.
- Product mentions must sit where the reader needs them: never as a sales pitch inside an explanatory section, never first in a table you call unranked.
${j.lane === 'trending' ? "- Length (trending lane: the topic is timely, speed beats depth): target the BOTTOM of the brief's word range whatever the SERP median. Keep only the H2 content a reader needs now; the article gets one revise round." : "- Length: target = median_words_top3 from serp.json +-20%, kept inside the brief's range (or its bottom if the SERP median is lower). Do not write to the top of the range by default."} Per H2: words, what goes in (with [V] sources only), what is left out. If the budget per H2 is under ~180 words, merge points rather than padding.
- Required items the brief asks for (tool counts, "#1" placements, H3 lists). If the brief contradicts itself (e.g. title says 10, notes say 7), follow the title (Editorial default 1) and record the conflict under "Open items for the editor".
- Company placement follows the brief's placement line (Editorial defaults 4-5): none = no mention at all (the page's own CTA does the selling); link = at most one sentence, where the reader would naturally need help, linking a related live post, no product claims; list = one entry in the list, same format and length as the others, including who it is not for, placed by the stated criteria (never #1 unless the brief says), plus the disclosure line from the config summary near the top. No closing sales paragraph in any mode.
- Evidence plan: under each H2, list the specific evidence it will carry (a number with source and date, a named product/version, a table, a quote, a command with output), each from research.md marked [V]. An H2 with nothing specific to carry gets merged or cut, not padded.
- Two figures, each drawn from real artifacts of the running example or real data (a table of actual values, an annotated screenshot, document or form excerpt, a price breakdown, a log or diff for technical topics): file name, title, one-line lede, exact content. No generic concept diagrams, numbered circles, icons grids or slogan bars.
- News hook: use one only if it truly maps; 3-5 sentences, inside the H2 it supports, never in the opening.
Then write ${j.out}/plan-review.md for the editor, under 200 words: the angle in one sentence, the information-gain items, the running example and its real source, the length target with its SERP basis, company placement, a one-line evidence list per H2 (what concrete source or data each section carries), the keyword recheck (lane, verdict and reasons from ${j.out}/recheck.json, if it exists), and open items. The editor approves or edits it before drafting.
Return the content of plan-review.md.`, { label: `plan:${j.slug}`, phase: 'Plan' })

// Search snippets and AI assistants quote passages that stand on their own.
const GEO = `- Search snippets and AI assistants (GEO): within the first two paragraphs, a definition sentence of the form "<primary topic> is ...". Directly under the first H2, a 40-60 word direct answer to the primary query. At least one comparison or summary table where the topic allows. Key sentences self-contained and quotable: concrete numbers, named sources, no "as above" or "this".
- Readers are practitioners: keep definitional H2s ("What is", "Why it matters", "Types of") to 2-3 sentences and spend the words on hard content. Back key claims with the studies and primary sources in research.md (state the finding and its number, linked). Build examples on public, checkable material, not on unpublished internal tests.
- Opening: the first sentence answers the search query; no news, statistics wall or scene-setting in the first 100 words.`
const draft = j => agent(`${ctx(j)}

STAGE: draft. Read ${j.out}/plan.md and ${j.out}/research.md, docs/blog/ARTICLE_TEMPLATE.md section 2, and the house-voice reference post named in the config summary (voice to match).
Write ${j.out}/article.md (deliver every information-gain item from plan.md in the section it names):
- Frontmatter per the config summary's template: title and SEO title = meta title, SEO description = meta description (exact), plain one-sentence excerpt, date "${j.date}", author "${j.byline}" with its image from the authors list.
- H2s exactly as the brief, in order; nothing after the Conclusion. Figures referenced with the figure path from the config summary for slug ${j.slug}: ![Figure N. <full-sentence takeaway>](<path>/<name>.png) with names from the plan.
- Voice: ~14-word sentences, 2-4 sentence paragraphs, plain words, specific actors and verbs, every term defined on first use. Prose by default (bullets only for a real list; a short code block only where code is clearer than prose). Write percentages as "74%", never "74 of 100" or "74 percent". No em dashes, rhetorical questions, "not just X but Y", reflexive triplets, summary closers ("This means..."), banned words in the guide. Each paragraph earns its place: a fact the reader can use, a limit, or a step.
- Links on the exact claim they support, descriptive anchors, 8-15 external (primary), 1-2 internal to live posts.
- Conclusion: two short paragraphs, method-level summary with the keyword, then a decision rule. Not the example's outcome.
- Substance: every H2 carries at least one specific item from the plan's evidence list. Cut sentences that would be true of any product or topic ("helps teams work smarter", "plays a key role"); replace them with the fact or drop them. The company: exactly as the brief's placement line and the plan say; gate.py fails on extra mentions.
${GEO}
Then run: python tools/blog-pipeline/gate.py ${j.brief} ${j.out}/article.md --no-links --strict and fix until it shows no FAIL except missing figures (figures are drawn later). Return the final lint metrics line.`, { label: `draft:${j.slug}`, phase: 'Draft' })

const figures = j => agent(`${ctx(j)}

STAGE: figures. Read ${j.out}/plan.md (figure specs) and ${j.out}/article.md (figure references and captions).
For each figure referenced in article.md, copy tools/blog-pipeline/fig-base.html to ${j.out}/figures/<name>.html and build it. Keep the BASE CSS, brand mark, palette and 1536x1024 body. Text >= 25px, about 30-45 words, left-aligned sentence-case title and one lede line.
Draw from real artifacts: actual values, table rows, document or screen excerpts (log lines and diffs for technical topics), labelled "illustrative" when the example is. It must look like an expert annotated a real artifact, not a slide: no centered poster title, kicker, numbered circles, icon grids, gradient cards or dark slogan bar. Every label must agree with the article text.
Then draw the mobile version of each figure: copy tools/blog-pipeline/fig-base.m.html to ${j.out}/figures/<name>.m.html (900x1200 body, text >= 34px; the site shows it on phones, where the desktop PNG shrinks to ~22%). Same title, same facts and labels, panels stacked vertically, only the lines that carry the point (about 25-35 words of body text); never a squeezed copy of the desktop layout. Before rendering, list every number, label and quote in the desktop figure and check the phone version keeps each one that the figure's point or any arithmetic depends on (a QA pass on 32 phone figures found 14 that had dropped one), and that its subtitle does not repeat the title.
Render: python tools/blog-pipeline/render_figs.py ${j.out}/figures . Fix every ISSUES line. Then open each PNG (desktop and .m.png) with the Read tool and look at it as a skeptical designer: overlaps, clipped text, empty areas, anything that reads as AI-generated. Fix and re-render (at most 3 rounds).
If a caption in article.md no longer matches its figure, return the corrected caption text; do not edit article.md yourself.`, { label: `figures:${j.slug}`, phase: 'Check', schema: ISSUES })

const factcheck = j => agent(`${ctx(j)}

STAGE: fact-check ${j.out}/article.md. Do not edit it.
1. Run python tools/blog-pipeline/gate.py ${j.brief} ${j.out}/article.md and record link failures.
2. For every external link: open it (curl -sL; WebFetch or a browser for 403) and check the page supports the exact sentence it is attached to, including scope (which product, which plan, which year), numbers, quotes and names. Products and prices must be current as of ${j.date}.
3. Every unlinked factual claim: find support or flag it.
4. Every company/product claim against the facts file (and the public sources it names). Credit for findings must match the facts file (who found what).
5. The news hook, if any: only what the parties confirmed.
Report each problem as an issue with evidence (URL + the sentence you found).`, { label: `factcheck:${j.slug}`, phase: 'Check', schema: ISSUES })

const review = j => agent(`${ctx(j)}

STAGE: expert review of ${j.out}/article.md. Do not edit it.
Take the role of a senior practitioner in this article's field who reads vendor blogs skeptically, plus a line editor who hunts AI-generated prose.
Judge: (1) does each H2 section give the reader something they can use, or is it generic filler a model would write for any company; (2) is the running example concrete, consistent across sections, and does the article practise what it preaches; (3) do company mentions follow the brief's placement mode exactly (none = zero; link = one plain sentence with a link; list = one fair entry plus a disclosure line), with no sales adjectives; (4) framing an expert would object to; (5) sentences that read as AI-written (list them, with a rewrite); (6) whether the article delivers everything its meta title promises (overlap with our live posts is allowed), and whether a useful internal link is missing; (7) information gain: open ${j.out}/serp.json and the #1 page, and check each information-gain item promised in plan.md is delivered and actually beats that page; a reader who already read the #1 page should learn something concrete here. Missing items are must-fix. (8) specificity: quote every sentence that would read the same in an article about any other product or topic, and every H2 with no concrete number, name, table, quote or command; each is must-fix (replace with a fact or cut).
Constraints your fixes must respect: H2s, metadata and slug fixed by the brief; word range of the brief; house style in WRITING_GUIDE section 7. Every addition needs a matching cut.`, { label: `review:${j.slug}`, phase: 'Check', schema: ISSUES })

const revise = (j, found, round) => agent(`${ctx(j)}

STAGE: revise ${j.out}/article.md (round ${round}). First copy it to ${j.out}/article.v${round}.md.
Issues from the checkers (JSON): ${JSON.stringify(found)}
Verify each must-fix and should-fix yourself before applying it (open the source, re-read the facts file); decline ones that are wrong and say why. Apply caption corrections from the figure stage. Keep the voice rules. Keep or restore these:
${GEO}
Then run python tools/blog-pipeline/gate.py ${j.brief} ${j.out}/article.md${j.reaudit ? '' : ' --strict'} (with links) until GATE PASS. If a figure label now disagrees with the text, edit the figure HTML (both <name>.html and <name>.m.html) and re-render with python tools/blog-pipeline/render_figs.py ${j.out}/figures.
Append to ${j.out}/changes.md: applied, declined (with reason). Return the final gate output's last 3 lines.`, { label: `revise${round}:${j.slug}`, phase: 'Revise' })

const AUDIT = {
  type: 'object',
  properties: {
    scores: { type: 'object', properties: {
      natural_voice: { type: 'number' }, citations: { type: 'number' }, accuracy: { type: 'number' },
      company_fit: { type: 'number' }, depth: { type: 'number' }, figures: { type: 'number' },
      information_gain: { type: 'number' }, intent_match: { type: 'number' }, skimmability: { type: 'number' }, title_ctr: { type: 'number' } },
      required: ['natural_voice', 'citations', 'accuracy', 'company_fit', 'depth', 'figures', 'information_gain', 'intent_match', 'skimmability', 'title_ctr'] },
    blockers: ISSUES.properties.issues,
    editor_notes: { type: 'string' },
  },
  required: ['scores', 'blockers', 'editor_notes'],
}

const audit = (j, n) => agent(`${ctx(j)}

STAGE: final audit. Fresh eyes, adversarial: assume the article is NOT ready and look for what would embarrass the company if published.
Read ${j.out}/article.md and look at every PNG in ${j.out}/figures/ with the Read tool. Spot-check at least 4 external links against their sentences. Run python tools/blog-pipeline/gate.py ${j.brief} ${j.out}/article.md.
Score 1-5 (5 = as good as a careful human expert's post): natural_voice, citations (relevant, primary, on the right claim), accuracy, company_fit (company mentions honest, useful, not forced; 5 when the brief says none and there are none), depth (each H2 earns its place), figures (look hand-made from real artifacts, legible, agree with text; the .m.png mobile versions legible on a phone and consistent with the desktop ones).
Then four scores against the current #1 result (read ${j.out}/serp.json and open the #1 URL): information_gain (what a reader of the #1 page learns here that it lacks; 3 = nothing material), intent_match (answers the dominant intent as directly as #1 does), skimmability (headings, tables and first sentences carry the answer for a reader who skims), title_ctr (would a searcher pick this title and description over #1's: specific promise, no filler). Score these strictly; the workflow sends the article back below 4 on information_gain or below 3.5 on the others (title_ctr goes to editor_notes: the brief fixes title and description).
Blockers = must-fix problems only (factual error, broken gate, overclaim, AI-looking figure, generic section). editor_notes: what a human editor should still do, under 120 words.
Before returning, write the same JSON you return to ${j.out}/audit-${n}.json (the run history; tools/blog-pipeline/audits.py summarises it).`, { label: `audit${n}:${j.slug}`, phase: 'Audit', schema: AUDIT, effort: 'high' })

// Independent check of the phone figures: the drawing agent's own look missed defects in 21 of 40 (2026-12-02).
const figqa = j => agent(`${ctx(j)}

STAGE: phone figure QA. In ${j.out}/figures/ each desktop <name>.png (1536x1024) has a phone version <name>.m.png (900x1200). Earlier phone versions often dropped a number so the arithmetic no longer added up, lost a unit ("a month"), repeated the title in the subtitle, overlapped labels, broke lines badly, or spliced two strings (a sed replacement containing "&" does that: edit HTML with Python or the Edit tool, never sed). Assume such defects exist.
For every .m.png open it AND its desktop .png with the Read tool, and read its caption in ${j.out}/article.md. Every number, label, name, unit and quote the point or any arithmetic depends on must be present and identical to the desktop and the article; nothing clipped, overlapping, off-canvas or garbled; no large empty area.
Fix defects in the phone version only (in <name>.m.html, or in the generator script if the figures are generated, keeping the desktop output byte-identical), re-render with python tools/blog-pipeline/render_figs.py ${j.out}/figures and re-open each fixed PNG. Report desktop-vs-article disagreements without fixing them.`,
  { label: `figqa:${j.slug}`, phase: 'Figure QA', schema: ISSUES })

// Links INTO the new article from live posts; site.py preview/pr apply backlinks.json in the same change.
const backlinks = j => agent(`${ctx(j)}

STAGE: backlinks. New posts get no inbound links unless we add them, and orphan pages rank poorly.
Read ${j.out}/article.md. List the live posts with python tools/blog-pipeline/site.py posts and read candidates with python tools/blog-pipeline/site.py show <slug> (the published text). Pick the 2-3 whose readers would most want this article (closest topic first; prefer posts that link to few posts in this cluster). Skip ${j.slug} itself.
In each, choose ONE existing body sentence (not a heading, frontmatter, table, caption, or a sentence that already has a link) where a link to the new post (the site's blog path + ${j.slug}/, e.g. /blog/${j.slug}/) helps the reader. Prefer turning an existing phrase into the anchor; otherwise add at most one short clause in the post's own voice. The anchor describes the new article (close to its keyword), never "here" or "this post". No em dashes, no banned words from docs/blog/WRITING_GUIDE.md section 7.
Write ${j.out}/backlinks.json: [{"post": "<slug>", "old": "<exact text from that post, unique in it, a full sentence>", "new": "<the same text with the link>"}].
Then run python tools/blog-pipeline/site.py links ${j.out} and fix until every backlink applies. Return the 2-3 new sentences.`, { label: `backlinks:${j.slug}`, phase: 'Backlinks', effort: 'low' })

// After the checks: revise round 1 (skipped for re-audits), then audit/revise rounds, then a final polish.
// Trending lane (timely keyword): one revise round from the checks, one audit; a second revise + audit only for must-fix items.
const finish = async (j, found) => {
  if (found) await revise(j, found, 1)
  const FIXED = ['title_ctr', 'company_fit']  // brief-fixed metadata / capped mentions: editor notes, not send-backs
  const last = j.lane === 'trending' ? 2 : 3
  const gaps = sc => Object.entries(sc).filter(([k, v]) => !FIXED.includes(k) && v < (k === 'information_gain' ? 4 : 3.5))
  const withGaps = a => a && { ...a, blockers: [...a.blockers, ...gaps(a.scores).map(([k, v]) => ({ severity: 'must-fix',
    location: 'whole article', problem: `audit score ${k}=${v} is below the bar`, fix: `raise ${k}: see editor_notes and the SERP #1 comparison` }))] }
  let a = withGaps(await audit(j, 1))
  const history = []
  for (let round = 2; a && round <= last; round++) {
    const must = a.blockers.filter(b => b.severity === 'must-fix')
    if ((round === 3 || j.lane === 'trending') && !must.length) break   // round 2 takes all blockers, round 3 only must-fix
    if (!a.blockers.length) break
    log(`${j.slug}: ${a.blockers.length} blockers (${must.length} must-fix), revise round ${round}`)
    await revise(j, round === 2 ? a.blockers : must, round)
    history.push(a.scores)
    a = withGaps(await audit(j, round))
  }
  if (a && a.blockers.length) {   // leftover should-fix items: apply once, gate-checked
    log(`${j.slug}: final polish of ${a.blockers.length} leftover items`)
    await revise(j, a.blockers, 'final')
  }
  const figs = await figqa(j)
  await backlinks(j)
  return { slug: j.slug, out: j.out, audit: a, earlier_scores: history, figure_qa: figs && figs.summary }
}

// Guard: two sessions once drafted the same five slugs into the same folders. Claim each folder with a
// lock file; skip a job whose folder is locked by a run under 3 hours old, or (fresh jobs) already has
// article.md unless the job sets force: true.
// Timeliness: keywords move (a model launch took "claude sonnet vs opus" from KD 3 to KD 12 in two days), so
// every plan and every drafting job first rechecks the brief's keyword; HOLD stops the job (force: true overrides).
const LOCK = '.seo-article.lock'
const claim = await agent(`Work in ${WHERE}. Do only this, for each job below in order:
1. If <out>/${LOCK} exists and its modification time is less than 3 hours ago: status "locked", detail = the file's contents.
2. Else if check_article is true and <out>/article.md exists: status "has-article".
2b. Else if needs_plan is true and <out>/plan.md does not exist: status "no-plan".
3. Else: create <out>/ if needed, write <out>/${LOCK} with one line "<current ISO time> seo-article <slugs of this run>", status "ok".
4. For each job with status "ok": if recheck is true, run python tools/blog-pipeline/keywords.py recheck <brief> --out <out>/recheck.json and return verdict = the word after RECHECK (PASS, HOLD or SKIP; ERROR if it crashed), lane = the lane it printed, reasons = the "- " lines it printed. If recheck is false, verdict "NOT-RUN" and lane = the brief's 'Lane:' value (trending or evergreen; evergreen if absent).
Jobs: ${JSON.stringify(jobs.map(j => ({ slug: j.slug, out: j.out, brief: j.brief, check_article: !j.reaudit && !j.force, needs_plan: !!j.approved && !j.reaudit, recheck: !j.reaudit && !j.force && !FORCE })))}
Run slugs: ${jobs.map(j => j.slug).join(', ')}. Return one entry per job.`, {
  label: 'guard', phase: 'Guard', effort: 'low', schema: { type: 'object', required: ['jobs'], properties: { jobs: { type: 'array', items: {
    type: 'object', required: ['slug', 'status'], properties: { slug: { type: 'string' }, status: { enum: ['ok', 'locked', 'has-article', 'no-plan'] }, detail: { type: 'string' },
      verdict: { enum: ['PASS', 'HOLD', 'SKIP', 'ERROR', 'NOT-RUN'] }, lane: { enum: ['trending', 'evergreen'] }, reasons: { type: 'array', items: { type: 'string' } } } } } } } })
const byslug = Object.fromEntries(claim.jobs.map(c => [c.slug, c]))
const claimed = jobs.filter(j => byslug[j.slug] && byslug[j.slug].status === 'ok')
const skipped = claim.jobs.filter(c => c.status !== 'ok')
for (const s of skipped) log(`${s.slug}: skipped (${s.status}${s.detail ? `: ${s.detail}` : ''}); pass force: true to overwrite an existing article.md`)
const held = claim.jobs.filter(c => c.status === 'ok' && c.verdict === 'HOLD')
for (const h of held) log(`${h.slug}: HOLD (keyword recheck): ${(h.reasons || []).join('; ')}. Job stopped; release it later with keywords.py held, or pass force: true`)
const run = claimed.filter(j => byslug[j.slug].verdict !== 'HOLD').map(j => ({ ...j, lane: j.lane || byslug[j.slug].lane || 'evergreen' }))
for (const j of run.filter(j => j.lane === 'trending')) log(`${j.slug}: trending lane: plan to the bottom of the word range, one revise round`)
const unlock = () => claimed.length && agent(`Work in ${WHERE}. Delete these files if they exist, nothing else: ${claimed.map(j => `${j.out}/${LOCK}`).join(' ')}`,
  { label: 'unlock', effort: 'low' })
if (!run.length) { await unlock(); return { articles: [], skipped, held } }

// Jobs with reaudit: true already have article.md + figures/ in `out` (e.g. older drafts): audit loop only.
// Editor gate (2026-12-21): fresh jobs stop after the plan; approved jobs draft from the approved plan.md.
const toPlan = run.filter(j => !j.reaudit && !j.approved), fresh = run.filter(j => !j.reaudit && j.approved)
const again = run.filter(j => j.reaudit)
const [plans, results] = await parallel([
  () => pipeline(toPlan, j => research(j), (_, j) => plan(j).then(r => ({ slug: j.slug, out: j.out, plan_review: r }))),
  async () => (await parallel([
  () => pipeline(fresh,
    j => draft(j),
    (_, j) => parallel([() => figures(j), () => factcheck(j), () => review(j)]),
    (checks, j) => finish(j, checks.flatMap((c, i) => !c ? [] :
      c.issues.filter(x => x.severity !== 'nice').map(x => ({ ...x, from: ['figures', 'factcheck', 'review'][i] }))))),
  () => pipeline(again, j => finish(j, null)),
  ])).flat(),
])

const done = results.filter(Boolean), planned = plans.filter(Boolean)
await unlock()
if (planned.length) log(`plans ready for the editor: ${planned.map(p => `${p.out}/plan-review.md`).join(', ')}; rerun those jobs with approved: true`)
if (!done.length) return { articles: done, plans: planned, skipped, held }
// one build for all articles (they share the preview worktree)
const preview = await agent(`Work in ${WHERE}. Run: python tools/blog-pipeline/site.py preview ${done.map(r => r.out).join(' ')}
It can take up to 10 minutes (use a 600000 ms timeout). Do nothing else. Return its output, or the error.`,
  { label: 'preview', phase: 'Preview', effort: 'low' })
return { articles: done, plans: planned, skipped, held, preview }
