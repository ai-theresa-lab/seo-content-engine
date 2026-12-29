# Contributing

Issues and pull requests are welcome.

- Keep it small: stdlib + PyYAML in the tools, plain JavaScript in the workflows, no frameworks.
- Nothing site-specific in code or prompts: company names, domains, paths and thresholds belong in `site.yaml`
  (add a key with a default in `tools/blog-pipeline/config.py` and document it in `config/site.example.yaml`).
- A new publishing target is a new adapter (`docs/ADAPTERS.md`), not a branch in `site.py`.
- Run `python tests/smoke.py` (offline) before a PR; add one check when you add a tool or rule.
- Never commit keys, tokens, `.env` files or service-account emails.
- Workflow changes: say in the PR what a run costs before and after (agents, tokens, Ahrefs units) if it changes.
