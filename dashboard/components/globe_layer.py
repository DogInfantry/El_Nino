"""Global SST-anomaly map with ENSO teleconnection zones (Plotly).

Two views of one ERSSTv5 anomaly field: a Pacific-centred contour plane, and an
orthographic globe turned to face the Pacific. The plane is ``go.Contour`` rather than
the 11k-marker Scattergeo it replaced because the month player redraws it every step:
about 60 ms in the browser against 240 ms. Neither uses WebGL, so both export through
kaleido and can be checked headless.

Teleconnection zones are *probabilistic tendencies* (modulated by IOD/MJO), not
guarantees, and describe El Niño only — the page draws them for El Niño months alone.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from theme import COLORS, FONT_FAMILY  # noqa: E402

# Niño-3.4 region: 5°S–5°N, 170°W–120°W.
NINO34_BOX = dict(lat0=-5, lat1=5, lon0=-170, lon1=-120)

# Canonical El Niño teleconnection tendencies (approximate bounding regions).
TELECONNECTIONS: list[dict] = [
    {"name": "Maritime Continent / Indonesia, drought", "impact": "dry",
     "lat0": -10, "lat1": 7, "lon0": 95, "lon1": 140},
    {"name": "E Australia, drought", "impact": "dry",
     "lat0": -38, "lat1": -15, "lon0": 140, "lon1": 154},
    {"name": "Southern Africa, drought", "impact": "dry",
     "lat0": -30, "lat1": -10, "lon0": 20, "lon1": 40},
    {"name": "Amazon / NE Brazil, drought", "impact": "dry",
     "lat0": -10, "lat1": 5, "lon0": -70, "lon1": -45},
    {"name": "India, weak monsoon", "impact": "dry",
     "lat0": 8, "lat1": 28, "lon0": 70, "lon1": 88},
    {"name": "Peru / Ecuador coast, flooding", "impact": "wet",
     "lat0": -12, "lat1": 2, "lon0": -82, "lon1": -72},
    {"name": "S Brazil / Uruguay / N Argentina, wet", "impact": "wet",
     "lat0": -35, "lat1": -20, "lon0": -62, "lon1": -48},
    {"name": "Horn of Africa, wet (short rains)", "impact": "wet",
     "lat0": -3, "lat1": 12, "lon0": 38, "lon1": 51},
    {"name": "US Gulf Coast / California, wet", "impact": "wet",
     "lat0": 28, "lat1": 38, "lon0": -122, "lon1": -82},
]

IMPACT_COLORS = {"dry": COLORS["el_nino"], "wet": COLORS["la_nina"]}
LAND = "#222838"

# Fixed for every month and for the difference view, so two frames can be compared by
# colour. At ±2.5 °C three quarters of the Niño-3.4 box was one flat maroon in Nov 2026.
SST_LIMIT = 5.0

# The plane runs east from 20°E, a seam that splits neither the Pacific nor the Americas.
_WEST = 20
LATS = np.arange(-60, 61, 2)
LONS = np.arange(_WEST, _WEST + 360, 2)


def plane_lon(lon: float) -> float:
    """Longitude in −180..180 → the plane's 20..380 axis."""
    return _WEST + (lon - _WEST) % 360


