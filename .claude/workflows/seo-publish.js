export const meta = {
  name: 'seo-publish',
  description: 'Publish user-approved pipeline articles: keyword recheck, PR, review-bot fix loop, squash merge, live check',
  whenToUse: "Run ONLY after the user's explicit OK to publish those articles. args: {dirs: ['work/<date>-<topic>/<slug>', ...], root?, force?}",
  phases: [{ title: 'PR', detail: 'keyword recheck, then the PR' }, { title: 'Land', detail: 'review, fixes, merge, live check' }],
}

// Each dir is a seo-article output folder (brief.txt, article.md, figures/; dir name = slug). The publishing
// adapter in blog-config/site.yaml decides what a PR and a merge are; tools/blog-pipeline/site.py runs it.
const R = (args && args.root) || ''  // workspace root; default: the directory Claude Code was started in
const WHERE = R ? R : 'the current directory (the blog workspace root)'
const dirs = Array.isArray(args) ? args : args.dirs
const FORCE = !Array.isArray(args) && !!args.force
const slugOf = d => d.replace(/[\/]+$/, '').split(/[\/]/).pop()
const RESULT = {
  type: 'object',
  properties: { pr: { type: 'string' }, worktree: { type: 'string' },
    status: { enum: ['live', 'findings', 'pending', 'declined', 'fixed', 'held', 'error'] }, detail: { type: 'string' } },
  required: ['status', 'detail'],
}
const base = `Work in ${WHERE}. Use a 600000 ms timeout for long commands. Never touch other PRs, branches or articles.`

// Preflight: a keyword that got harder since selection (KD over the limit, weak slot gone) is held, not published.
const openPr = d => agent(`${base}
The user approved publishing ${d}.
${FORCE ? '' : `1. If ${d}/brief.txt has a line "Lane: refresh", skip to step 2 (a refresh of a live post is not held).
   Otherwise run: python tools/blog-pipeline/keywords.py recheck ${d}/brief.txt --out ${d}/recheck.json
   If it prints "RECHECK HOLD" (exit code 4): stop here, do NOT open a PR; return status "held" with detail = the "- " reason lines.
2. `}Run: python tools/blog-pipeline/site.py pr ${d}
Do nothing else. Return pr = the PR URL it printed, worktree = the path after "worktree file:", status "pending"; or status "error" with the output.`,
  { label: `pr:${slugOf(d)}`, phase: 'PR', schema: RESULT, effort: 'low' })

const land = (pr, d, ack) => agent(`${base}
Run: python tools/blog-pipeline/site.py land ${pr.split("/").pop()}${ack ? ' --ack' : ''}
Exit 3 means still waiting: run the same command again, up to 8 times. Do nothing else.
Return status "live" (exit 0), "findings" (exit 2; detail = the findings it printed, verbatim), "pending" (still exit 3 after 8 runs) or "error" (detail = output).`,
  { label: `land:${slugOf(d)}`, phase: 'Land', schema: RESULT, effort: 'low' })

const fix = (pr, d, wt, findings) => agent(`${base}
The review bot reviewed PR ${pr} (article ${slugOf(d)}) and left these findings:
${findings}
Run python tools/blog-pipeline/config.py, then read the facts file it names and docs/blog/WRITING_GUIDE.md. For each finding, verify it yourself against the cited source or the facts file (open the page; WebFetch or a browser if curl is blocked). Apply only the correct ones.
Edit ${wt} (the PR's copy) and make the same change in ${d}/article.md (leave its date field alone). Keep the voice rules. Then run python tools/blog-pipeline/gate.py ${d}/brief.txt ${d}/article.md until GATE PASS.
If you changed anything: in the PR worktree (the git checkout containing ${wt}) run the site build, git commit (message "Address review", plus the adapter.commit_trailer line from blog-config/site.yaml as the last line if it is set), git push. Reply to each inline review comment with what you did or why you declined (gh api repos/{owner}/{repo}/pulls/<n>/comments/<id>/replies -f body=...). If you pushed, ask for a new review the way the bot expects (for Codex: comment "@codex review" on the PR).
Return status "fixed" if you pushed a commit, or "declined" if every finding was wrong (detail = reasons).`,
  { label: `fix:${slugOf(d)}`, phase: 'Land', schema: RESULT })

const results = await pipeline(dirs,
  d => openPr(d),
  async (r, d) => {
    if (r && r.status === 'held') log(`${slugOf(d)}: HOLD, not published: ${r.detail}`)
    if (!r || r.status !== 'pending' || !r.pr) return { slug: slugOf(d), ...r }
    let ack = false, out
    for (let round = 1; round <= 3; round++) {
      out = await land(r.pr, d, ack)
      if (!out || out.status !== 'findings') break
      if (round === 3) break
      log(`${slugOf(d)}: review findings, round ${round} fix`)
      const f = await fix(r.pr, d, r.worktree, out.detail)
      if (!f) break
      ack = f.status === 'declined'
    }
    return { slug: slugOf(d), pr: r.pr, ...out }
  })

return results.filter(Boolean)
