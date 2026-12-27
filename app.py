"""Single entry point for the ENSO Macro Risk Desk: serves the landing at the
site ROOT ("/") with the other fourteen pages at their own routes.

`panel serve dashboard/pages/*.py` puts every app at /<stem> and shows a Bokeh
directory listing at "/". This launcher instead maps the landing to "/" so the
desk opens immediately (no intermediate index page), while keeping the exact
route names the landing links to (07_india, 08_seasia, ...).

Run locally:
    python app.py
Served in the HF Docker Space via the same module (see Dockerfile CMD).
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from html import escape
from pathlib import Path

import panel as pn

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / "dashboard" / "pages"
for _p in (ROOT / "dashboard", ROOT / "dashboard" / "components",
           ROOT / "data" / "process", ROOT / "data" / "ingest"):
    sys.path.insert(0, str(_p))

from theme import nav_html  # noqa: E402

# stem -> route slug ("" == site root). Order = nav order.
_ROUTE = {
    "00_landing": "",
    "01_enso_monitor": "01_enso_monitor",
    "02_global_map": "02_global_map",
    "03_forecast": "03_forecast",
    "04_sector_impact": "04_sector_impact",
    "05_causation": "05_causation",
    "06_historical": "06_historical",
    "07_india": "07_india",
    "08_seasia": "08_seasia",
    "09_methodology": "09_methodology",
    "10_status": "10_status",
    "11_brazil": "11_brazil",
    "12_australia": "12_australia",
    "13_peru": "13_peru",
    "14_record": "14_record",
}


SITE = "ENSO Macro Risk Desk"
APP_URL = "https://doginfantry-enso-macro-risk-desk.hf.space"
# Served by the Vercel front door; scripts/take_screenshots.py draws it.
PREVIEW_IMAGE = "https://el-nino-green.vercel.app/assets/preview.png"


def page_head(slug: str, title: str) -> str:
    """The tags Bokeh's page template leaves out, as a Jinja override of one block.

    Viewport: without it phones lay the desk out at 980 px and shrink it (the rule that
    stacks columns is in theme.BASE_CSS). The rest is what LinkedIn, Slack and the like
    read to draw a link preview. The description is the canonical line in docs/ABOUT.md.
    """
    about = (ROOT / "docs" / "ABOUT.md").read_text(encoding="utf-8")
    line = re.search(r"<!-- oneline:start -->\s*(.*?)\s*<!-- oneline:end -->", about, re.S)
    description = escape(" ".join(line.group(1).split()) if line else SITE)
    tags = {"og:type": "website", "og:site_name": SITE, "og:title": escape(title),
            "og:description": description, "og:url": f"{APP_URL}/{slug}",
            "og:image": PREVIEW_IMAGE, "og:image:width": "1200", "og:image:height": "630"}
    return ("{% block postamble %}"
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="description" content="{description}">'
            '<meta name="twitter:card" content="summary_large_image">'
            + "".join(f'<meta property="{k}" content="{v}">' for k, v in tags.items())
            + "{% endblock %}")


def _factory(stem: str):
    """Return a per-session builder for a page file.

    The pages aren't uniform — most define ``build_app()`` but the region pages
    (07/08) end in ``build_region(...).servable(...)`` with no such function. So
    rather than import a symbol, we exec the file fresh per session (exactly what
    `panel serve <file>` does) and capture whatever object it marks ``.servable()``.
    """
    path = PAGES / f"{stem}.py"
    head = page_head(_ROUTE[stem], titles()[_ROUTE[stem]])
    code = compile(path.read_text(encoding="utf-8"), str(path), "exec")

    def _build():
        captured: list = []
        orig = pn.viewable.Viewable.servable

        def _spy(self, *a, **k):  # record the served root, don't double-register
            captured.append(self)
            return self

        pn.viewable.Viewable.servable = _spy
        try:
            exec(code, {"__name__": "__main__", "__file__": str(path)})
        finally:
            pn.viewable.Viewable.servable = orig
        root = captured[-1]
        if pn.state.curdoc is not None:
            pn.state.curdoc.template = head
        if stem != "00_landing":  # the landing draws the menu inside its command bar
            root.insert(0, pn.pane.HTML(nav_html(_ROUTE[stem]), margin=(0, 0, 12, 0)))
        return root

    return _build


def titles() -> dict[str, str]:
    """Browser-tab title per route, read from each page's ``servable(title=...)``.

    Panel applies the title after the page is built, so it has to be known up front.
    """
    out = {}
    for stem, slug in _ROUTE.items():
        src = (PAGES / f"{stem}.py").read_text(encoding="utf-8")
        name = re.findall(r'\.servable\(\s*title="([^"]+)"', src)[-1]
        out[slug] = name if SITE in name else f"{name}, {SITE}"
    return out


def routes() -> dict:
    out = {}
    for stem, slug in _ROUTE.items():
        out[slug] = _factory(stem)
    return out


# --- Live NOAA readings ----------------------------------------------------
# Three pages read these. Fetching inside the page build cost up to 10 s per visit, and
# the server is single-threaded, so every other visitor waited too. A thread polls NOAA
# instead and the pages read whatever it last got.
LIVE_POLL_S = 30 * 60
LIVE_RETRY_S = 2 * 60


def poll_live(latest: dict, sources: dict) -> bool:
    """Refresh each reading in place, keeping the last good one when a fetch fails.

    A source returns None to report failure. True means every source answered.
    """
    ok = True
    for name, fetch in sources.items():
        value = fetch()
        if value is None:
            ok = False
        else:
            latest[name] = value
    return ok


def start_live_feed() -> None:
    """Point the pages at the polled readings. They import these names on every build."""
    import advisory_fetcher
    import weekly_nino34

    # Start from the committed snapshot so an outage at boot shows an older dated reading,
    # not a blank. live_weekly, unlike latest_weekly, never hands that snapshot back, which
    # would overwrite a newer reading after one failed poll.
    latest: dict = {"weekly": weekly_nino34.snapshot_weekly()}
    sources = {"weekly": weekly_nino34.live_weekly,
               "advisory": advisory_fetcher.get_advisory}

    def _loop() -> None:
        while True:
            ok = poll_live(latest, sources)
            ready.set()
            time.sleep(LIVE_POLL_S if ok else LIVE_RETRY_S)

    ready = threading.Event()
    advisory_fetcher.get_advisory = lambda *a, **k: latest.get("advisory")
    weekly_nino34.latest_weekly = lambda *a, **k: latest.get("weekly")
    threading.Thread(target=_loop, name="noaa-poll", daemon=True).start()
    ready.wait(15)  # let the first visitor see live values, but never hang on NOAA


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5006"))
    origin = os.environ.get("WS_ORIGIN", f"localhost:{port}")
    # The pages render the numbers; /api publishes the same caches as JSON so a claim
    # can be checked rather than screenshotted. Imported here, not at module scope, so
    # a Tornado/import problem in the API can never take the dashboard down with it.
    from api import api_patterns

    start_live_feed()

    pn.serve(
        routes(),
        address="0.0.0.0",
        port=port,
        websocket_origin=[o.strip() for o in origin.split(",")],
        show=False,
        title=titles(),
        extra_patterns=api_patterns(),
    )
