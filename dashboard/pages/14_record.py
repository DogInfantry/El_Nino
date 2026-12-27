"""Track Record — every call the desk has committed, scored against what happened.

Run with::

    panel serve dashboard/pages/14_record.py --show

Reads the two append-only files written by ``data/process/track_record.py``, whose
docstring holds the rules. Every sentence with a number in it is computed here: a track
record with a typed headline would be the first thing to go stale in the flattering
direction.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import panel as pn
import plotly.graph_objects as go

_PAGE_DIR = Path(__file__).resolve().parent
_DASH_DIR = _PAGE_DIR.parent
_ROOT = _DASH_DIR.parent
for p in (_DASH_DIR, _ROOT / "data" / "process"):
    sys.path.insert(0, str(p))

from theme import COLORS, load_oni, load_phases, setup_page, style_figure  # noqa: E402
from track_record import (  # noqa: E402
    CALLS, OUTCOMES, PRICE_HORIZON_MONTHS, load, oni_summary, scored,
)

REPO = "https://github.com/DogInfantry/El_Nino"
LOOSER_TEST_UNTIL = pd.Timestamp("2026-08-07")  # commit 7ed5cc3 added the surrogate null
HEADLINE = "Ensemble"  # the model the rest of the desk quotes

RAW_CSS = f"""
.rec-lead {{ font-size:16px; line-height:1.55; color:{COLORS['text']}; }}
.rec-sub {{ font-size:12.5px; line-height:1.55; color:{COLORS['muted']}; margin-top:8px; }}
.rec-tiles {{ display:grid; grid-template-columns:repeat(4,1fr); gap:12px; }}
.rec-tiles .k {{ font-size:12px; color:{COLORS['muted']}; }}
.rec-tiles .v {{ font-size:26px; font-weight:800; line-height:1.15; margin:4px 0; }}
.rec-tiles .d {{ font-size:12px; color:{COLORS['muted']}; line-height:1.4; }}
.rec-h {{ font-size:15px; font-weight:700; color:{COLORS['text']}; margin-bottom:8px; }}
.rec-scroll {{ overflow-x:auto; }}
table.rec {{ width:100%; border-collapse:collapse; font-size:12.5px; }}
table.rec th {{ text-align:left; font-size:11px; color:{COLORS['muted']}; font-weight:600;
  padding:7px 9px; border-bottom:1px solid rgba(138,148,166,0.25); white-space:nowrap; }}
table.rec td {{ padding:7px 9px; border-bottom:1px solid rgba(138,148,166,0.09);
  color:{COLORS['text']}; white-space:nowrap; }}
table.rec td.n, table.rec th.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
.wait {{ color:{COLORS['muted']}; }}
.rec-links a, table.rec a {{ color:{COLORS['teal']}; }}
@media (max-width:768px) {{ .rec-tiles {{ grid-template-columns:1fr 1fr; }}
  .rec-tiles .v {{ font-size:21px; }} }}
"""

setup_page("plotly", css=RAW_CSS)


def _num(v: float, digits: int = 2) -> str:
    return f"{v:+.{digits}f}".replace("-", "−")


def _link(source: str) -> str:
    """Proof of when a call was made: its commit, or the file's line-by-line history."""
    if source.startswith("git:"):
        commit = source[4:]
        return f"<a href='{REPO}/commit/{commit}' target='_blank'>{commit}</a>"
    return f"<a href='{REPO}/blame/master/data/cache/{CALLS}' target='_blank'>history</a>"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def lead(s: dict | None, events: int) -> str:
    """The page's first sentence, whichever way the record points."""
    if s is None:
        return "<div class='rec-lead'>No forecast has reached its month yet.</div>"
    if s["low"] == s["n"]:
        side = f"too low <b>every time</b>, {_count(s['n'], 'result')} out of {s['n']}"
    elif s["low"] == 0:
        side = f"too high <b>every time</b>, {_count(s['n'], 'result')} out of {s['n']}"
    else:
        side = f"too low in {s['low']} of {_count(s['n'], 'result')}"
    better = s["miss"] < s["no_change"]
    return (
        f"<div class='rec-lead'>The desk's ONI forecast has been {side}. It missed by "
        f"<b>{s['miss']:.2f} °C</b> on average, which is {'better' if better else 'worse'} "
        f"than assuming no change ({s['no_change']:.2f} °C).</div>"
        f"<div class='rec-sub'>That is {_count(s['n'], 'result')} from only "
        f"<b>{_count(s['forecasts'], 'separate forecast')}</b>, covering "
        f"{_count(s['months'], 'month')} of {_count(events, 'ENSO event')}. Results from one "
        "forecast rise and fall together, so read this as an early sign, not a verdict on "
        "the model.</div>")


