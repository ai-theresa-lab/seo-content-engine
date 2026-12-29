export const meta = {
  name: 'seo-refresh',
  description: 'Refresh a live post: GSC + SERP plan for the editor, then revised draft, fact check, gate, local preview (never publishes)',
  whenToUse: "Deep refresh of live posts picked from gsc.py refresh. args: {jobs:[{slug, out, notes?, approved?}], root?}. Fresh jobs stop after <out>/plan.md for the editor; rerun with approved: true to write the refresh. Publish with seo-publish only on the editor's OK (it sets the modified date).",
  phases: [{ title: 'Plan', detail: 'GSC queries, SERP, outline -> plan.md + brief.txt' }, { title: 'Draft' }, { title: 'Check', detail: 'independent fact check' },
    { title: 'Finish', detail: 'fixes + gate' }, { title: 'Preview', detail: 'local build + server' }],
}

// A refresh dir looks like a seo-article dir (brief.txt, article.md, figures/, backlinks.json; dir name = slug), so
// gate.py, site.py preview and seo-publish work unchanged. brief.txt carries "Lane: refresh": seo-publish skips the
// keyword hold, and the adapter keeps the published date and sets the modified date on the merge day.
const R = (args && args.root) || ''
const WHERE = R ? R : 'the current directory (the blog workspace root)'
const jobs = Array.isArray(args) ? args : (args.jobs || [args])

const ctx = j => `You are one stage of a blog refresh pipeline. Work in ${WHERE}. Live post to refresh: ${j.slug}. Your folder: ${j.out}/ (write only there).
First run python tools/blog-pipeline/config.py: it names the company, the site, the facts file (the only company/product claims allowed), the house rules and the figure path. Read the facts file, docs/blog/WRITING_GUIDE.md and the house rules file before acting. The live text: python tools/blog-pipeline/site.py show ${j.slug}.
Never commit, push, publish or edit anything under repos/ or worktrees/ (read only). No Artifact, Slack, Docs or other sharing tools.
${j.notes ? `Editor notes (binding): ${j.notes}` : ''}`

const plan = j => agent(`${ctx(j)}
Write the refresh plan for the editor.
1. Data: python tools/blog-pipeline/gsc.py page ${j.slug} --serp (queries now vs 28 days before, other posts shown for the same queries, weak slots in the SERP of the top query). If work/*-gsc/refresh.md files exist, read the newest one's section for this post.
2. Diagnose: queries at positions 5-30 with >= 30 impressions in 28 days (skip long prompt-like queries over ~10 words). A query is NOT answered well when any holds, and each planned change names its query and which one: (a) not covered: no section addresses its entity or question; (b) thin: mentioned in passing, no specifics (numbers, comparison, steps); (c) buried: the answer is not in the first 2-3 sentences under a heading worded the way searchers word it; (d) behind rivals: the query's top-3 pages cover points we lack; (e) title gap: the query is a main traffic source but title/meta do not carry its wording. Also: the order/wording searchers use; cannibalization with the posts listed under "also shown" (decide which post owns which intent); facts likely stale since the published date.
3. Write ${j.out}/plan.md (under 350 words): data line, Why (3-5 bullets with numbers), Division of work (only if cannibalization), Changes (numbered; add, do not cut; URL unchanged; new H2s with ~word counts; title/seoTitle/seoDescription before -> after, title <= 60 chars, no year), fact pass, internal links into the post (which live posts, one sentence each), Measure (target query and position).
4. Write ${j.out}/brief.txt for the gate, from the plan:
Primary Keyword: <top query>
Secondary Keywords: <comma list>
Meta Title: <new seoTitle>
Meta Description: <new seoDescription, 120-160 chars>
H1: <new title>
Slug: ${j.slug}
Lane: refresh
Word Count: <live words>-<live words + 1,500>
<placement line as the house rules name it, set to what the live post does now>
H2: <one line per H2 of the refreshed post, in order: every live H2 plus the new ones; leave out a final Conclusion>
Return the content of plan.md.`, { label: `plan:${j.slug}`, phase: 'Plan' })

