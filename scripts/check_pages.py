"""Open every page in Chrome and fail on the defects this desk has actually shipped.

A push to master deploys straight to the live Space, and HTTP 200 proves nothing about a
Panel page: titles sat near-black on near-black for months behind green checks. This
asserts, per page and at both desktop and phone size: the menu is there, no text sits
under 3:1 contrast, no chart is zero-width, the page does not scroll sideways, and the
browser logged no error.

    python app.py                     # in one terminal
    python scripts/check_pages.py     # in another; add --shots DIR for screenshots

Needs Playwright and an installed Chrome. Local only, so neither requirements file lists it.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dashboard"))
from theme import NAV  # noqa: E402

MIN_CONTRAST = 3.0
SIZES = {
    "desktop": dict(viewport={"width": 1440, "height": 1000}),
    "phone": dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                  user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 "
                             "(KHTML, like Gecko) Chrome/143.0 Mobile Safari/537.36"),
}

# Panel mounts each component in its own shadow root, so a plain querySelectorAll sees
# almost nothing. Backgrounds are resolved by climbing through the roots.
PROBE = """(min) => {
  const all = []; const walk = r => r.querySelectorAll('*').forEach(e => {
    all.push(e); if (e.shadowRoot) walk(e.shadowRoot); }); walk(document);
  const up = e => e.assignedSlot || e.parentElement || (e.getRootNode().host || null);
  const rgb = c => (c.match(/[\\d.]+/g) || [0,0,0,0]).map(Number);
  const lum = c => { const f = v => (v/=255) <= .03928 ? v/12.92 : ((v+.055)/1.055)**2.4;
    return .2126*f(c[0]) + .7152*f(c[1]) + .0722*f(c[2]); };
  const bg = e => { const stack = []; for (let n = e; n; n = up(n)) {
      const c = rgb(getComputedStyle(n).backgroundColor); const a = c[3] ?? 1;
      if (a > 0) stack.push([c, a]); if (a === 1) break; }
    let out = [255,255,255]; for (const [c, a] of stack.reverse())
      out = out.map((v, i) => v*(1-a) + c[i]*a); return out; };
  const low = [];
  for (const e of all) {
    if (['STYLE','SCRIPT','TITLE','OPTION'].includes(e.tagName) || e.closest('svg')) continue;
    const t = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join('');
    if (!t || !e.getClientRects().length || getComputedStyle(e).visibility === 'hidden') continue;
    const a = lum(rgb(getComputedStyle(e).color)), b = lum(bg(e));
    const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    if (ratio < min) low.push(`${ratio.toFixed(2)} "${t.slice(0, 40)}"`);
  }
  const nav = all.filter(e => e.matches('nav.desk-nav a'));
  return { low, links: nav.length, current: nav.filter(e => e.ariaCurrent).length,
    flat: all.filter(e => e.matches('.js-plotly-plot') && e.getBoundingClientRect().width < 40).length,
    plots: all.filter(e => e.matches('.js-plotly-plot')).length,
    wide: document.documentElement.scrollWidth, inner: document.documentElement.clientWidth };
}"""


async def check(browser, base: str, slug: str, size: str, shots: Path | None) -> list[str]:
    page = await browser.new_page(**SIZES[size])
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"js error: {str(e)[:120]}"))
    await page.goto(f"{base}/{slug}", timeout=90_000)
    await page.locator("nav.desk-nav").first.wait_for(timeout=60_000)
    await page.wait_for_timeout(3500)
    seen = await page.evaluate(PROBE, MIN_CONTRAST)
    if shots:  # not full_page: that resizes the window and leaves charts mid-layout
        await page.screenshot(path=shots / f"{size}_{slug or 'landing'}.png")
    await page.close()
    expected = sum(len(group) for group in NAV)
    if seen["links"] != expected or seen["current"] != 1:
        errors.append(f"menu: {seen['links']}/{expected} links, {seen['current']} current")
    if seen["wide"] > seen["inner"] + 1:
        errors.append(f"scrolls sideways: {seen['wide']} px in a {seen['inner']} px window")
    if seen["flat"]:
        errors.append(f"{seen['flat']} of {seen['plots']} charts have no width")
    errors += [f"contrast {item}" for item in sorted(set(seen["low"]))[:6]]
    return errors


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://localhost:5006")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)

    from playwright.async_api import async_playwright

    jobs = [(size, slug) for size in SIZES for group in NAV for _, slug in group]
    gate = asyncio.Semaphore(4)
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome")

        async def one(size: str, slug: str) -> list[str]:
            async with gate:
                try:
                    return await check(browser, args.base, slug, size, args.shots)
                except Exception as exc:  # noqa: BLE001 - report the page, check the rest
                    return [f"did not load: {str(exc)[:160]}"]

        results = await asyncio.gather(*(one(*job) for job in jobs))
        await browser.close()

    for (size, slug), errors in zip(jobs, results):
        print(f"{'FAIL' if errors else 'ok  '} {size:7} /{slug}")
        for e in errors:
            print(f"       {e}")
    return 1 if any(results) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