def tiles(s: dict) -> str:
    cells = [
        ("Average miss", f"{s['miss']:.2f} °C", f"no change would miss by {s['no_change']:.2f} °C",
         COLORS["teal"] if s["miss"] < s["no_change"] else COLORS["el_nino"]),
        ("Lean", f"{_num(s['bias'])} °C",
         "forecasts run low" if s["bias"] < 0 else "forecasts run high", COLORS["amber"]),
        ("Inside the 90% range", f"{s['inside']} of {s['n']}",
         f"about {0.9 * s['n']:.0f} expected if the range were right",
         COLORS["teal"] if s["inside"] >= 0.8 * s["n"] else COLORS["el_nino"]),
        ("Separate forecasts", str(s["forecasts"]), "one for each new month of data",
         COLORS["text"]),
    ]
    return "<div class='rec-tiles'>" + "".join(
        f"<div class='enso-card'><div class='k'>{k}</div><div class='v' style='color:{c}'>{v}"
        f"</div><div class='d'>{d}</div></div>" for k, v, d, c in cells) + "</div>"


def build_paths_chart(rows: pd.DataFrame) -> go.Figure:
    """Each committed forecast as its own line, against the ONI that followed."""
    oni = load_oni().dropna(subset=["oni"])
    calls = rows[(rows["kind"] == "oni") & (rows["model"] == HEADLINE)]
    first = calls["origin"].min() - pd.DateOffset(months=6)
    fig = go.Figure()
    origins = sorted(calls["origin"].unique())
    for i, origin in enumerate(origins):
        c = calls[calls["origin"] == origin].sort_values("target")
        newest = i == len(origins) - 1
        if newest:
            for bound, fill in (("upper", None), ("lower", "tonexty")):
                fig.add_trace(go.Scatter(
                    x=c["target"], y=c[bound], mode="lines", line=dict(width=0), fill=fill,
                    fillcolor="rgba(0,212,180,0.10)", hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(
            x=pd.concat([pd.Series([origin]), c["target"]]),
            y=pd.concat([pd.Series([c["baseline"].iloc[0]]), c["value"]]), mode="lines",
            name=f"made {c['made_on'].iloc[0]:%b %Y}",
            line=dict(color=COLORS["teal"], width=2.4 if newest else 1.6,
                      dash="solid" if newest else "dot"),
            opacity=1.0 if newest else 0.45 + 0.4 * i / max(len(origins) - 1, 1),
            hovertemplate="%{y:.2f} °C"))
    seen = oni[oni["date"] >= first]
    fig.add_trace(go.Scatter(x=seen["date"], y=seen["oni"], mode="lines+markers",
                             name="what happened", line=dict(color=COLORS["text"], width=3),
                             marker=dict(size=5), hovertemplate="%{y:.2f} °C"))
    fig.add_hline(y=0.5, line=dict(color="rgba(138,148,166,0.4)", width=1, dash="dot"),
                  annotation_text="El Niño +0.5", annotation_position="top left",
                  annotation_font_color=COLORS["muted"], annotation_font_size=10)
    return style_figure(
        fig, height=430, margin=dict(l=60, r=30, t=50, b=80),
        title=dict(text="Every forecast, against what happened", font=dict(size=16)),
        yaxis=dict(title="ONI (°C)"), xaxis=dict(hoverformat="%b %Y"),
        legend=dict(orientation="h", yanchor="top", y=-0.12, x=0))


def model_table(rows: pd.DataFrame) -> str:
    body = ""
    for model in ("Ensemble", "SARIMA", "LSTM"):
        s = oni_summary(rows[rows["model"] == model])
        if s:
            body += (f"<tr><td>{model}</td><td class='n'>{s['miss']:.2f}</td>"
                     f"<td class='n'>{_num(s['bias'])}</td>"
                     f"<td class='n'>{s['inside']} of {s['n']}</td></tr>")
            no_change = s["no_change"]
    if not body:
        return ""
    body += f"<tr><td>No change</td><td class='n'>{no_change:.2f}</td><td></td><td></td></tr>"
    return ("<div class='rec-h'>By model</div><div class='rec-scroll'><table class='rec'>"
            "<tr><th>Model</th>"
            "<th class='n'>Average miss °C</th><th class='n'>Lean °C</th>"
            f"<th class='n'>Inside range</th></tr>{body}</table></div>")


def oni_table(rows: pd.DataFrame) -> str:
    calls = rows[(rows["kind"] == "oni") & (rows["model"] == HEADLINE)]
    done = calls[calls["actual"].notna()].sort_values(["made_on", "target"], ascending=False)
    body = "".join(
        f"<tr><td>{r.made_on:%d %b %Y}</td><td>{r.target:%b %Y}</td>"
        f"<td class='n'>{_num(r.value)}</td><td class='n'>{_num(r.lower)} to {_num(r.upper)}</td>"
        f"<td class='n'>{_num(r.actual)}</td><td class='n'>{_num(r.miss)}</td>"
        f"<td>{'inside' if r.inside else 'outside'}</td><td>{_link(r.source)}</td></tr>"
        for r in done.itertuples())
    waiting = calls["actual"].isna().sum()
    return (f"<div class='rec-h'>Settled ONI forecasts ({HEADLINE})</div><div class='rec-scroll'>"
            "<table class='rec'><tr><th>Made</th><th>For</th><th class='n'>Forecast</th>"
            "<th class='n'>90% range</th><th class='n'>Happened</th><th class='n'>Miss</th>"
            f"<th>Range</th><th>Proof</th></tr>{body}</table></div>"
            f"<div class='rec-sub'>{_count(int(waiting), 'more monthly forecast')} "
            f"{'is' if waiting == 1 else 'are'} waiting for "
            f"{'its month' if waiting == 1 else 'their months'}.</div>")


def price_lead(calls: pd.DataFrame) -> str:
    """What the price side can claim so far, which at first is nothing."""
    done = calls[calls["actual"].notna()]
    real = calls[calls["model"] != "WATCH"]
    text = (f"The desk leans up or down on each commodity, then holds the call back as WATCH "
            f"unless the link passes its causal test. Each lean is checked against the price "
            f"{PRICE_HORIZON_MONTHS} months on, to see whether holding back was right. ")
    if len(real):
        named = " and ".join(real["subject"].str.split(",").str[0].str.lower().unique())
        when = " and ".join(sorted({f"{d:%B %Y}" for d in real["made_on"]}))
        text += (f"{_count(len(real), 'call')} went out as more than a WATCH, on {named} in "
                 f"{when}. ")
        if (real["made_on"] <= LOOSER_TEST_UNTIL).any():
            text += ("The August 2026 ones passed the looser test then in use, which the "
                     "current one replaced later the same day. ")
    if done.empty:
        return text + f"<b>None has settled yet.</b> The first are due for {calls['target'].min():%B %Y}."
    held = done[done["model"] == "WATCH"]
    text += f"<b>{int(done['right'].sum())} of {len(done)}</b> leans turned out right"
    if len(held):
        text += f"; among those held back as WATCH, {int(held['right'].sum())} of {len(held)}"
    return text + ". Half right is what guessing gives."


def price_table(rows: pd.DataFrame) -> str:
    calls = rows[rows["kind"] == "price"].sort_values(["made_on", "subject"],
                                                      ascending=[False, True])
    if calls.empty:
        return ""
    body = ""
    for r in calls.itertuples():
        if pd.isna(r.actual):
            result = f"<td class='n wait'>due {r.target:%b %Y}</td><td class='wait'>waiting</td>"
        else:
            result = (f"<td class='n'>{_num(100 * r.move, 0)}%</td>"
                      f"<td>{'right' if r.right else 'wrong'}</td>")
        body += (f"<tr><td>{r.made_on:%d %b %Y}</td><td>{r.subject}</td><td>{r.model}</td>"
                 f"<td>{'up' if r.value > 0 else 'down'}</td><td class='n'>{r.baseline:,.2f}</td>"
                 f"{result}<td>{_link(r.source)}</td></tr>")
    return ("<div class='rec-h'>Price leans</div>"
            f"<div class='rec-sub' style='margin:0 0 10px'>{price_lead(calls)}</div>"
            "<div class='rec-scroll'><table class='rec'><tr><th>Made</th><th>Commodity</th>"
            "<th>Shown as</th><th>Lean</th><th class='n'>Price then</th>"
            f"<th class='n'>Move after {PRICE_HORIZON_MONTHS} months</th><th>Result</th>"
            f"<th>Proof</th></tr>{body}</table></div>")


def build_app() -> pn.viewable.Viewable:
    rows = scored(load(CALLS), load(OUTCOMES))
    ours = rows[rows["model"] == HEADLINE]
    s = oni_summary(ours)
    settled = ours.loc[ours["actual"].notna(), "target"]
    phases = load_phases()
    events = phases.loc[phases["date"].isin(settled), "event_id"].nunique()
    recovered = rows.loc[rows["source"].str.startswith("git:"), "origin"].nunique()

    header = pn.pane.HTML(
        "<div><p class='enso-title'>📒 Track Record</p>"
        "<p class='enso-subtitle'>What the desk said, when it said it, and what then "
        "happened</p></div>")
    rules = pn.pane.HTML(
        "<div class='enso-note rec-links'><b>How this is kept honest.</b> Entries are only ever "
        "added, never changed, and a test fails if one is. Only the first forecast from each new "
        "month of data counts. Months whose ONI was already public are left out. Results use the "
        "first ONI value the desk saw, because NOAA revises them later. "
        f"The first {_count(recovered, 'forecast')} came before this page existed: they were "
        "recovered from this project's own history, where each had been committed on the date "
        "shown. From August to October 2026 a fault kept the desk on May's ONI, so no new "
        "forecast was made in those months. "
        f"Check it yourself: <a href='{REPO}/blob/master/data/cache/{CALLS}' target='_blank'>"
        f"calls</a>, <a href='{REPO}/blob/master/data/cache/{OUTCOMES}' target='_blank'>"
        f"outcomes</a>, <a href='{REPO}/blob/master/data/process/track_record.py' "
        "target='_blank'>scoring code</a>. Not investment advice.</div>")

    def card(html: str) -> pn.pane.HTML:
        return pn.pane.HTML(f"<div class='enso-card'>{html}</div>")

    parts = [header, card(lead(s, events))]
    if s:
        parts.append(pn.pane.HTML(tiles(s)))
    parts += [
        pn.Column(pn.pane.Plotly(build_paths_chart(rows), config={"displayModeBar": "hover"},
                                 sizing_mode="stretch_width"), css_classes=["enso-card"]),
        card(oni_table(rows)), card(model_table(rows)) if s else None,
        card(price_table(rows)), rules]
    return pn.Column(
        *[p for p in parts if p is not None],
        styles={"background": COLORS["bg"], "padding": "22px", "min-height": "100vh",
                "max-width": "1180px", "margin": "0 auto"})


build_app().servable(title="Track Record")