const draft = j => agent(`${ctx(j)}
The editor approved ${j.out}/plan.md and ${j.out}/brief.txt. Write the refreshed post to ${j.out}/article.md: the full markdown file with frontmatter.
- Start from the live text; keep every section, figure and the slug, publishedAt and author. Apply each numbered change in the plan exactly.
- New sections: research current primary sources (vendor docs, official pages, reputable press) with WebSearch/WebFetch; every claim gets an inline link. Fact pass: check product names, prices, features and links of the existing text against current sources; fix what is wrong and keep a list.
- Company claims only from the facts file; company mentions within the house rules cap.
- Figures: copy every image the post references from the site checkout's image folder for ${j.slug} (config.py prints the image path; the site repo is under repos/) into ${j.out}/figures/ with the same names, including any .m.png versions.
- Internal links into the post: write ${j.out}/backlinks.json [{"post": "<live slug>", "old": "<exact full sentence, unique in that post>", "new": "<same sentence plus one natural sentence linking ${j.slug}>"}] for the posts the plan names (read them with site.py show). If a post already links ${j.slug}, change that link's anchor instead of adding a second link.
- Write ${j.out}/changes.md: every change, title/meta before -> after, facts corrected with source URLs, word count before/after.
Then run python tools/blog-pipeline/gate.py ${j.out}/brief.txt ${j.out}/article.md --no-links and fix until no FAIL. Return the final metrics line and the facts you corrected.`, { label: `draft:${j.slug}`, phase: 'Draft' })

const ISSUES = { type: 'object', required: ['issues'], properties: { issues: { type: 'array', items: { type: 'object',
  required: ['location', 'problem', 'fix'], properties: { location: { type: 'string' }, problem: { type: 'string' }, fix: { type: 'string' }, evidence: { type: 'string' } } } } } }

const check = j => agent(`${ctx(j)}
Independently fact-check ${j.out}/article.md against its sources. Compare it with the live text (site.py show ${j.slug}) and read ${j.out}/changes.md to find what is new or changed; check all of that and spot-check 5 kept claims. Open each cited page (WebFetch, or a browser if blocked); flag claims the source does not support, stale facts, dead links, company claims beyond the facts file, and plan items in ${j.out}/plan.md that were not done. Report only real problems with evidence.`, { label: `check:${j.slug}`, phase: 'Check', schema: ISSUES })

const finish = (j, issues) => agent(`${ctx(j)}
Fact-check findings for ${j.out}/article.md:
${JSON.stringify(issues)}
Verify each against its source; apply the correct ones to article.md (and changes.md), ignore the wrong ones. Then run python tools/blog-pipeline/gate.py ${j.out}/brief.txt ${j.out}/article.md (with links) until GATE PASS; if a link is blocked to bots, open it by hand before keeping it.
Return: final metrics line, findings applied, findings declined with reasons, any remaining WARN lines.`, { label: `finish:${j.slug}`, phase: 'Finish' })

const fresh = jobs.filter(j => !j.approved), approved = jobs.filter(j => j.approved)
const [plans, done] = await parallel([
  () => pipeline(fresh, j => plan(j).then(p => ({ slug: j.slug, out: j.out, plan: p }))),
  () => pipeline(approved, j => draft(j), (_, j) => check(j), (c, j) => finish(j, c ? c.issues : [])
    .then(r => ({ slug: j.slug, out: j.out, result: r }))),
])
const planned = plans.filter(Boolean), written = done.filter(Boolean)
if (planned.length) log(`plans ready for the editor: ${planned.map(p => `${p.out}/plan.md`).join(', ')}; rerun with approved: true`)
if (!written.length) return { plans: planned, refreshed: [] }
const preview = await agent(`Work in ${WHERE}. Run: python tools/blog-pipeline/site.py preview ${written.map(r => r.out).join(' ')}
It can take up to 10 minutes (use a 600000 ms timeout). Do nothing else. Return its output, or the error.`,
  { label: 'preview', phase: 'Preview', effort: 'low' })
return { plans: planned, refreshed: written, preview }
