# Traffic dashboard

A one-page local dashboard that shows how the blog's search traffic changed over the last 7 or 28 days,
compared with the period just before. Each time it is opened it reads Google Search Console (clicks,
impressions, average position, pages gaining and losing clicks, top searches) and, if `ga4.property` is set,
GA4 (visits, visits from search). Results are cached for 10 minutes.

```sh
python dashboard/serve.py            # then open http://127.0.0.1:8788
python dashboard/serve.py --port 9000
```

- **No extra setup.** It uses the same config and Google access as the rest of the pipeline: `gsc.property`
  and `gsc.auth` from site.yaml (see `tools/blog-pipeline/gsc.py`), `ga4.property` (see `digest.py`),
  `site.blog_path` to count only blog pages, and `digest.lang` (`en` or `zh`) for the labels.
- **No password.** The server listens on 127.0.0.1 only, so only the person running it can open it, with
  their own Google access. Do not expose the port to a network.
- Search Console data arrives 2-3 days late, so the search window ends 3 days ago; GA4 ends yesterday.
- Average position is impression-weighted; a lower number is better, so the arrow treats a drop as good.
