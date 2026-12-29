"""Register of time-sensitive claims (prices, versions, benchmarks, as-of dates) in live blog posts.

usage: python freshness.py [BLOG_DIR] [--older-than DAYS] [--out register.md]
"""
import argparse, datetime as dt, pathlib, re, sys
from collections import Counter
from urllib.parse import urlparse

sys.path.insert(0, str(pathlib.Path(__file__).absolute().parent))
import config  # noqa: E402

CFG = config.load()
DEFAULT_DIR = config.ROOT / CFG["site"]["repo"] / CFG["site"]["content_dir"]
OWN = urlparse(CFG["site"]["url"]).netloc or "example.invalid"
DATE = CFG["site"]["frontmatter"]["date"]
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
BENCH = r"SWE-bench|Terminal-Bench|HumanEval|MMLU|GPQA|ARC-AGI|LiveCodeBench|OSWorld|[τt]au-?bench|Humanity's Last Exam|GraphWalks|FrontierSWE|BrowseComp|MRCR"
KINDS = {
    "price": re.compile(r"\$\s?\d[\d,.]*\s?[kKMB]?\s*(?:/|per |a )[\w ]{0,25}?(?:month|mo\b|user|seat|year|yr\b|hour|million|1M|M\b|token|developer|member|contributor|credit)", re.I),
    "version": re.compile(CFG.get("freshness", {}).get("version_regex") or r"\b(?:Opus|Sonnet|Haiku|Fable)\s+\d(?:\.\d)?\b|\bGPT-\d[\w.-]*|\bGemini\s+\d(?:\.\d)?|\bo[34](?:-mini|-pro)?\b"
                          r"|\bLlama\s+\d|\bDeepSeek[- ]?[VR]\d|\bQwen\s?\d|\bGrok\s+\d"),
    "benchmark": re.compile(rf"(?:{BENCH})", re.I),
    "as-of": re.compile(rf"\bas of\b|\b{MONTH}\s+(?:\d{{1,2}},\s+)?20\d\d\b"),
}
URL = re.compile(r"\]\((https?://[^)\s]+)\)|(?<![(\[])(https?://[^\s)>\]]+)")
SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[*\"])")


def sentences(body):
    in_code = False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code or not line.strip():
            continue
        yield from SPLIT.split(line.strip())


def first_url(s):
    for m in URL.finditer(s):
        u = m.group(1) or m.group(2)
        if OWN not in u:
            return u
    return ""


def scan(blog_dir, older_than):
    today, rows = dt.date.today(), []
    for p in sorted(pathlib.Path(blog_dir).glob("*.md")):
        text = p.read_text(encoding="utf-8")
        fm, _, body = text.partition("\n---\n") if text.startswith("---") else ("", "", text)
        m = re.search(rf'{DATE}:\s*"?(\d{{4}}-\d{{2}}-\d{{2}})', fm)
        pub = m.group(1) if m else ""
        age = (today - dt.date.fromisoformat(pub)).days if pub else -1
        if older_than is not None and age <= older_than:
            continue
        for s in sentences(body):
            kinds = [k for k, rx in KINDS.items() if rx.search(s)]
            if kinds:
                short = re.sub(r"\]\([^)]*\)", "]", s).replace("|", "/")
                short = short if len(short) <= 140 else short[:137] + "..."
                rows.append((p.stem, pub, age, ",".join(kinds), short, first_url(s)))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("blog_dir", nargs="?", default=str(DEFAULT_DIR))
    ap.add_argument("--older-than", type=int, metavar="DAYS")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = scan(a.blog_dir, a.older_than)
    kinds = Counter(k for r in rows for k in r[3].split(","))
    posts = Counter(r[0] for r in rows)
    out = [f"# Blog freshness register ({dt.date.today()})", "",
           f"{len(rows)} claims in {len(posts)} posts. By kind: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common()), "",
           "Top posts: " + ", ".join(f"{p} {n}" for p, n in posts.most_common(5)), "",
           f"| post | {DATE} | age | kind | sentence | source |", "|---|---|---|---|---|---|"]
    out += [f"| {p} | {pub} | {age} | {k} | {s} | {u} |" for p, pub, age, k, s, u in rows]
    print("\n".join(out))
    if a.out:
        pathlib.Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(a.out).write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
