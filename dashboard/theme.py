"""Shared visual theme + data loaders for the ENSO dashboard.

Centralizes the project color palette, a reusable Plotly dark template, and
thin loaders that read the parquet caches produced by the ``data`` layer.
Every page imports from here so the look-and-feel is consistent and the data
access is in one place.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

# dashboard/theme.py -> parents[1] is the project root.
PROJECT_ROOT: Path = Path(__file__).resolve().parents[1]
CACHE_DIR: Path = PROJECT_ROOT / "data" / "cache"

# --- Palette (from project brief) -----------------------------------------
COLORS: dict[str, str] = {
    "bg": "#0a0e1a",        # near-black background
    "surface": "#141929",   # card surface
    "el_nino": "#f4623a",   # coral-orange (warm)
    "la_nina": "#3a9af4",   # ocean-blue (cold)
    "neutral": "#8a94a6",   # grey
    "teal": "#00d4b4",      # highlight
    "amber": "#f4b13a",     # caution / WATCH badges
    "text": "#e8edf5",      # primary text
    # Was #5b6577, which reads at 2.7-3.3:1 on this palette against the 4.5:1 that small
    # text needs. Most uses are 9-13px captions, so the token moved, not the call sites.
    "muted": "#7e8aa3",     # subtle text / axis lines
}
# ``amber`` was a real palette member long before it was declared here: ten call sites
# reach it as ``COLORS.get("amber", "#f4b13a")``. Those fallbacks still work and are left
# alone; the point is that the palette no longer understates its own size.

PHASE_COLORS: dict[str, str] = {
    "El Nino": COLORS["el_nino"],
    "La Nina": COLORS["la_nina"],
    "Neutral": COLORS["neutral"],
}

FONT_FAMILY = "Inter, 'Segoe UI', system-ui, sans-serif"

# --- Navigation ------------------------------------------------------------
# (label, route slug), grouped. "" is the site root. app.py puts this on every page.
NAV: tuple[tuple[tuple[str, str], ...], ...] = (
    (("DESK", ""), ("MONITOR", "01_enso_monitor"), ("MAP", "02_global_map"),
     ("FORECAST", "03_forecast"), ("IMPACT", "04_sector_impact"),
     ("CAUSATION", "05_causation"), ("HISTORY", "06_historical")),
    (("INDIA", "07_india"), ("SE ASIA", "08_seasia"), ("BRAZIL", "11_brazil"),
     ("AUSTRALIA", "12_australia"), ("PERU", "13_peru")),
    (("METHOD", "09_methodology"), ("STATUS", "10_status")),
)


def nav_html(active: str) -> str:
    """The desk menu, with the current page marked for eyes and screen readers alike."""
    groups = []
    for group in NAV:
        groups.append("".join(
            f"<a href='/{slug}'{' aria-current=page' if slug == active else ''}>{label}</a>"
            for label, slug in group))
    return ("<nav class='desk-nav' aria-label='Desk pages'><span class='go'>ENSO&lt;GO&gt;</span>"
            + "<span class='sep'></span>".join(groups) + "</nav>")


# --- Shared stylesheet -----------------------------------------------------
# Panel injects raw_css into every component's shadow root, so ``:host`` here means EVERY
# pane, not the page. Painting it with the page colour cut a dark box into each card.
BASE_CSS = f"""
html, body {{ background-color:{COLORS['bg']}; color:{COLORS['text']}; }}
:host {{ background-color:transparent; }}
.desk-nav {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px;
  font:600 11.5px/1 ui-monospace,monospace; }}
.desk-nav .go {{ color:{COLORS['teal']}; font-weight:800; letter-spacing:.5px; margin-right:4px; }}
.desk-nav .sep {{ width:1px; height:18px; background:rgba(138,148,166,0.3); margin:0 3px; }}
.desk-nav a {{ color:#aeb8cc; background:#141c30; border:1px solid rgba(138,148,166,0.16);
  padding:6px 9px; border-radius:5px; text-decoration:none; transition:.15s; }}
