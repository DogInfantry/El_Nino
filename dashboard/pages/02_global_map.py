"""Global Map — interactive SST anomaly + ENSO teleconnection zones.

Run with::

    panel serve dashboard/pages/02_global_map.py --show

Plays the ERSSTv5 anomaly field month by month through the current event and four
landmark El Niños, or shows a month minus the same month of 1997 or 2015. The
Niño-3.4 box is always drawn; the teleconnection zones describe El Niño, so they appear
only in El Niño months.

Requires the SST grid cache::

    python data/ingest/ersst_fetcher.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import panel as pn

_PAGE_DIR = Path(__file__).resolve().parent
_DASH_DIR = _PAGE_DIR.parent
for p in (_DASH_DIR, _DASH_DIR / "components"):
    sys.path.insert(0, str(p))

from theme import COLORS, CACHE_DIR, is_phone, load_phases, setup_page, url_keeper, url_pick  # noqa: E402
from globe_layer import NINO34_BOX, build_sst_map, plane_lon, sst_field  # noqa: E402

RAW_CSS = f"""
.swatch {{ display:inline-block; width:12px; height:12px; border-radius:3px;
  margin:0 5px -1px 0; }}
.key {{ display:inline-block; margin-right:14px; }}
.ctl {{ font:700 10px/1 ui-monospace,monospace; letter-spacing:1px; text-transform:uppercase;
  color:{COLORS['muted']}; margin:0 0 2px 10px; }}
"""

# The player ships light-grey browser buttons whatever the theme.
PLAYER_CSS = f"""
button {{ background:#141c30 !important; color:{COLORS['text']} !important;
  border:1px solid rgba(138,148,166,0.3) !important; border-radius:5px; }}
