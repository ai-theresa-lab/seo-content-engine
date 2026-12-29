"""Render figure HTML files to PNGs.

Usage: python tools/blog-pipeline/render_figs.py <figures_dir>
Every *.html in the dir becomes a .png next to it; src="BEE" becomes the brand mark (site.yaml brand.mark,
a data: URI in a text file) and BRAND_LABEL the brand label.
<name>.html is the desktop figure (1536x1024, text >= 25px); <name>.m.html is its mobile version
(900x1200, text >= 34px, about 13px on a 390px phone), which the site shows on narrow screens.
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).absolute().parent))
import config  # noqa: E402

brand = config.load()["brand"]
mark = config.path(brand.get("mark"))
bee = mark.read_text().strip() if mark and mark.exists() else ""
src = Path(sys.argv[1])
CHECK = """([w, h, min]) => [...document.body.querySelectorAll('*')].flatMap(e => {
    const r = e.getBoundingClientRect(), t = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    const out = [];
    if (t && parseFloat(getComputedStyle(e).fontSize) < min) out.push('small text: ' + e.textContent.trim().slice(0, 40));
    if (r.width && (r.right > w || r.bottom > h)) out.push('off canvas: ' + e.textContent.trim().slice(0, 40));
    return out; }).concat((() => { const h = document.querySelector('h1'), b = document.querySelector('.brand');
    if (!h || !b) return []; const r = document.createRange(); r.selectNodeContents(h);
    const t = r.getBoundingClientRect(), m = b.getBoundingClientRect();
    return t.right > m.left - 24 && t.top < m.bottom ? ['title runs into brand mark'] : []; })())"""
with sync_playwright() as p:
    b = p.chromium.launch()
    for f in sorted(src.glob("*.html")):
        mobile = f.name.endswith(".m.html")
        w, h, small = (900, 1200, 34) if mobile else (1536, 1024, 25)
        pg = b.new_page(viewport={"width": w, "height": h})
        html = f.read_text(encoding="utf-8").replace("BRAND_LABEL", brand.get("label") or "")
        pg.set_content(html.replace('src="BEE"', f'src="{bee}"') if bee else html.replace('<img src="BEE">', ""))
        pg.wait_for_timeout(200)
        issues = pg.evaluate(CHECK, [w, h, small])
        pg.screenshot(path=str(f.with_suffix(".png")))
        pg.close()
        print(f.with_suffix(".png"), "ok" if not issues else "ISSUES " + "; ".join(issues[:6]))
    missing = [f.name for f in src.glob("*.html") if not f.name.endswith(".m.html")
               and not f.with_name(f.stem + ".m.html").exists()]
    for m in missing:
        print(f"ISSUES no mobile version: {m[:-5]}.m.html")
    b.close()
