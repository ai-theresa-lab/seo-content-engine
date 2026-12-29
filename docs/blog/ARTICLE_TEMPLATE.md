# Article template

The plan file the plan stage writes, and the article skeleton the draft stage fills. Rules behind each part:
`WRITING_GUIDE.md`.

## 1. Plan file (`<out>/plan.md`), written before drafting

```markdown
# Plan: "<meta title>"
Status: plan only, awaiting editor approval. Byline <name>. Drafting date <YYYY-MM-DD>.

## Fixed by the brief
- Slug, meta title/description, word range, lane (trending | evergreen)
- H2s in order (note typo fixes)

## Reader and angle
Reader: <who, what decision they face>.
Angle: <the one claim the current top 3 do not make>.

## Information gain (vs serp.json top 3)
- <item> -> lands in <H2>

## Running example (real, public, checkable)
- What happened, how it was found (who/what found it), the fix, the lesson. Source links.
- Used in: H2s ... (aim for 4-6 sections) and Figure 2.

## Section plan
| H2 | Words | Evidence it carries ([V] only) | Leave out |

## Company placement (per the brief's placement line)
## Cannibalization (site.py overlap; live posts at 15+ and how this angle differs)
## Figures (file name, title, lede, exact content from real artifacts)
## Open items for the editor
```

## 2. Article skeleton

```markdown
<frontmatter from the site's frontmatter_template (python tools/blog-pipeline/config.py)>

<Sentence 1 answers the keyword directly. Sentences 2-3: the range of tools or approaches. Optional
verified number.>

<When it helps and when it does not, in 2-3 sentences.>

![Figure 1. <Full-sentence takeaway.>](<image path for the slug>/<figure-1>.png)

## <H2 1, exactly as in the brief>
<Definition sentence with the keyword. The distinction that matters most. Introduce the running example.>

## <H2 2 ... H2 n, exactly as in the brief>
<Each section: claim -> running example or doc-backed named example -> what the reader does.
Numbered H3s for procedures; one decision table where a comparison helps; <= ~400 words.>

## Conclusion
<Paragraph 1: method-level summary with the keyword.>

<Paragraph 2: the decision rule, general, not the example's outcome.>
```

## 3. Figures

Each figure is an HTML file in `<out>/figures/`, copied from `tools/blog-pipeline/fig-base.html` (1536x1024,
text >= 25px) plus a phone version from `fig-base.m.html` (900x1200, text >= 34px).
`python tools/blog-pipeline/render_figs.py <out>/figures` renders them to PNG, inserts the brand mark and label
from `site.yaml`, and flags small or clipped text.