button:hover {{ border-color:{COLORS['teal']} !important; }}
input[type=range] {{ accent-color:{COLORS['teal']}; }}
"""

setup_page("plotly", css=RAW_CSS)

GRID = pd.read_parquet(CACHE_DIR / "sst_anomaly_grids.parquet")
MONTHS = [c for c in GRID.columns if c not in ("date", "lat", "lon")]
PHASES = load_phases().set_index("date")


# Mirrors ersst_fetcher.LANDMARK_YEARS, which needs xarray and so cannot be imported on
# the Space. A test holds the two together.
LANDMARK_YEARS = (1982, 1997, 2015, 2023, 2026)


def _windows(months: list[str]) -> dict[str, list[str]]:
    """Two-year event windows, newest first: ``{"2025–26": ["2025-01", ...]}``.

    The current window starts the January before the newest month's year. A landmark it
    already covers is left out until the calendar moves past it.
    """
    current = int(months[-1][:4]) - 1
    starts = sorted({current, *(y for y in LANDMARK_YEARS if y < current)}, reverse=True)
    return {f"{y}–{str(y + 1)[2:]}": [m for m in months if int(m[:4]) in (y, y + 1)]
            for y in starts}


WINDOWS = _windows(MONTHS)
# Year each compared event began, for lining up "same month of the event".
REFERENCES = {"Anomaly": 0, "Minus 1997–98": 1997, "Minus 2015–16": 2015}


def _phase_at(month: str) -> tuple[pd.Series, bool]:
    """ONI row for a month. The SST grid runs a month ahead of the ONI, so the newest
    frame borrows the latest ONI row; the flag says so."""
    ts = pd.Timestamp(f"{month}-01")
    if ts in PHASES.index:
        return PHASES.loc[ts], True
    return PHASES.iloc[-1], False


def _onset_year(window: list[str]) -> int:
    """The year the window's El Niño developed, used to line two events up.

    Taken from the event's peak over the whole record, not its first month in the window:
    the 2015-16 event began in Oct 2014, and an event can peak before its window opens.
    El Niños peak around the turn of the year, so an early-year peak belongs to the year
    before.
    """
    rows = PHASES.loc[f"{window[0]}-01":f"{window[-1]}-01"]
    warm = rows[rows["phase_event"] == "El Nino"]
    if warm.empty:
        return int(window[0][:4])
    event = PHASES[PHASES["event_id"] == warm.loc[warm["value"].idxmax(), "event_id"]]
    peak = event["value"].idxmax()
    return peak.year - 1 if peak.month <= 6 else peak.year


def reference_month(month: str, window: list[str], ref_year: int) -> str | None:
    """Same calendar month, same position in the reference event, or None if uncached."""
    ref = f"{int(month[:4]) - _onset_year(window) + ref_year}{month[4:]}"
    return ref if ref in MONTHS and ref != month else None


# --- EM-DAT overlay -------------------------------------------------------
# Optional cache: exists only after a manual EM-DAT export has been ingested (see
# data/ingest/emdat_disasters.py). Absent, the page renders exactly as it did before.
DISASTER_COLOR = {
    "Drought": COLORS["el_nino"], "Wildfire": COLORS.get("amber", "#f4b13a"),
    "Flood": COLORS["la_nina"], "Storm": COLORS["teal"],
}
# Events within this many months of the displayed SST field. One month is too narrow to
# show anything; a whole year would let a La Niña-onset event sit on an El Niño map.
WINDOW_MONTHS = 6


def load_disasters() -> pd.DataFrame | None:
    path = CACHE_DIR / "emdat_disasters.parquet"
    if not path.exists():
        return None
    return pd.read_parquet(path).dropna(subset=["lat", "lon"])


DISASTERS = load_disasters()


def add_disaster_bubbles(fig, month_key: str, globe: bool) -> int:
    """Scatter geocoded EM-DAT events near ``month_key``. Returns how many were drawn."""
    if DISASTERS is None or DISASTERS.empty:
        return 0
    import plotly.graph_objects as go

    centre = pd.Timestamp(month_key + "-01")
    lo = centre - pd.DateOffset(months=WINDOW_MONTHS)
    hi = centre + pd.DateOffset(months=WINDOW_MONTHS)
    sub = DISASTERS[(DISASTERS["date"] >= lo) & (DISASTERS["date"] <= hi)]
    if sub.empty:
        return 0

    for dtype, grp in sub.groupby("dtype"):
        affected = pd.to_numeric(grp["affected"], errors="coerce").fillna(0.0)
        root = affected ** 0.5
        # sqrt so one 10-million-affected event does not shrink every other bubble to a
        # dot; the +6 floor keeps an event with no affected-count visible, because a
        # missing figure is not the same thing as a small disaster.
        size = 6 + 34 * (root / max(float(root.max()), 1.0))
        where = (dict(lat=grp["lat"], lon=grp["lon"]) if globe
                 else dict(y=grp["lat"], x=grp["lon"].map(plane_lon)))
        fig.add_trace((go.Scattergeo if globe else go.Scatter)(
            **where, mode="markers", name=str(dtype), showlegend=False,
            marker=dict(size=size, color=DISASTER_COLOR.get(str(dtype), COLORS["muted"]),
                        opacity=0.55, line=dict(width=1, color="rgba(255,255,255,0.55)")),
            customdata=list(zip(grp["country"].astype(str),
                                grp["date"].dt.strftime("%b %Y"),
                                affected, grp["phase"].astype(str))),
            hovertemplate=("<b>%{customdata[0]}</b>: " + str(dtype) +
                           "<br>%{customdata[1]} · ENSO phase %{customdata[3]}"
                           "<br>affected %{customdata[2]:,.0f}<extra></extra>")))
    return len(sub)


def _signed(v: float) -> str:
    return f"{v:+.2f}".replace("-", "−")


def _title(month: str, ref: str | None) -> str:
    when = pd.Timestamp(f"{month}-01")
    if ref:
        return f"<b>{when:%b %Y} minus {pd.Timestamp(f'{ref}-01'):%b %Y}</b>"
    row, exact = _phase_at(month)
    phase = {"El Nino": "El Niño", "La Nina": "La Niña"}.get(row["phase_simple"], "Neutral")
    asof = "" if exact else f" in {row.name:%b %Y}, the latest ONI"
    return f"<b>{when:%b %Y}</b>  ·  ONI {_signed(row['value'])}{asof}  ·  {phase}"


def _nino34_mean(z) -> float:
    """Area-weighted mean of a field over the Niño-3.4 box."""
    import numpy as np
    from globe_layer import LATS, LONS

    b = NINO34_BOX
    box = z[np.ix_((LATS >= b["lat0"]) & (LATS <= b["lat1"]),
                   (LONS >= plane_lon(b["lon0"])) & (LONS <= plane_lon(b["lon1"])))]
    lat = LATS[(LATS >= b["lat0"]) & (LATS <= b["lat1"])]
    return float(np.average(box.mean(axis=1), weights=np.cos(np.radians(lat))))


def build_map(month: str, window: list[str], ref_year: int = 0, globe: bool = False,
              show_zones: bool = True, show_disasters: bool = False):
    """Return ``(figure, caption)`` for one frame."""
    z = sst_field(GRID, month)
    ref = reference_month(month, window, ref_year) if ref_year else None
    row, _ = _phase_at(month)
    warm = row["phase_simple"] == "El Nino"
    zones = show_zones and warm and not ref_year

    if ref_year and ref is None:
        event = f"{ref_year}–{str(ref_year + 1)[2:]}"
        why = (f"This is the {event} event itself" if event in WINDOWS and month in WINDOWS[event]
               else f"No {event} month lines up with {pd.Timestamp(f'{month}-01'):%b %Y}")
        caption = f"{why}, so this is the plain anomaly."
    elif ref:
        # Rounded before subtracting, so the three printed numbers add up.
        here, there = (round(_nino34_mean(f), 2) for f in (z, sst_field(GRID, ref)))
        z = z - sst_field(GRID, ref)
        caption = (f"Niño-3.4 box: <b>{_signed(here)} °C</b> against <b>{_signed(there)} °C</b>, a "
                   f"difference of <b>{_signed(here - there)} °C</b>. Part of any difference is a "
                   "warmer ocean everywhere, not a stronger El Niño. Impact zones are hidden "
                   "in this view.")
    else:
        caption = f"Niño-3.4 box mean this month: <b>{_signed(_nino34_mean(z))} °C</b> (ERSSTv5)."
        if show_zones and not warm:
            caption += " Impact zones are hidden: they describe El Niño, and this month was not one."

    fig = build_sst_map(z, globe=globe, show_zones=zones, phone=is_phone(), title=_title(month, ref),
                        bar_title="Difference (°C)" if ref else "SST anom (°C)")
    if show_disasters:
        add_disaster_bubbles(fig, month, globe)
    return fig, caption + _legend(zones)


def _legend(zones: bool) -> str:
    entries = [(COLORS["teal"], "Niño-3.4 box")]
    if zones:
        entries += [(COLORS["el_nino"], "typical El Niño drought zone"),
                    (COLORS["la_nina"], "typical El Niño wet zone")]
    return "<div style='font-size:12px;margin-top:8px'>" + "".join(
        f"<span class='key'><span class='swatch' style='background:{color}'></span>{label}</span>"
        for color, label in entries) + "</div>"


def _month_label(month: str) -> str:
    return f"{pd.Timestamp(f'{month}-01'):%b %Y}"


def _month_options(window: list[str]) -> dict[str, str]:
    return {_month_label(m): m for m in window}


def _opening_month(event: str) -> str:
    """The newest month of the current event, the ONI peak of a past one."""
    window = WINDOWS[event]
    if event == next(iter(WINDOWS)):
        return window[-1]
    return f"{PHASES.loc[f'{window[0]}-01':f'{window[-1]}-01', 'value'].idxmax():%Y-%m}"


def build_app() -> pn.viewable.Viewable:
    header = pn.pane.HTML(
        "<div><p class='enso-title'>🌎 Global Map</p>"
        "<p class='enso-subtitle'>ERSSTv5 sea-surface-temperature anomaly, month by month · "
        "Niño-3.4 box · El Niño teleconnection zones</p></div>")

    newest = next(iter(WINDOWS))
    # What the address bar asks for, if it names something that exists.
    first = url_pick("event", {k.replace("–", "-"): k for k in WINDOWS}, newest)
    start = url_pick("month", {m: m for m in WINDOWS[first]}, _opening_month(first))
    fit = dict(sizing_mode="fixed")  # the page default stretches every control full width
    event = pn.widgets.RadioButtonGroup(name="Event", options=list(WINDOWS), value=first, **fit)
    view = pn.widgets.RadioButtonGroup(name="View", options=REFERENCES,
        value=url_pick("minus", {str(y): y for y in REFERENCES.values()}, 0), **fit)
    projection = pn.widgets.RadioButtonGroup(
        name="Projection", options={"Flat map": False, "Globe": True},
        value=url_pick("view", {"flat": False, "globe": True}, False), **fit)
    zones = pn.widgets.Switch(value=True, **fit)
    # Two-year windows keep this under 100 stops: Panel draws the handle in the wrong
    # place beyond that.
    player = pn.widgets.DiscretePlayer(
        options=_month_options(WINDOWS[first]), value=start,
        # The built-in value label keeps the old text when the options change under it.
        name=_month_label(start), show_value=False,
        interval=450, loop_policy="once", show_loop_controls=False,
        sizing_mode="stretch_width", stylesheets=[PLAYER_CSS])

    have_disasters = DISASTERS is not None and not DISASTERS.empty
    disasters = pn.widgets.Switch(value=False, **fit)

    fig, text = build_map(start, WINDOWS[first], view.value, projection.value)
    map_pane = pn.pane.Plotly(fig, config={"displayModeBar": "hover"},
                              sizing_mode="stretch_width")
    caption = pn.pane.HTML(text, styles={"font-size": "13px", "line-height": "1.5"})

    switching: list[bool] = []

    def _draw(*_events) -> None:
        if switching:
            return
        player.name = _month_label(player.value)
        # Update the one pane rather than returning a new one, so zoom survives a step.
        map_pane.object, caption.object = build_map(
            player.value, WINDOWS[event.value], view.value, projection.value,
            zones.value, disasters.value)

    def _change_event(_event) -> None:
        window = WINDOWS[event.value]
        # Two updates, in this order: the browser widget only re-reads the slider's length
        # when the value changes after it.
        switching.append(True)
        player.options = _month_options(window)
        player.value = window[0]
        player.value = _opening_month(event.value)
        switching.clear()
        _draw()

    def _restart(change) -> None:
        # The page opens on the newest month, where Play would otherwise have nowhere to go.
        window = WINDOWS[event.value]
        if change.new == 1 and player.value == window[-1]:
            player.value = window[0]

    event.param.watch(_change_event, "value")
    player.param.watch(_draw, "value")
    player.param.watch(_restart, "direction")
    for widget in (view, projection, zones, disasters):
        widget.param.watch(_draw, "value")

    keeper = url_keeper(
        event=(event, "value", lambda k: k.replace("–", "-")), month=(player, "value", str),
        minus=(view, "value", str),
        view=(projection, "value", lambda globe: "globe" if globe else "flat"))

    def _field(label: str, widget) -> pn.Column:
        return pn.Column(pn.pane.HTML(f"<div class='ctl'>{label}</div>", margin=0), widget,
                         margin=(0, 14, 6, 0), **fit)

    toggles = [_field("Impact zones", zones)]
    if have_disasters:
        toggles.append(_field("EM-DAT events", disasters))
    controls = pn.Column(
        pn.FlexBox(_field("Event", event), _field("Compare", view),
                   _field("Projection", projection), *toggles),
        player, css_classes=["enso-card"])

    map_card = pn.Column(map_pane, caption, css_classes=["enso-card"])

    if have_disasters:
        n_total = len(pd.read_parquet(CACHE_DIR / "emdat_disasters.parquet"))
        pct = 100.0 * len(DISASTERS) / max(n_total, 1)
        emdat_txt = (
            f"<b>EM-DAT bubbles show only the geocoded subset, {len(DISASTERS):,} of "
            f"{n_total:,} events ({pct:.0f}%).</b> EM-DAT records point coordinates for a "
            "minority of rows, and that minority is <i>not</i> a random sample: large, "
            "well-reported events are likelier to be located, so the map under-draws small "
            "and poorly-documented disasters. Bubbles are sized by people affected "
            f"(√-scaled) and drawn within ±{WINDOW_MONTHS} months of the displayed field. "
            "A disaster co-occurring with an SST anomaly is <b>not</b> evidence ENSO caused "
            "it, that is the question pages 05 and 00 exist to test. "
            "Source: EM-DAT, CRED / UCLouvain."
        )
    else:
        emdat_txt = (
            "<b>EM-DAT disaster bubbles are available but not ingested.</b> EM-DAT is open "
            "access for non-commercial use, yet neither the portal nor the HDX mirror "
            "permits automated download, so this feed is manual by design: register at "
            "public.emdat.be, drop the export in <code>data/raw/emdat/</code>, and run "
            "<code>data/ingest/emdat_disasters.py</code>."
        )

    note = pn.pane.HTML(
        "<div class='enso-note'><b>Teleconnection zones are probabilistic "
        "tendencies, not guarantees.</b> They show the <i>typical</i> El Niño "
        "drought/wet response and are modulated by the Indian Ocean Dipole (IOD) "
        "and Madden–Julian Oscillation (MJO); any single event can differ. SST "
        "anomalies are ERSSTv5 (2°×2°, 60°S to 60°N) vs a 1991–2020 climatology, a different "
        "baseline than the ONI, so the Niño-3.4 box value here won't exactly "
        f"equal the ONI.<br><br>{emdat_txt}</div>")

    return pn.Column(
        header, pn.Spacer(height=8), controls,
        pn.Spacer(height=8), map_card, pn.Spacer(height=8), note, keeper,
        styles={"background": COLORS["bg"], "padding": "22px",
                "min-height": "100vh", "max-width": "1500px", "margin": "0 auto"})


build_app().servable(title="Global Map")
