"""Style lint for blog drafts (docs/blog/WRITING_GUIDE.md section 7), calibrated on human-edited posts.

Usage: python tools/blog-lint/blog_style_lint.py path/to/post.md [more.md ...]
Prints metrics and flags; exit code 1 if any hard rule is broken. company_mentions counts the words in
site.yaml company.mention_terms (0 without a config).
"""
import re
import statistics
import sys
from pathlib import Path


def mention_terms():
    sys.path.insert(0, str(Path(__file__).absolute().parents[1] / "blog-pipeline"))
    try:
        import config
        return config.load()["company"]["mention_terms"]
    except (ImportError, SystemExit):
        return []


TERMS = mention_terms()

SPLIT = r"(?<=[.!?])\s+|(?<=[.!?][\"”])\s+"

BANNED = (r"crucial|leverag\w*|robust|seamless\w*|delve\w*|landscape|unlock\w*|empower\w*|streamlin\w*|"
          r"pivotal|navigat\w*|realm|elevat\w*|comprehensive|holistic|furthermore|moreover|"
          r"game.?chang\w*|cutting.?edge|in today's|it's important to note|it is important to note")
# Proper nouns that collide with banned words (company and product names), matched case-sensitively.
PROPER_NOUNS = set()  # e.g. {"Elevate"} if a company name collides
# Filler that fits any product (2026-12-21): warn, the reviewer replaces it with a fact or cuts it.
VAGUE = (r"whether you're|ever.?evolving|harness\w* the power|the power of|plays? an? (?:key|vital|critical|central) role|"
         r"a wide (?:range|array|variety) of|drive (?:growth|efficiency|value|innovation)|boost productivity|"
         r"at the end of the day|in the world of|take \w+ to the next level|unlock value|transform(?:s|ing)? the way")
SUMMARY_OPENERS = r"^(This means|In short|In summary|Ultimately|Overall|The takeaway)"


def body_of(text: str) -> str:
    parts = text.split("---", 2)
    return parts[2] if text.startswith("---") and len(parts) == 3 else text


def lint(path: str) -> bool:
    body = body_of(open(path, encoding="utf-8").read())
    ok = True
    flags = []
    no_code = re.sub(r"`[^`]*`", "", body)
    words = len(re.findall(r"[A-Za-z0-9'’-]+", re.sub(r"\]\([^)]*\)", "]", body)))
    plain = re.sub(r"\]\([^)]*\)", "]", body)  # drop link URLs so they do not count as words
    prose = [p.strip() for p in plain.split("\n\n") if p.strip()
             and not p.strip().startswith(("#", "|", "-", "*", "!", "```"))
             and not re.match(r"\d+\.", p.strip())]
    sentences = [s for s in re.split(SPLIT, " ".join(prose)) if s.strip()]
    sent_len = [len(s.split()) for s in sentences]
    para_sents = [len([s for s in re.split(SPLIT, p) if s.strip()]) for p in prose]
    m = {
        "words": words,
        "percent": len(re.findall(r"\d[\d,.]*\s?%", no_code)),
        "bullets": len(re.findall(r"^\s*[-*] ", body, re.M)),
        "bold": len(re.findall(r"\*\*[^*]+\*\*", body)),
        "em_dash": body.count("—"),
        "code_blocks": body.count("```") // 2,
        "ext_links": len(re.findall(r"\]\((https?://[^)]+)\)", body)),
        "int_links": len(re.findall(r"\]\((/[^)]+)\)", body)),
        "images": len(re.findall(r"!\[", body)),
        "avg_sentence": round(statistics.mean(sent_len), 1) if sent_len else 0,
        "avg_paragraph_words": round(statistics.mean(len(p.split()) for p in prose)) if prose else 0,
        "company_mentions": len(re.findall("|".join(map(re.escape, TERMS)), body)) if TERMS else 0,
    }
    print(f"== {path}")
    print("   " + "  ".join(f"{k}={v}" for k, v in m.items()))

    def hard(cond, msg):
        nonlocal ok
        if cond:
            ok = False
            flags.append("FAIL " + msg)

    def soft(cond, msg):
        if cond:
            flags.append("warn " + msg)

    hard(m["em_dash"] > 0, f"{m['em_dash']} em dash(es)")
    soft(m["code_blocks"] > 3, f"{m['code_blocks']} fenced code blocks; keep them short and few")
    no_urls = re.sub(r"\]\([^)]*\)", "]", no_code)  # link targets are not prose
    hits = [x for x in re.findall(rf"\b({BANNED})\b", no_urls, re.I) if x not in PROPER_NOUNS]
    for w in sorted({x.lower() for x in hits}):
        hard(True, f"banned word: {w}")
    for nj in re.findall(r"[^.]*\bnot (?:just|only)\b[^.]*\.", no_code, re.I):
        soft(True, f"'not just/only' construction: {nj.strip()[:80]}")
    soft(m["avg_sentence"] > 16, f"average sentence {m['avg_sentence']} words (baseline ~14)")
    for p in prose:  # number walls read as machine output (2026-12-21 review: ~10 numbers/100 words)
        nums = [x for x in re.findall(r"(?<![\w.-])\d+(?:[.,]\d+)*(?![\w-])", re.sub(r"`[^`]*`", "", p))
                if not re.fullmatch(r"(19|20)\d\d", x)]  # years and names like gpt-5 are not data points
        n, w = len(nums), len(p.split())
        soft(n >= 5 and n * 100 / w > 6, f"{n} numbers in a {w}-word paragraph; keep the ones the point needs: {p[:60]}...")
    for cap in re.findall(r"^!\[([^\]]*)\]", body, re.M):
        soft(len(cap.split()) > 30, f"caption of {len(cap.split())} words (aim <= 30): {cap[:60]}...")
    soft(m["bullets"] > 8, f"{m['bullets']} bullets (baseline ~0)")
    soft(m["bold"] > 6, f"{m['bold']} bold spans")
    soft(not 5 <= m["ext_links"] <= 20, f"{m['ext_links']} external links (want 5-20)")
    for p, n in zip(prose, para_sents):
        soft(n > 4, f"paragraph with {n} sentences: {p[:60]}...")
    for s in sentences:
        soft(len(s.split()) > 32, f"long sentence ({len(s.split())} words): {s[:70]}...")
        soft(s.rstrip().endswith("?") and not s.startswith("#"), f"question in prose: {s[:70]}")
    for p in prose:
        last = re.split(SPLIT, p)[-1]
        soft(re.match(SUMMARY_OPENERS, last) is not None, f"summary closer: {last[:70]}")
    soft(len(re.findall(r"^\s*[-*] \*\*[^*]+:\*\*", body, re.M)) > 0, "'**Label:** text' bullets")
    for v in sorted({x.lower() for x in re.findall(rf"\b({VAGUE})\b", no_urls, re.I)}):
        soft(True, f"filler phrase (true of any product; replace with a fact or cut): {v}")
    for sec in re.split(r"^## ", body, flags=re.M)[1:]:  # every H2 needs something concrete
        head, text = sec.split("\n", 1) if "\n" in sec else (sec, "")
        concrete = re.search(r"\d|\]\(|^\|", text, re.M) or "```" in text
        soft(not concrete and not head.lower().startswith("conclusion"),
             f"H2 '{head.strip()[:50]}' has no number, link, table or code: is it saying anything specific?")
    for f in flags:
        print("   " + f)
    return ok


if __name__ == "__main__":
    results = [lint(p) for p in sys.argv[1:]]
    sys.exit(0 if all(results) else 1)