def sst_field(grid: pd.DataFrame, month: str) -> np.ndarray:
    """One month of the cache as a (lat, lon) array in °C, NaN over land."""
    z = np.full((LATS.size, LONS.size), np.nan)
    rows = np.searchsorted(LATS, grid["lat"])
    cols = (((grid["lon"] - _WEST) % 360) // 2).astype(int)
    z[rows, cols] = grid[month].to_numpy() / 10.0
    return z


def _colorbar(title: str) -> dict:
    lim = int(SST_LIMIT)
    ticks = [-lim, -3, -1, 0, 1, 3, lim]
    text = [f"≤−{lim}", "−3", "−1", "0", "+1", "+3", f"≥+{lim}"]
    return dict(title=dict(text=title, font=dict(color=COLORS["muted"], size=12)),
                thickness=12, len=0.86, tickvals=ticks, ticktext=text,
                tickfont=dict(color=COLORS["text"], size=11))


def _plane(z: np.ndarray, show_zones: bool, bar_title: str) -> go.Figure:
    # Repeat the first column at the far edge so the field closes at 20°E.
    fig = go.Figure(go.Contour(
        x=np.append(LONS, _WEST + 360), y=LATS, z=np.hstack([z, z[:, :1]]), colorscale="RdBu", reversescale=True,
        zmin=-SST_LIMIT, zmax=SST_LIMIT, line_width=0,
        contours=dict(start=-SST_LIMIT, end=SST_LIMIT, size=0.5),
        colorbar=_colorbar(bar_title), name="",
        hovertemplate="%{z:.1f} °C<extra></extra>"))

    zones = TELECONNECTIONS if show_zones else []
    for zone in zones:
        fig.add_shape(type="rect", x0=plane_lon(zone["lon0"]), x1=plane_lon(zone["lon1"]),
                      y0=zone["lat0"], y1=zone["lat1"],
                      line=dict(color=IMPACT_COLORS[zone["impact"]], width=2, dash="dash"))
    if zones:
        # "dry"/"wet" in words too: the box colours double as the SST scale's colours.
        fig.add_trace(go.Scatter(
            x=[(plane_lon(t["lon0"]) + plane_lon(t["lon1"])) / 2 for t in zones],
            y=[(t["lat0"] + t["lat1"]) / 2 for t in zones],
            mode="text", text=[t["impact"] for t in zones],
            hovertext=[t["name"] for t in zones], hovertemplate="%{hovertext}<extra></extra>",
            textfont=dict(color=COLORS["text"], size=12, shadow="0 0 4px #000, 0 0 4px #000"),
            showlegend=False))

    b = NINO34_BOX
    fig.add_shape(type="rect", x0=plane_lon(b["lon0"]), x1=plane_lon(b["lon1"]),
                  y0=b["lat0"], y1=b["lat1"], line=dict(color=COLORS["teal"], width=2.5))

    fig.update_xaxes(range=[_WEST, _WEST + 360], constrain="domain", showgrid=False,
                     zeroline=False, tickvals=[60, 120, 180, 240, 300, 360],
                     ticktext=["60°E", "120°E", "180°", "120°W", "60°W", "0°"])
    fig.update_yaxes(range=[-60, 60], scaleanchor="x", constrain="domain", showgrid=False,
                     zeroline=False, tickvals=[-60, -30, 0, 30, 60],
                     ticktext=["60°S", "30°S", "Eq", "30°N", "60°N"])
    fig.update_layout(plot_bgcolor=LAND, margin=dict(l=48, r=10, t=40, b=30))
    return fig


def _globe(z: np.ndarray, show_zones: bool, bar_title: str) -> go.Figure:
    rows, cols = np.where(~np.isnan(z))
    values = z[rows, cols]
    fig = go.Figure(go.Scattergeo(
        lon=LONS[cols], lat=LATS[rows], mode="markers", name="",
        marker=dict(size=11, color=values, colorscale="RdBu", reversescale=True,
                    cmin=-SST_LIMIT, cmax=SST_LIMIT, line=dict(width=0),
                    colorbar=_colorbar(bar_title)),
        hovertemplate="%{marker.color:.1f} °C<extra></extra>", showlegend=False))
    boxes = [(t, IMPACT_COLORS[t["impact"]], t["name"])
             for t in (TELECONNECTIONS if show_zones else [])]
    for box, color, name in [*boxes, (NINO34_BOX, COLORS["teal"], "Niño-3.4 box")]:
        fig.add_trace(go.Scattergeo(
            lon=[box["lon0"], box["lon1"], box["lon1"], box["lon0"], box["lon0"]],
            lat=[box["lat0"], box["lat0"], box["lat1"], box["lat1"], box["lat0"]],
            mode="lines", line=dict(color=color, width=2.4), name=name,
            hoverinfo="name", showlegend=False))
    fig.update_geos(
        projection_type="orthographic", projection_rotation=dict(lon=-150, lat=0),
        bgcolor="rgba(0,0,0,0)", showland=True, landcolor=LAND,
        showocean=True, oceancolor="#070a12", showlakes=False, showframe=False,
        showcoastlines=True, coastlinecolor="rgba(138,148,166,0.55)")
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0))
    return fig


def build_sst_map(z: np.ndarray, *, globe: bool = False, show_zones: bool = True,
                  title: str = "", bar_title: str = "SST anom (°C)",
                  phone: bool = False) -> go.Figure:
    """Draw one field from :func:`sst_field`, or the difference of two.

    On a phone the plane crops to the tropical Pacific, since 360° across 340 px would
    leave the Niño-3.4 box a sliver, and the colour bar moves underneath.
    """
    fig = (_globe if globe else _plane)(z, show_zones, bar_title)
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", height=520,
        font=dict(family=FONT_FAMILY, color=COLORS["text"]),
        title=dict(text=title, x=0.01, y=0.98, yanchor="top", font=dict(size=17)),
        # Constant, so a zoom survives the next month instead of snapping back.
        uirevision="globe" if globe else "plane")
    if phone:
        fig.update_layout(height=400 if globe else 330, dragmode=False,
                          margin=dict(l=4, r=4, t=64, b=62),
                          title=dict(text=title.replace("  ·  ", "<br>", 1), font_size=13, y=0.95))
        scale = fig.data[0].marker if globe else fig.data[0]
        scale.colorbar.update(orientation="h", y=-0.06, yanchor="top", x=0.5,
                              len=0.95, title=None)
        if globe:
            fig.data[0].marker.size = 7
        else:
            fig.update_xaxes(range=[130, 290])
            fig.update_yaxes(range=[-50, 50], showticklabels=False)
    return fig
