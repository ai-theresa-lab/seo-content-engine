export const meta = {
  name: 'seo-select',
  description: 'Pick next keywords a low-authority site can rank for (Ahrefs) and draft briefs; never writes articles',
  whenToUse: "Weekly keyword selection (docs/PROCESS.md). args: {run: 'work/<date>-select', light?: false, budget?, root?}. Monday: full run (budget cap 15000); Thursday: light: true (cap 6000). The check stops once it has enough picks for the days ahead plus a 3-draft reserve. Writes <run>/SELECTION.md and draft briefs in <run>/briefs/ for the editor; approved briefs go to seo-article.",
  phases: [
    { title: 'Pool', detail: 'seeds, peers, trends, GSC striking distance; hard + one-liner filters' },
    { title: 'Fit', detail: 'score business fit 0-3 from the config' },
    { title: 'Check', detail: 'SERP weak slots, crowd, churn, score, lane, cannibalization' },
    { title: 'Briefs' },
  ],
}

const R = (args && args.root) || ''
const WHERE = R ? R : 'the current directory (the blog workspace root)'
const RUN = args.run
const LIGHT = !!args.light  // mid-week run: fewer rows per source, no auto peers, at most light.serp_checks SERP checks
const BUDGET = args.budget || (LIGHT ? 6000 : 15000)  // Ahrefs API units for the whole run
const base = `Work in ${WHERE}. Use a 600000 ms timeout for long commands. Write only under ${RUN}/.`
const UNITS = { type: 'object', required: ['units', 'output'], properties: { units: { type: 'number' }, output: { type: 'string' } } }

const pool = await agent(`${base}
Run: python tools/blog-pipeline/keywords.py pool ${RUN} --budget ${Math.round(BUDGET * 0.5)}${LIGHT ? ' --light' : ''}
Do nothing else. Return units = the number after "Ahrefs units used:", output = its last 5 lines.`,
  { label: 'pool', phase: 'Pool', schema: UNITS, effort: 'low' })
if (!pool) return { error: 'pool step failed' }
log(`pool: ${pool.output.split('\n')[0]} (${pool.units} units)`)

const fit = await agent(`${base}
Score business fit for keyword candidates. Run python tools/blog-pipeline/config.py (company description) and read keywords.business in blog-config/site.yaml (the fit tiers), the house rules file the summary names (paused topics score 0), and ${RUN}/pool.json (candidates).
For every candidate keyword give fit 0-3 per the tiers: 3 = the company's own service, 2 = a buying decision its customers make, 1 = adjacent topic its readers follow, 0 = unrelated, consumer, jobs, stock tickers, or a paused topic. Judge the searcher's intent, not shared words.
Write ${RUN}/fit.json as {"<keyword exactly as in pool.json>": {"fit": n, "why": "<6-12 words>"}} for all candidates. Return how many got each score.`,
  { label: 'fit', phase: 'Fit' })

const check = await agent(`${base}
Run: python tools/blog-pipeline/keywords.py check ${RUN} --budget ${Math.max(0, BUDGET - pool.units)}
Do nothing else. Return units = the number after "Ahrefs units used:", output = all it printed, briefs = the paths of the .txt files now in ${RUN}/briefs/.`,
  { label: 'check', phase: 'Check', effort: 'low', schema: { ...UNITS, properties: { ...UNITS.properties, briefs: { type: 'array', items: { type: 'string' } } } } })
if (!check) return { error: 'check step failed', pool }

const brief = path => agent(`${base}
Complete the draft brief ${path}. Read ${RUN}/SELECTION.md (its row for this keyword), the config summary (python tools/blog-pipeline/config.py), the house rules file it names, and one live post's brief-like structure if useful (python tools/blog-pipeline/site.py posts / show).
Search the keyword yourself and skim the top 3 organic results: their intent, H2s, length.
Replace every <...> placeholder: Why We Win (one line: a concrete thing the top 3 lack, e.g. a current comparison table, real public data, a runnable example; if you cannot name one, write "NONE" and say so in your return value), Meta Title (contains the primary keyword, <= 60 chars, no year), Meta Description (120-160 chars, contains the primary keyword), Word Count (a range around the top-3 median; for Lane: trending keep it tight, e.g. 1,400-2,000), and 6-9 H2 lines that answer the dominant intent in reader order (first H2 = the short answer).
Keep Primary Keywords, Lane and the Selected ... lines as they are; if Secondary Keywords is a placeholder, fill 2-5 variants from the SERP or Ahrefs data. Remove any year from the meta title, description, H2s and slug. Set the company placement line (already present, default none): none unless the house rules or the topic clearly call for link (one helpful link to a related live post) or list (the company is in the same category as list entries).
Edit only ${path}. Return one line: keyword, title, word range, placement, and the Why We Win line.`,
  { label: `brief:${path.split(/[\\/]/).pop()}`, phase: 'Briefs', effort: 'medium' })

const briefs = (await parallel((check.briefs || []).map(p => () => brief(p)))).filter(Boolean)
const units = pool.units + check.units
log(`Ahrefs units used: ${units} of ${BUDGET}`)
return { selection: `${RUN}/SELECTION.md`, briefs, fit, units, check: check.output.split('\n').slice(-3).join('\n'),
  next: 'Editor: read SELECTION.md and the briefs, edit or drop, then run seo-article with the approved briefs.' }
