"""Causation Explorer — Granger + CCM, lag- and convergence-resolved.

Run with::

    panel serve dashboard/pages/05_causation.py --show

For a chosen commodity, this page runs two causal tests live against the ONI:
  * Granger causality across lags 0–24 (linear) — bars of -log10(p) with a
    significance line, both directions.
  * Convergent Cross Mapping (nonlinear) — cross-map skill (rho) vs library
    size; a rising/converging curve in one direction is the causal signature.
A plain-language verdict combines the two, with explicit caveats.

Requires the Phase-1 caches (oni.parquet, commodities.parquet).
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import panel as pn
import plotly.graph_objects as go

_PAGE_DIR = Path(__file__).resolve().parent
_DASH_DIR = _PAGE_DIR.parent
_ROOT = _DASH_DIR.parent
for p in (_DASH_DIR, _ROOT / "data" / "process", _ROOT / "data" / "ingest"):
    sys.path.insert(0, str(p))

from theme import COLORS, CACHE_DIR, load_commodities, load_oni, setup_page, style_figure, url_keeper, url_pick  # noqa: E402
from pink_sheet import FOCUS_COMMODITIES  # noqa: E402
from granger_ccm import analyze  # noqa: E402
from landing_causation import ALPHA as SURROGATE_ALPHA  # noqa: E402
from positioning import VERDICT_KEY  # noqa: E402

RAW_CSS = f"""
.enso-verdict {{ font-size: 15px; line-height: 1.5; }}
"""

setup_page("plotly", css=RAW_CSS)

ONI = load_oni().set_index("date")["oni"].astype(float).asfreq("MS")
COMM = load_commodities()
VERDICTS = pd.read_parquet(CACHE_DIR / "landing_verdicts.parquet")
ALL_COMMODITIES = sorted(COMM["commodity"].unique())


def _commodity_series(name: str) -> pd.Series:
    return (
        COMM[COMM["commodity"] == name]
        .set_index("date")["price"].astype(float).asfreq("MS")
    )


def build_granger_chart(g_fwd: pd.DataFrame, g_rev: pd.DataFrame, name: str,
                        alpha: float) -> go.Figure:
    """-log10(p) by lag for both directions, with a significance line."""
    thresh = -np.log10(alpha)
    fwd = g_fwd.copy()
    fwd["nlp"] = -np.log10(fwd["p_value"].clip(lower=1e-12))
    rev = g_rev.copy()
    rev["nlp"] = -np.log10(rev["p_value"].clip(lower=1e-12))

    colors = [COLORS["teal"] if v >= thresh else "rgba(138,148,166,0.5)"
              for v in fwd["nlp"]]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=fwd["lag"], y=fwd["nlp"], marker_color=colors,
                         name=f"ONI → {name}",
                         hovertemplate="%{y:.2f}"))
    fig.add_trace(go.Scatter(x=rev["lag"], y=rev["nlp"], mode="lines+markers",
                             line=dict(color=COLORS["el_nino"], width=1.6),
                             marker=dict(size=4), name=f"{name} → ONI (reverse)",
                             hovertemplate="%{y:.2f}"))
    fig.add_hline(y=thresh, line=dict(color=COLORS["text"], width=1, dash="dash"),
                  annotation_text=f"p = {alpha:g}", annotation_position="top right",
                  annotation_font_color=COLORS["muted"], annotation_font_size=10)
    style_figure(fig, height=340, margin=dict(l=60, r=30, t=46, b=84),
        title=dict(text="Granger causality by lag", font=dict(size=15)),
        yaxis=dict(title="-log10(p-value)", gridcolor="rgba(138,148,166,0.12)"),
        xaxis=dict(title="Lag (months)", dtick=2),
        legend=dict(orientation="h", yanchor="top", y=-0.3, x=0))
    return fig


def build_ccm_chart(ccm: pd.DataFrame, name: str) -> go.Figure:
    """rho vs library size for both directions (convergence = causation)."""
    fig = go.Figure()
    spec = {"ONI->target": (f"ONI → {name}", COLORS["teal"]),
            "target->ONI": (f"{name} → ONI", COLORS["el_nino"])}
    for direction, (label, color) in spec.items():
        grp = ccm[ccm["direction"] == direction].sort_values("lib_size")
        fig.add_trace(go.Scatter(x=grp["lib_size"], y=grp["rho"], mode="lines+markers",
                                 line=dict(color=color, width=2.4), name=label,
                                 hovertemplate="ρ %{y:.2f}"))
    style_figure(fig, height=340, margin=dict(l=60, r=30, t=46, b=84),
        title=dict(text="Convergent Cross Mapping, skill vs library size", font=dict(size=15)),
        yaxis=dict(title="Cross-map skill ρ", gridcolor="rgba(138,148,166,0.12)"),
        xaxis=dict(title="Library size (months)"),
        legend=dict(orientation="h", yanchor="top", y=-0.3, x=0))
    return fig


def _tested_verdict(name: str) -> pd.Series | None:
    """The surrogate-tested verdict for a commodity, or None if the desk never tested it."""
    rows = VERDICTS[VERDICTS["commodity"] == VERDICT_KEY.get(name)]
    return None if rows.empty else rows.iloc[0]


def _verdict(g_fwd, ccm, name, alpha) -> str:
    """Tested verdict first, live reading second.

    The live Granger + CCM pass has no surrogate null, and used to headline "Evidence
    supports ONI → Wheat" over a link the desk's own test rejects (p = 0.42). It is still
    shown, labelled as exploratory, because the charts below it are what it describes.
    """
    sig = int((g_fwd["p_value"] < alpha).sum())
    fwd = ccm[ccm["direction"] == "ONI->target"].sort_values("lib_size")["rho"]
    rev = ccm[ccm["direction"] == "target->ONI"].sort_values("lib_size")["rho"]
    converges = (len(fwd) > 1 and (fwd.iloc[-1] - fwd.iloc[0]) > 0.03
                 and fwd.iloc[-1] > rev.iloc[-1])
    n_lags = len(g_fwd)
    live = (f"Granger significant at {sig}/{n_lags} lags; CCM cross-map skill "
            f"{'rises with library size and exceeds the reverse' if converges else 'does not converge forward'}.")

    tested = _tested_verdict(name)
    if tested is None:
        head, color = f"ONI → {name}: UNTESTED", COLORS["neutral"]
        gate = ("The desk has not run the surrogate test on this commodity, so nothing on "
                "this page is a causal claim.")
    else:
        passed = tested["cls"] in ("causal", "mod")
        head = f"ONI → {name}: {tested['verdict']}"
        color = COLORS["teal"] if passed else COLORS["amber"]
        beats = tested["ccm_p"] < SURROGATE_ALPHA
        gate = (f"Tested against {int(tested['n_surrogates'])} phase-randomized surrogates: "
                f"p = {tested['ccm_p']:.3f}, which "
                f"{'clears' if beats else 'does not clear'} {SURROGATE_ALPHA:g}.")
        if beats and not passed:
            gate += (f" Granger fires at {int(tested['granger_sig'])} of 24 lags in that "
                     f"run, and the desk asks for both, so the verdict is {tested['verdict']}.")
    return (f"<div class='enso-verdict'><b style='color:{color};font-size:17px'>"
            f"{head}</b><br><span style='color:{COLORS['text']}'>{gate}</span><br>"
            f"<span style='color:{COLORS['muted']}'><b>Live charts below, exploratory, no "
            f"surrogate test:</b> {live}</span></div>")


@lru_cache(maxsize=32)
def _analysis(name: str, maxlag: int) -> dict:
    """The live Granger + CCM pass, about 0.3 s. Changing α alone need not repeat it."""
    return analyze(ONI, _commodity_series(name), maxlag=maxlag, mode="detrend")


def build_panels(name: str, maxlag: int, alpha: float):
    res = _analysis(name, maxlag)
    g_fwd, g_rev, ccm = (res["granger_oni_to_target"],
                         res["granger_target_to_oni"], res["ccm"])
    verdict = pn.pane.HTML(_verdict(g_fwd, ccm, name, alpha), css_classes=["enso-card"])
    granger = pn.pane.Plotly(build_granger_chart(g_fwd, g_rev, name, alpha),
                             config={"displayModeBar": "hover"}, sizing_mode="stretch_width")
    ccm_fig = pn.pane.Plotly(build_ccm_chart(ccm, name),
                             config={"displayModeBar": "hover"}, sizing_mode="stretch_width")
    return pn.Column(
        verdict, pn.Spacer(height=8),
        pn.Row(pn.Column(granger, css_classes=["enso-card"]),
               pn.Column(ccm_fig, css_classes=["enso-card"])))


def _survivors() -> str:
    n = int(VERDICTS["cls"].isin(("causal", "mod")).sum())
    return str(n) if n else "none"


def build_app() -> pn.viewable.Viewable:
    header = pn.pane.HTML(
        "<div><p class='enso-title'>🔗 Causation Explorer</p>"
        "<p class='enso-subtitle'>Granger causality + Convergent Cross Mapping · "
        f"ONI vs commodity prices · index: <b style='color:{COLORS['teal']}'>ONI</b></p></div>")

    lags, alphas = range(6, 25), [0.10, 0.05, 0.01]
    commodity = pn.widgets.Select(name="Commodity",
                                  value=url_pick("commodity", {c: c for c in ALL_COMMODITIES},
                                                 "Wheat, US HRW"),
                                  options=ALL_COMMODITIES, sizing_mode="stretch_width")
    maxlag = pn.widgets.IntSlider(name="Max Granger lag (months)", start=6, end=24,
                                  value=url_pick("lag", {str(n): n for n in lags}, 24),
                                  sizing_mode="stretch_width")
    alpha = pn.widgets.Select(name="Significance α",
                              value=url_pick("alpha", {str(a): a for a in alphas}, 0.05),
                              options=alphas, width=140)
    keeper = url_keeper(commodity=(commodity, "value", str),
                        lag=(maxlag, "value_throttled", str), alpha=(alpha, "value", str))
    controls = pn.Column(commodity, pn.Row(maxlag, alpha), css_classes=["enso-card"])

    panels = pn.bind(build_panels, name=commodity, maxlag=maxlag.param.value_throttled, alpha=alpha)

    note = pn.pane.HTML(
        "<div class='enso-note'><b>Reading this honestly.</b> Series are linearly "
        "detrended (not differenced) to preserve the low-frequency ENSO signal; "
        "they remain autocorrelated, so <b>Granger over-detects</b>: note how the "
        "reverse direction (commodity → ONI) is often 'significant' too, which is "
        "physically implausible. <b>CCM is more discriminating</b>: genuine "
        "causation shows cross-map skill that <i>rises and converges</i> with "
        "library size in one direction only. This live explorer does <b>not</b> run "
        "phase-randomized <b>surrogate</b> significance, because 500 extra cross-map "
        "passes per commodity is a precompute cost rather than a page-load cost, so "
        "the charts are exploratory. The verdict above them is the tested one, and "
        f"{_survivors()} of {len(VERDICTS)} tested ONI→price links currently pass the full "
        "test (surrogate null and Granger together). "
        "Correlation ≠ causation; teleconnections "
        "are probabilistic and modulated by IOD/MJO.</div>")

    return pn.Column(
        header, pn.Spacer(height=8), controls, pn.Spacer(height=8),
        panels, pn.Spacer(height=8), note, keeper,
        styles={"background": COLORS["bg"], "padding": "22px",
                "min-height": "100vh", "max-width": "1500px", "margin": "0 auto"})


build_app().servable(title="Causation Explorer")