.desk-nav a:hover {{ border-color:{COLORS['teal']}; color:{COLORS['text']}; }}
.desk-nav a[aria-current] {{ color:#070b14; background:{COLORS['teal']}; border-color:{COLORS['teal']}; }}
a:focus-visible {{ outline:2px solid {COLORS['teal']}; outline-offset:2px; }}
.enso-card {{ background:{COLORS['surface']}; border:1px solid rgba(138,148,166,0.12);
  border-radius:14px; padding:18px 20px; }}
.enso-title {{ font-size:26px; font-weight:800; margin:0; color:{COLORS['text']}; }}
.enso-subtitle {{ color:{COLORS['muted']}; font-size:13px; margin-top:2px; }}
.enso-note {{ background:rgba(0,212,180,0.07); border-left:3px solid {COLORS['teal']};
  border-radius:8px; padding:12px 16px; font-size:12px; line-height:1.5; }}
/* Panel's dark theme keeps the light theme's black dropdown arrow. */
select.bk-input {{ background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 20'><path d='M4 7l6 6 6-6' fill='none' stroke='white' stroke-width='2'/></svg>") !important;
  background-repeat:no-repeat !important; background-size:14px !important;
  background-position:right 8px center !important; }}
/* Panel's dark theme gives the selected tab and button the same colours as the rest. */
.bk-tab.bk-active, .bk-btn-group .bk-btn.bk-active {{ color:#070b14 !important;
  background-color:{COLORS['teal']} !important; border-color:{COLORS['teal']} !important; }}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ animation:none !important; transition:none !important; }}
}}
"""


def setup_page(*extensions: str, css: str = "") -> None:
    """``pn.extension`` with the desk's dark theme and stylesheet. Call once per page.

    ``theme="dark"`` is what makes widget labels, tabs and unclassed text light. Without
    it Panel writes near-black text inside each component, where page CSS cannot reach.
    """
    import panel as pn

    pn.extension(*extensions, theme="dark", raw_css=[BASE_CSS, css],
                 sizing_mode="stretch_width")


def plotly_dark_layout(**overrides) -> dict:
    """Return a base Plotly layout dict matching the dashboard dark theme.

    Nested keys (``xaxis``, ``yaxis``, ``font`` and friends) are merged one level deep
    rather than replaced. A caller asking for ``yaxis=dict(title="ONI")`` wants a title,
    not a bare axis, but a plain ``dict.update`` swapped the whole themed axis out and
    silently took the gridlines with it. Several pages were restating ``gridcolor`` by
    hand to undo exactly that. The caller's own keys still win, so an override that
    genuinely means to change a gridline colour still does.
    """
    layout = dict(
        # Transparent rather than COLORS["bg"]: cards sit on ``surface`` (#141929) while
        # this was painting ``bg`` (#0a0e1a), so every chart cut a darker rectangle out of
        # its own card. Transparent inherits whatever it is dropped onto, which is the page
        # background when a chart stands alone and the card colour when it does not.
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["bg"],
        font=dict(family=FONT_FAMILY, color=COLORS["text"], size=13),
        margin=dict(l=60, r=30, t=50, b=40),
        xaxis=dict(
            gridcolor="rgba(138,148,166,0.12)",
            zerolinecolor="rgba(138,148,166,0.25)",
            linecolor=COLORS["muted"],
        ),
        yaxis=dict(
            gridcolor="rgba(138,148,166,0.12)",
            zerolinecolor="rgba(138,148,166,0.25)",
            linecolor=COLORS["muted"],
        ),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=COLORS["text"])),
        hoverlabel=dict(
            bgcolor=COLORS["surface"],
            font=dict(color=COLORS["text"], family=FONT_FAMILY),
        ),
    )
    for key, value in overrides.items():
        base = layout.get(key)
        if isinstance(base, dict) and isinstance(value, dict):
            layout[key] = {**base, **value}
        else:
            layout[key] = value
    return layout


def style_figure(fig: go.Figure, **overrides) -> go.Figure:
    """Apply the dark theme layout to an existing Plotly figure in place."""
    fig.update_layout(**plotly_dark_layout(**overrides))
    return fig


# --- Data loaders ----------------------------------------------------------
def _require(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(
            f"Missing cache file: {path.name}. Run the matching fetcher in "
            f"data/ingest or data/process first (e.g. `python oni_fetcher.py`)."
        )
    return path


def load_oni() -> pd.DataFrame:
    """Load the ONI time series (``oni.parquet``)."""
    return pd.read_parquet(_require(CACHE_DIR / "oni.parquet"))


def load_phases() -> pd.DataFrame:
    """Load the labeled ENSO phase series (``enso_phases.parquet``)."""
    return pd.read_parquet(_require(CACHE_DIR / "enso_phases.parquet"))


def load_commodities() -> pd.DataFrame:
    """Load tidy commodity prices (``commodities.parquet``)."""
    return pd.read_parquet(_require(CACHE_DIR / "commodities.parquet"))
