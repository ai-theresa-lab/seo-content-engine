# Facts file: Acme Inspect (fictional example)

Acme Inspect is a made-up company used to show the format. Every pipeline agent may make only the claims
below about the company and its products. If a claim is not here, leave it out. Keep this file short,
factual and dated; link the public page that backs each claim.

## Products

**Acme Vision** (`https://acme-inspect.example/vision/`)
- Camera-based inspection software for surface defects (scratches, dents, discoloration) on production lines.
- Runs on the customer's own line PC; images stay on site.
- Trained per product from about 200 labelled images (product page, checked 2027-01-04).
- Pricing: per line, annual; 30-day pilot (`/pricing/`, checked 2027-01-04).

**Never claim** Acme Vision measures dimensions, inspects X-ray or ultrasound images, integrates with a
specific MES unless the integrations page lists it, or has an accuracy number (none is published). No
superlatives ("best", "most accurate").

## Who it is not for

High-volume electronics lines that already run automated optical inspection from the equipment vendor;
labs inspecting single parts by microscope.

## Approved real cases (checkable)

1. **Bracket line pilot** (public case study `/case-studies/bracket-line/`): a metal-stamping plant ran a
   30-day pilot on one line. Use only the numbers on that page.

Anything else is illustrative and must be labelled as such ("an illustrative example").

## Live posts

The list comes from the site checkout (`python tools/blog-pipeline/site.py posts`). Link only to slugs that
exist, as `/blog/<slug>/`. Product pages: `/vision/`, `/pricing/`, `/case-studies/`.
