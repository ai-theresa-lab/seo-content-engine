export const meta = {
  name: 'seo-blind-compare',
  description: 'Blind A/B judge of two versions of the same blog article (X vs Y) per slug',
  phases: [{ title: 'Judge' }],
}
// args: {dir, slugs:[...], root?}; each <dir>/<slug>/X and /Y holds article.md + figures/*.png
const S = {
  type: 'object',
  properties: {
    X: { type: 'object' }, Y: { type: 'object' },
    preferred: { enum: ['X', 'Y', 'tie'] }, margin: { enum: ['small', 'clear', 'large'] },
    weaker_gaps: { type: 'array', items: { type: 'string' } },
    stronger_gaps: { type: 'array', items: { type: 'string' } },
  },
  required: ['X', 'Y', 'preferred', 'margin', 'weaker_gaps', 'stronger_gaps'],
}
const WHERE = (args && args.root) || 'the current directory (the blog workspace root)'
return await parallel(args.slugs.map(s => () => agent(
  `Work in ${WHERE}. Two versions of the same SEO article for the company blog in blog-config/site.yaml (python tools/blog-pipeline/config.py says who the company is) are in ${args.dir}/${s}/X and ${args.dir}/${s}/Y (article.md + figures/*.png). Open nothing else under work/, and do not look up which one is published.
You are a demanding editor and domain expert. Read both fully and view every PNG with the Read tool. Spot-check 3 external links in each against the sentences they support (curl -sL or WebFetch).
Score each version 1-5 on: natural_voice (reads like a careful human, no AI tics), citations (relevant, primary, on the right claim), accuracy, company_fit (company mentions honest, useful, not forced), depth (concrete running example, every section earns its place), figures (look hand-made from real artifacts, legible, agree with text). Put scores in X and Y as {natural_voice,...,figures, one_line}.
Then say which you would publish, by how much, and list concrete gaps of each (quote the passage).`,
  { label: `judge:${s}`, phase: 'Judge', schema: S, effort: 'high' })))
