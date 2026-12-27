"""Retake the README and front-door screenshots, and draw the link-preview card.

    python app.py                        # in one terminal
    python scripts/take_screenshots.py   # in another

Writes each image to ``assets/`` (README) and ``web/public/assets/`` (front door), which
hold the same files. Needs Playwright and an installed Chrome, like ``check_pages.py``.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
from theme import COLORS, FONT_FAMILY  # noqa: E402

BASE = "http://localhost:5006"
OUT = (ROOT / "assets", ROOT / "web" / "public" / "assets")
# file -> (route, viewport). Tall windows rather than full-page capture, which resizes the
# window and leaves charts mid-layout.
SHOTS = {
    "desk-landing.png": ("", (1300, 1190)),
    "forecast.png": ("03_forecast", (1440, 1080)),
    "global-map.png": ("02_global_map", (1440, 1000)),
    "causation.png": ("05_causation", (1440, 910)),
    "india.png": ("07_india", (1240, 1500)),
    "record.png": ("14_record", (1240, 900)),
}
CARD = (1200, 630)  # the size every link-preview reader crops from


def _save(png: bytes, name: str) -> None:
    from PIL import Image

    # 256 colours: flat dark UI, no visible loss, about a third of the bytes.
    image = Image.open(io.BytesIO(png)).convert("RGB").quantize(256, dither=0)
    for folder in OUT:
        image.save(folder / name, optimize=True)
    print(f"{name:18s} {image.width}x{image.height}  {(OUT[0] / name).stat().st_size // 1024} KB")


def _card_html() -> str:
    """The preview card: the newest SST field with the desk's name over it."""
    spec = importlib.util.spec_from_file_location(
        "global_map", ROOT / "dashboard" / "pages" / "02_global_map.py")
    page = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(page)
    month = page.MONTHS[-1]
    fig = page.build_sst_map(page.sst_field(page.GRID, month), show_zones=False)
    fig.update_traces(showscale=False)
    fig.update_layout(width=CARD[0], height=400, margin=dict(l=0, r=0, t=0, b=0))
    fig.update_xaxes(visible=False, range=[60, 330])
    fig.update_yaxes(visible=False, range=[-45, 45])
    plot = fig.to_html(full_html=False, include_plotlyjs=True, config={"staticPlot": True})
    return f"""<body style="margin:0;width:{CARD[0]}px;height:{CARD[1]}px;overflow:hidden;
      background:{COLORS['bg']};color:{COLORS['text']};font-family:{FONT_FAMILY}">
      <div style="padding:44px 56px 0;height:186px;box-sizing:border-box">
        <div style="font-size:62px;font-weight:800;letter-spacing:-1px">ENSO Macro Risk Desk</div>
        <div style="font-size:27px;color:#aeb8cc;margin-top:12px">When El Niño shifts, which
          commodity links are real, and which are spurious?</div></div>
      <div style="height:400px;margin-top:4px">{plot}</div>
      <div style="position:absolute;left:56px;top:596px;font-size:17px;color:{COLORS['muted']}">
        Sea-surface temperature anomaly, {page._month_label(month)}. NOAA ERSSTv5.</div></body>"""


def main() -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for name, (route, (width, height)) in SHOTS.items():
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(f"{BASE}/{route}", timeout=60_000)
            page.locator(".js-plotly-plot").first.wait_for(timeout=60_000)
            page.wait_for_timeout(3500)
            _save(page.screenshot(), name)
            page.close()
        page = browser.new_page(viewport={"width": CARD[0], "height": CARD[1]})
        page.set_content(_card_html())
        page.wait_for_timeout(1500)
        _save(page.screenshot(), "preview.png")
        browser.close()


if __name__ == "__main__":
    main()
