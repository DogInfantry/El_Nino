"""Unit tests for the pure (network-free) core logic.

Run either way::

    python tests/test_core.py        # no extra deps
    pytest tests/test_core.py        # if pytest installed
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "data" / "process"))
sys.path.insert(0, str(_ROOT / "data" / "ingest"))
sys.path.insert(0, str(_ROOT / "forecasting" / "verification"))

from enso_phase_labeler import (  # noqa: E402
    classify_intensity,
    event_summary,
    label_phases,
    simple_phase,
)
from lag_correlator import (  # noqa: E402
    detrend,
    lagged_cross_correlation,
)
from granger_ccm import ccm_convergence  # noqa: E402
from weekly_nino34 import parse_weekly  # noqa: E402
from source_registry import Source, _status  # noqa: E402
from climate_indices import parse_cpc_soi, parse_dmi_csv, parse_psl_data  # noqa: E402
from analogs import (  # noqa: E402
    EXCLUDE_MONTHS,
    FORWARD_MONTHS,
    POINT_INDICES,
    find_analogs,
    state_matrix,
)
from exposure_index import EXPOSURE_VERSION, REGISTRY  # noqa: E402
from positioning import (  # noqa: E402
    DIVERGENCE_TOL,
    IMPACT_FLOOR,
    STANCE_VERSION,
    conviction,
    regime_label,
    stance,
)
from skill_metrics import acc, msss, rmse, skill_by_lead  # noqa: E402


def _seasons(values: list[float]) -> pd.DataFrame:
    """Build a minimal monthly ONI-like frame from a list of values."""
    dates = pd.date_range("2000-01-01", periods=len(values), freq="MS")
    return pd.DataFrame(
        {
            "date": dates,
            "season": [f"S{i}" for i in range(len(values))],
            "year": dates.year,
            "oni": values,
        }
    )


def test_simple_phase_thresholds() -> None:
    assert simple_phase(0.6) == "El Nino"
    assert simple_phase(-0.6) == "La Nina"
    assert simple_phase(0.3) == "Neutral"
    assert simple_phase(float("nan")) == "Neutral"


def test_classify_intensity_tiers() -> None:
    assert classify_intensity(0.7) == "Weak"
    assert classify_intensity(1.2) == "Moderate"
    assert classify_intensity(1.7) == "Strong"
    assert classify_intensity(2.3) == "Very Strong"


def test_event_requires_five_consecutive_seasons() -> None:
    # A 4-season warm run is NOT an event; a 5-season run IS.
    four = _seasons([0.6, 0.7, 0.8, 0.7, 0.1, 0.0])
    labeled4 = label_phases(four)
    assert (labeled4["phase_event"] == "El Nino").sum() == 0

    five = _seasons([0.6, 0.7, 0.8, 0.9, 0.7, 0.1])
    labeled5 = label_phases(five)
    assert (labeled5["phase_event"] == "El Nino").sum() == 5
    summary = event_summary(labeled5)
    assert len(summary) == 1
    assert summary.iloc[0]["phase"] == "El Nino"
    assert summary.iloc[0]["intensity"] == "Weak"  # peak 0.9


def test_detrend_removes_linear_trend() -> None:
    x = pd.Series(np.arange(100, dtype=float) * 2.0 + 5.0)
    d = detrend(x)
    assert abs(d.mean()) < 1e-9
    assert d.std() < 1e-6  # a pure line detrends to ~zero


def test_lagged_correlation_recovers_known_lag() -> None:
    rng = np.random.default_rng(0)
    idx = pd.date_range("1990-01-01", periods=240, freq="MS")
    driver = pd.Series(rng.standard_normal(240), index=idx)
    # target = driver delayed by 6 months -> peak |r| should be at lag 6.
    target = driver.shift(6) + rng.standard_normal(240) * 0.05
    ccf = lagged_cross_correlation(
        driver, target, max_lag=24, do_detrend=False
    )
    assert int(ccf.abs().idxmax()) == 6
    assert ccf.loc[6] > 0.9


def test_skill_metrics_basic() -> None:
    obs = [0.0, 1.0, 2.0, 3.0]
    perfect = [0.0, 1.0, 2.0, 3.0]
    assert rmse(obs, perfect) == 0.0
    assert acc(obs, perfect) == 1.0
    # A forecast equal to obs has MSSS = 1 vs a worse reference.
    worse = [1.0, 1.0, 1.0, 1.0]
    assert msss(obs, perfect, worse) == 1.0


def test_skill_by_lead_shape() -> None:
    bt = pd.DataFrame(
        {
            "lead": [1, 1, 2, 2],
            "actual": [0.5, 0.6, 0.7, 0.8],
            "pred": [0.5, 0.6, 0.65, 0.85],
            "persistence": [0.0, 0.0, 0.0, 0.0],
        }
    )
    sk = skill_by_lead(bt)
    assert list(sk["lead"]) == [1, 2]
    assert (sk["rmse"] >= 0).all()


def test_ccm_recovers_coupling_direction() -> None:
    # Build x -> y coupling: y depends on lagged x, x is independent.
    rng = np.random.default_rng(1)
    n = 400
    x = np.zeros(n)
    y = np.zeros(n)
    for t in range(1, n):
        x[t] = 0.7 * x[t - 1] + rng.standard_normal() * 0.3
        y[t] = 0.3 * y[t - 1] + 0.6 * x[t - 1] + rng.standard_normal() * 0.1
    idx = pd.date_range("1980-01-01", periods=n, freq="MS")
    driver, target = pd.Series(x, index=idx), pd.Series(y, index=idx)
    ccm = ccm_convergence(driver, target, E=3, tau=1, lib_steps=6)
    fwd = ccm[ccm["direction"] == "ONI->target"].sort_values("lib_size")["rho"]
    # x drives y, so y's manifold encodes x: forward cross-map (recovering the
    # driver from the target manifold) must achieve clear positive skill. (The
    # fwd>rev asymmetry only holds for *weak* coupling, so we don't assert it.)
    assert fwd.notna().all()
    assert fwd.iloc[-1] > 0.3


def test_weekly_nino34_parses_runtogether_negative() -> None:
    """A negative anomaly is glued to the SST ("26.8-0.1") in the CPC weekly file.

    That is the one case a naive ``str.split()`` gets wrong — it yields 7 fields
    instead of 8 and silently shifts every column. Header lines must be ignored.
    """
    text = (
        "Weekly SST data starts week centered on 2Sept1981\n"
        "                Nino1+2      Nino3        Nino34        Nino4\n"
        " Week          SST SSTA     SST SSTA     SST SSTA     SST SSTA\n"
        " 04MAR2026     27.6 1.0     27.0 0.2     26.8-0.1     28.2 0.1\n"
        " 22JUL2026     25.4 3.8     28.1 2.5     29.3 2.2     29.8 1.0\n"
    )
    df = parse_weekly(text)
    assert len(df) == 2, "header lines must not be parsed as data"
    assert df.iloc[0]["week_date"] == pd.Timestamp("2026-03-04")
    assert df.iloc[0]["nino34_anom"] == -0.1   # the run-together case
    assert df.iloc[0]["nino34_sst"] == 26.8
    assert df.iloc[1]["nino34_anom"] == 2.2


def test_stance_causal_gate_outranks_magnitude() -> None:
    """A WEAK or untested causal verdict is capped at WATCH however big the impact.

    This is the misattribution guard applied to the *prescription*. If it ever regresses,
    the desk starts issuing directional views on links CCM could not confirm.
    """
    assert stance(2.0, "weak") == ("● WATCH", "watch")
    assert stance(-2.0, "weak") == ("● WATCH", "watch")
    assert stance(2.0, "untested") == ("● WATCH", "watch")
    assert stance(2.0, "none") == ("● WATCH", "watch")
    # ...but a CAUSAL link must be allowed through. landing_causation emits "causal",
    # not "strong" — gating on the wrong literal silently muzzles the best links.
    assert stance(0.9, "causal")[0] == "▲ CONSTRUCTIVE"
    # A confirmed link still has to clear the noise floor.
    assert stance(IMPACT_FLOOR / 2, "mod") == ("● WATCH", "watch")
    # ...and only then does the sign of r_peak * state pick the direction.
    assert stance(0.9, "mod")[0] == "▲ CONSTRUCTIVE"
    assert stance(-0.9, "mod")[0] == "▼ CAUTIOUS"
    assert stance(float("nan"), "mod") == ("● WATCH", "watch")


def test_conviction_haircut_on_model_observation_split() -> None:
    """Models disagreeing with the observation costs a notch; bounds stay 1..4."""
    base = conviction(0.3, "mod", None)
    assert conviction(0.3, "mod", DIVERGENCE_TOL + 0.5) == base - 1
    assert conviction(0.3, "mod", DIVERGENCE_TOL - 0.5) == base   # inside tolerance
    assert conviction(5.0, "causal", None) == 4                   # capped
    assert conviction(0.0, "untested", 9.0) == 1                  # floored


def test_regime_label_flags_trajectory_from_weekly() -> None:
    """The ONI lags ~2.5 months; the live weekly says whether it is still moving."""
    when = pd.Timestamp("2026-05-01")
    assert regime_label(0.98, when) == "WEAK EL NIÑO · 2026"
    assert regime_label(0.98, when, weekly=2.15).endswith("STRENGTHENING")
    assert regime_label(0.98, when, weekly=1.0) == "WEAK EL NIÑO · 2026"  # gap < tol
    assert regime_label(-1.2, when, weekly=-2.4).startswith("MODERATE LA NIÑA")
    assert regime_label(0.1, when, weekly=0.2).startswith("NEUTRAL")


def test_freshness_subtracts_structural_label_lag() -> None:
    """A perfectly current ONI must NOT read stale just because of its centre-month label.

    The ONI is a 3-month mean stored under its centre month, so an on-schedule value is
    ~75 days old *by its own label*. Judging raw age against a 31-day cadence flags it
    stale forever — which is exactly the false alarm this registry exists to prevent.
    """
    oni = Source("ONI", "feed", "u", 31, "oni.parquet", expected_lag_days=75)
    assert _status(oni, 98 - 75) == "FRESH"     # on schedule
    assert _status(oni, 98) == "STALE"          # what the naive raw-age check would say
    assert _status(oni, 55) == "AGING"          # genuinely a publication late
    # Deliberate cutoffs are decisions, not neglect — never STALE however old.
    pink = Source("Pink Sheet", "snapshot", "u", None, "commodities.parquet")
    assert _status(pink, 5_000) == "SNAPSHOT"
    assert _status(Source("IMD", "static", "u", None, "m.parquet"), 9_999) == "STATIC"
    assert _status(Source("X", "computed", "u", 31, "nope.parquet"), None) == "MISSING"


def test_psl_data_parser_reads_sentinel_from_file() -> None:
    """PSL files carry their own missing-value sentinel; assuming one corrupts real data.

    Not every file uses -99.99. Hard-coding it would turn a genuine -9.9 reading into a
    data point in a file that uses -9.9 as its sentinel, and vice versa. The footer text
    after the sentinel line must also not be parsed as data.
    """
    text = (
        "        1950        1951\n"
        "1950   0.10  -0.20 -99.99 -99.99 -99.99 -99.99 "
        "-99.99 -99.99 -99.99 -99.99 -99.99 -99.99\n"
        "1951  -4.00 -99.99 -99.99 -99.99 -99.99 -99.99 "
        "-99.99 -99.99 -99.99 -99.99 -99.99 -99.99\n"
        "  -99.99\n"
        "  SOI Index from CPC\n"
        " https://psl.noaa.gov/data/timeseries/month/for info\n"
    )
    df = parse_psl_data(text)
    assert len(df) == 3, "sentinels must be dropped and the footer ignored"
    assert df.iloc[0]["date"] == pd.Timestamp("1950-01-01")
    assert df.iloc[0]["value"] == 0.10
    assert df.iloc[2]["value"] == -4.00        # a large negative that is NOT the sentinel


def test_cpc_soi_parser_keeps_anomaly_block_and_splits_glued_columns() -> None:
    """CPC's file repeats the layout for a STANDARDIZED block, which would double every
    month with the wrong values, and its columns touch once a value is long."""
    header = "YEAR   JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n"
    text = (
        "(STAND TAHITI - STAND DARWIN)  SEA LEVEL PRESS\n"
        "                        ANOMALY\n"
        + header
        + "2026   1.8   2.4   2.0  -1.1  -1.5  -2.4  -4.0  -1.8  -3.3  -1.7-999.9-999.9\n"
        + "                STANDARDIZED    DATA\n"
        + header
        + "2026   1.1   1.4   1.2  -0.6  -0.9  -1.4  -2.4  -1.1  -2.0  -1.1-999.9-999.9\n"
    )
    df = parse_cpc_soi(text)
    assert len(df) == 10, "padding dropped, standardized block ignored"
    assert df.iloc[0]["value"] == 1.8
    assert df.iloc[-1]["date"] == pd.Timestamp("2026-10-01")
    assert df.iloc[-1]["value"] == -1.7        # the value glued to the -999.9 padding


def test_region_pages_read_their_figures_from_the_caches() -> None:
    """Typed figures drifted within three months: Peru's p read 0.078 against a computed
    0.066. These pages have no regional rainfall source, so a hotspot must carry no value."""
    sys.path.insert(0, str(_ROOT / "dashboard"))
    from region_template import event_row, null_read, price_kpis

    for page in ("08_seasia", "11_brazil", "12_australia", "13_peru"):
        src = (_ROOT / "dashboard" / "pages" / f"{page}.py").read_text(encoding="utf-8")
        assert "kpis=price_kpis(NUM)" in src, f"{page} types its KPI tiles"
        hotspots = re.search(r"hotspots=\[(.*?)\],\n", src, re.S).group(1)
        assert not re.search(r",\s*-?\d+\)", hotspots), f"{page} types a hotspot figure"
        assert not re.search(r"Niño-[\d.+]+ [+−-]\d", src), f"{page} types the driver value"

    near = dict(tested=True, p=0.066, r=0.18, horizon="8 mo", on_edge=False, granger=21)
    assert "does not clear" in null_read(near)
    assert "does not clear" not in null_read({**near, "p": 0.01})
    untested = {**near, "tested": False, "p": None, "granger": None}
    assert "no surrogate test" in null_read(untested)
    assert dict((k, v) for k, v, _ in price_kpis(untested))["Surrogate p"] == "untested"

    # Fish meal's price record starts after 1972: a window it cannot cover says so.
    assert "No Fish meal price" in event_row(1972, "Fish meal", "bad", "severe", "x.")[4]
    row = event_row(1997, "Fish meal", "bad", "severe", "x.")
    assert row[0] == "1997–98" and "from Jun 1997" in row[4] and "by Dec 1998" in row[4]
    assert "high +29% (Dec 1997)" in row[4], "one endpoint would hide the rise"


def test_iod_now_reads_the_season_not_the_calendar() -> None:
    """Page 07 once typed "this year's +IOD" while the season's DMI was neutral. The read
    must come from the season's months, and Jan-May must still report last year's monsoon."""
    from enso_flavor_iod import iod_now

    dates = pd.date_range("2025-06-01", "2026-03-01", freq="MS")
    df = pd.DataFrame({"date": dates, "y": dates.year, "mo": dates.month,
                       "nino34": 2.0, "dmi": 0.5})
    df.loc[df["date"] == "2025-09-01", "dmi"] = -1.1       # JJAS mean: (0.5*3 - 1.1)/4 = 0.1
    now = iod_now(df, pd.Series([0.4], index=[pd.Timestamp("2025-06-01")])).iloc[0]
    assert now["year"] == 2025 and now["n_months"] == 4, "Mar 2026 is still the 2025 monsoon"
    assert abs(now["dmi"] - 0.1) < 1e-9 and now["iod_cell"] == "IOD-neu"
    assert now["enso_cell"] == "El Nino"
    assert now["had_months"] == 1 and now["had_dmi"] == 0.4
    assert now["latest_date"] == pd.Timestamp("2026-03-01")

    # A season in progress reports what exists and says how much that is.
    part = iod_now(df[df["date"] <= "2025-07-01"], pd.Series(dtype=float)).iloc[0]
    assert part["n_months"] == 2 and part["dmi"] == 0.5 and part["iod_cell"] == "IOD-pos"
    assert np.isnan(part["had_dmi"]) and part["had_months"] == 0


def test_dmi_parser_drops_future_padding() -> None:
    """The DMI csv pads the rest of the current year with -9999; keeping it would make
    "latest DMI" report December of this year with a garbage value."""
    text = ("Date, DMI HadISST1.1  missing value -9999\n"
            "1870-01-01,   -0.438\n"
            "2026-05-01,    0.310\n"
            "2026-06-01,-9999.000\n"
            "2026-12-01,-9999.000\n")
    df = parse_dmi_csv(text)
    assert len(df) == 2
    assert df["date"].max() == pd.Timestamp("2026-05-01")


def test_analogs_exclude_neighbours_and_rank_by_distance() -> None:
    """Neighbouring months are near-duplicates and must not be returned as analogs.

    Adjacent months share 6 of 7 trajectory features, so without the exclusion window the
    "closest analog" to May 2026 is simply April 2026 — trivially true and useless. Also
    checks every analog has a full forward window, since a match with no observed future
    cannot answer the question being asked.
    """
    idx = pd.date_range("1950-01-01", "2020-12-01", freq="MS")
    rng = np.random.default_rng(0)
    oni = pd.Series(np.sin(np.arange(len(idx)) / 11.0) + rng.normal(0, 0.05, len(idx)),
                    index=idx)
    feats = pd.DataFrame({name: rng.normal(0, 1, len(idx)) for name in POINT_INDICES},
                         index=idx)
    states = state_matrix(oni, feats)

    query = states.index[-1]
    res = find_analogs(query, top_k=4, states=states, oni=oni)
    dates = res["analog_date"].unique()

    assert query not in dates, "the query month must never be its own analog"
    for d in dates:
        gap = abs((d.year - query.year) * 12 + (d.month - query.month))
        assert gap > EXCLUDE_MONTHS, f"{d:%Y-%m} is inside the exclusion window"
        assert d + pd.DateOffset(months=FORWARD_MONTHS) <= oni.index[-1]
    # rank 1 must be the closest match
    first = res[res["lead"] == 0].sort_values("rank")["distance"].to_list()
    assert first == sorted(first), "ranks must be ordered by ascending distance"


def test_methodology_doc_matches_code() -> None:
    """The published methodology may not silently drift from the code it describes.

    Weights and thresholds are only credible if the document is provably in sync, so this
    fails when a registry row is added without documenting it, or when a version constant
    is bumped without a changelog entry quoting it.
    """
    doc = (_ROOT / "docs" / "METHODOLOGY.md").read_text(encoding="utf-8")
    for iso3, name, commodity, _e, _sign in REGISTRY:
        assert iso3 in doc, f"{iso3} ({name}, {commodity}) missing from METHODOLOGY.md"
    assert EXPOSURE_VERSION in doc, "METHODOLOGY.md does not quote the current EXPOSURE_VERSION"
    assert STANCE_VERSION in doc, "METHODOLOGY.md does not quote the current STANCE_VERSION"
    # Every verdict class the gate can receive must be documented, so a reader can tell
    # which links are allowed to carry a direction.
    for cls in ("CAUSAL", "MODERATE", "WEAK", "NONE"):
        assert cls in doc, f"verdict class {cls} undocumented"


def _marked_block(text: str, tag: str) -> str:
    """Return the text between ``<!-- tag:start -->`` and ``<!-- tag:end -->``."""
    start, end = f"<!-- {tag}:start -->", f"<!-- {tag}:end -->"
    assert start in text and end in text, f"missing {tag} markers"
    return text.split(start, 1)[1].split(end, 1)[0]


def _normalize_copy(text: str) -> str:
    """Collapse whitespace and drop markdown link targets, keeping visible prose.

    The same paragraph is hard-wrapped differently in each file, and the relative path to
    METHODOLOGY.md necessarily differs between a doc inside ``docs/`` and one at the repo
    root. Neither is drift. Comparing the words a reader actually sees is.
    """
    return " ".join(re.sub(r"\]\([^)]*\)", "]", text).split())


def test_about_copy_is_single_sourced() -> None:
    """The three published descriptions of this project may not disagree with each other.

    They already did once: the README, the Space card and METHODOLOGY.md each carried
    their own answer to "what is this", and the page count went stale in all three while
    the Space card still described six causal links and eight pages. Prose that is copied
    by hand rots by hand, so the copies are now generated from docs/ABOUT.md and this
    fails the moment one of them is edited in place.
    """
    about = (_ROOT / "docs" / "ABOUT.md").read_text(encoding="utf-8")
    canon = _normalize_copy(_marked_block(about, "about"))
    oneline = _normalize_copy(_marked_block(about, "oneline"))
    assert len(canon) > 400, "the canonical About block looks truncated"

    for rel in ("README.md", "deploy/hf/README.md"):
        text = (_ROOT / rel).read_text(encoding="utf-8")
        copy = _normalize_copy(_marked_block(text, "about"))
        assert copy == canon, (
            f"{rel} has drifted from docs/ABOUT.md. Edit docs/ABOUT.md and paste the "
            f"block back into the about:start/about:end markers."
        )

    layout = (_ROOT / "web" / "app" / "layout.tsx").read_text(encoding="utf-8")
    assert oneline.strip('"') in _normalize_copy(layout), (
        "web/app/layout.tsx meta description no longer matches the one-liner in "
        "docs/ABOUT.md"
    )


def test_user_facing_copy_has_no_em_dashes() -> None:
    """House style: user-facing copy uses no em dash, and no hyphen standing in for one.

    An em dash is not a bug, but it is the tell of unedited machine prose, and the fix of
    swapping in a spaced hyphen is worse than the problem. Recast with a comma, a colon or
    a full stop. This covers the published prose files; en dashes in numeric ranges such
    as 1950-2026 are correct and are not touched.
    """
    published = [
        "README.md", "docs/ABOUT.md", "docs/METHODOLOGY.md",
        "deploy/hf/README.md", "web/app/layout.tsx", "web/app/page.tsx",
    ]
    offenders = {}
    for rel in published:
        path = _ROOT / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        hits = text.count("—") + text.count("&mdash;")
        if hits:
            offenders[rel] = hits
    assert not offenders, f"em dashes in user-facing copy: {offenders}"


def test_lstm_exog_channels_feed_input_only_and_reject_gaps() -> None:
    """Extra channels must widen the INPUT without becoming extra targets — or raise.

    Two ways this silently goes wrong. First, a windowing bug that draws ``y`` from all
    channels turns the head into a joint forecast of every series and quietly changes what
    the ONI column even means. Second, an exogenous channel that does not cover the span
    gets standardized around its own NaNs; the model then trains on a hole. The forecast
    still comes out looking perfectly reasonable in both cases, which is exactly why this
    is checked rather than eyeballed.
    """
    import numpy as np

    sys.path.insert(0, str(_ROOT / "forecasting" / "ml_models"))
    from lstm_enso import HORIZON, WINDOW, _make_windows, run

    n_ch = 3
    vals = np.arange(60 * n_ch, dtype=np.float32).reshape(60, n_ch)
    X, y = _make_windows(vals, end_inclusive=59)
    assert X.shape[1:] == (WINDOW, n_ch), f"input lost its channels: {X.shape}"
    assert y.ndim == 2 and y.shape[1] == HORIZON, f"target is not ONI-only: {y.shape}"
    # y must be channel 0 of the months that follow the window, not a blend of channels.
    assert np.array_equal(y[0], vals[WINDOW : WINDOW + HORIZON, 0])

    idx = pd.date_range("2000-01-01", periods=60, freq="MS")
    oni = pd.Series(np.sin(np.arange(60) / 6.0), index=idx)
    short = pd.DataFrame({"SOI": np.cos(np.arange(60) / 5.0)}, index=idx)
    short.iloc[-4:] = np.nan  # a laggard index that stops before the ONI does
    try:
        run(oni, exog=short, epochs=1)
    except ValueError as exc:
        assert "gap" in str(exc).lower(), f"wrong error for a gapped channel: {exc}"
    else:
        raise AssertionError("a gapped exogenous channel was accepted and filled")


def test_api_loaders_emit_strict_json() -> None:
    """Every endpoint must serialize under ``allow_nan=False``.

    ``json.dumps`` will happily write bare ``NaN``/``Infinity``, which is not JSON. Python
    and JavaScript's ``JSON.parse`` disagree about accepting it, so the failure surfaces
    as one client seeing a null and another throwing — and a missing r_peak or ccm_rho is
    exactly the sort of field that goes NaN. A published verification surface that emits
    invalid JSON undercuts the only thing it exists to do, so this asserts strictness
    rather than trusting the writer.
    """
    sys.path.insert(0, str(_ROOT / "dashboard"))
    from api import LOADERS, api_patterns

    assert len(api_patterns()) == 2, "index and per-endpoint routes must both mount"
    for name, (loader, desc) in LOADERS.items():
        payload = loader()
        json.dumps(payload, allow_nan=False)  # raises on NaN/Inf
        assert desc, f"endpoint {name} has no description for the /api index"
        assert payload not in ([], {}, None), f"endpoint {name} returned nothing"


def test_phase_randomize_preserves_spectrum() -> None:
    """The surrogate must keep the power spectrum and destroy only the phases.

    If it altered the amplitude spectrum it would no longer be a null for *this* series
    — the comparison would silently become "coupled series vs some other series", and a
    link could pass simply by being smoother than its own surrogates. The DC and Nyquist
    bins are real-valued, so rotating them would leak an imaginary component back into
    a signal that must stay real.
    """
    from granger_ccm import phase_randomize

    rng = np.random.default_rng(7)
    for n in (256, 257):  # even and odd: the Nyquist bin only exists for even n
        x = np.cumsum(rng.normal(size=n)) + 3 * np.sin(np.arange(n) * 2 * np.pi / 12)
        s = phase_randomize(x, rng)
        assert len(s) == n
        assert np.isrealobj(s), f"surrogate went complex at n={n}"
        assert np.allclose(np.abs(np.fft.rfft(x)), np.abs(np.fft.rfft(s)), rtol=1e-8), (
            f"amplitude spectrum not preserved at n={n}"
        )
        assert not np.allclose(x, s), f"surrogate is the input unchanged at n={n}"


def test_ccm_surrogate_separates_coupling_from_shared_seasonality() -> None:
    """The whole point: high rho on two smooth seasonal series is not evidence.

    Two INDEPENDENT sine-plus-noise series cross-map at rho ~0.8 purely because they are
    smooth and share a period. Without this null the bare rho >= 0.30 threshold was
    partly measuring smoothness, which is how a spurious link earns a causal badge. The
    coupled case must stay significant, or the test is just rejecting everything.
    """
    from granger_ccm import ccm_surrogate_test

    idx = pd.date_range("1950-01-01", periods=600, freq="MS")
    x = np.zeros(600); y = np.zeros(600); x[0], y[0] = 0.4, 0.2
    for i in range(599):  # coupled logistic map: x drives y
        x[i + 1] = x[i] * (3.8 - 3.8 * x[i])
        y[i + 1] = y[i] * (3.5 - 3.5 * y[i] - 0.35 * x[i])
    coupled = ccm_surrogate_test(pd.Series(x, index=idx), pd.Series(y, index=idx),
                                 n_surrogates=60)
    assert coupled["p_value"] < 0.05, f"genuine coupling rejected: {coupled}"

    rng = np.random.default_rng(3)
    season = np.sin(np.arange(600) * 2 * np.pi / 12)
    a = pd.Series(season + rng.normal(0, 0.3, 600), index=idx)
    b = pd.Series(season + rng.normal(0, 0.3, 600), index=idx)
    spurious = ccm_surrogate_test(a, b, n_surrogates=60)
    assert spurious["rho_obs"] > 0.5, "the trap only matters if raw rho looks convincing"
    assert spurious["p_value"] > 0.05, f"shared seasonality passed as causal: {spurious}"


def test_verdict_requires_beating_the_surrogate_null() -> None:
    """A link that cannot beat its null is capped at WEAK regardless of rho.

    And an ABSENT test must not open the gate: if the surrogate pass is skipped or errors
    out, p is NaN, and a naive ``p < ALPHA`` on NaN is False — but a naive ``not p >= ALPHA``
    would be True and would promote silently. This pins the safe direction.
    """
    sys.path.insert(0, str(_ROOT / "data" / "process"))
    from landing_causation import _verdict

    g = pd.DataFrame({"lag": range(1, 25), "f_stat": [5.0] * 24, "p_value": [0.001] * 24})
    ccm = pd.DataFrame({
        "lib_size": [20, 200, 900] * 2,
        "rho": [0.10, 0.30, 0.45, 0.05, 0.06, 0.07],
        "direction": ["ONI->target"] * 3 + ["target->ONI"] * 3,
    })
    strong = {"rho_obs": 0.6, "p_value": 0.002, "null_mean": 0.10, "n_surrogates": 500}
    assert _verdict(g, ccm, strong)[1] == "causal", "a significant link should pass"

    failed = {"rho_obs": 0.6, "p_value": 0.40, "null_mean": 0.44, "n_surrogates": 500}
    assert _verdict(g, ccm, failed)[1] == "weak", "rho 0.45 inside its null must not pass"

    untested = {"rho_obs": 0.6, "p_value": float("nan"), "null_mean": float("nan"), "n_surrogates": 0}
    assert _verdict(g, ccm, untested)[1] == "weak", "a NaN p-value must not open the gate"
    assert _verdict(g, ccm, None)[1] == "weak", "no surrogate dict must not open the gate"


def test_emdat_parser_handles_both_export_vintages() -> None:
    """EM-DAT renamed its columns in the 2023 rebuild; both files exist in the wild.

    Also pins the two filters that keep the overlay honest. Earthquakes must not reach a
    map of sea-surface temperature — co-plotting a tectonic event with an SST field is the
    false association this desk spends its causal engine arguing against. And an event with
    no start month must be dropped rather than defaulted to January, because a ±6-month
    window query cannot tell an invented date from a real one.
    """
    import tempfile

    sys.path.insert(0, str(_ROOT / "data" / "ingest"))
    import emdat_disasters as em

    modern = pd.DataFrame({
        "DisNo.": ["2015-0001-IDN", "2015-0002-PER", "2015-0003-JPN", "2015-0004-CHL"],
        "Disaster Group": ["Natural"] * 4,
        "Disaster Type": ["Drought", "Flood", "Earthquake", "Wildfire"],
        "ISO": ["IDN", "PER", "JPN", "CHL"],
        "Country": ["Indonesia", "Peru", "Japan", "Chile"],
        "Start Year": [2015, 2015, 2015, 2015],
        "Start Month": [9, 3, 5, None],  # the Chile row has no month -> must be dropped
        "Latitude": [-2.0, -9.1, 36.0, -33.0],
        "Longitude": [117.0, -78.6, 138.0, -71.0],
        "Total Deaths": [10, 20, 30, 40],
        "Total Affected": [1000, 2000, 3000, 4000],
        "Total Damage ('000 US$)": [100, 200, 300, 400],
    })
    legacy = modern.rename(columns={
        "Disaster Type": "Dis Type", "Disaster Group": "Dis Group",
        "Country": "Country Name", "Total Damage ('000 US$)": "Total Damages ('000 US$)",
    })

    for label, frame in (("modern", modern), ("legacy", legacy)):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "emdat.csv"
            frame.to_csv(path, index=False)
            df, stats = em.build(path)
        kinds = set(df["dtype"])
        assert "Earthquake" not in kinds, f"{label}: tectonic event reached an SST map"
        assert kinds == {"Drought", "Flood"}, f"{label}: unexpected types {kinds}"
        assert len(df) == 2, f"{label}: month-less row was not dropped ({len(df)} rows)"
        assert str(df["date"].iloc[0].date()) == "2015-03-01", f"{label}: bad date build"
        assert stats["geocoded"] == 2 and stats["geocoded_pct"] == 100.0, label
        assert set(df.columns) >= {"date", "iso3", "dtype", "lat", "lon", "phase"}, label

    # A missing export must fail with instructions, not a bare KeyError deep in pandas.
    try:
        em.find_export(_ROOT / "data" / "raw" / "definitely-not-here")
    except FileNotFoundError as exc:
        assert "public.emdat.be" in str(exc), "the error should say how to get the data"
    else:
        raise AssertionError("a missing EM-DAT export should raise")


def _page(stem: str):
    """Import a dashboard page by file, since page names start with a digit."""
    import importlib.util

    sys.path.insert(0, str(_ROOT / "dashboard"))
    spec = importlib.util.spec_from_file_location(
        f"page_{stem}", _ROOT / "dashboard" / "pages" / f"{stem}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_menu_reaches_every_page() -> None:
    """Thirteen pages once had no way back to the desk."""
    sys.path.insert(0, str(_ROOT))
    from app import _ROUTE
    from theme import NAV, nav_html

    slugs = [slug for group in NAV for _, slug in group]
    assert sorted(slugs) == sorted(_ROUTE.values()), "a page is missing from the menu"
    for slug in slugs:
        assert nav_html(slug).count("aria-current") == 1
        assert f"href='/{slug}' aria-current" in nav_html(slug)


def test_live_feed_keeps_the_last_good_reading() -> None:
    from app import poll_live

    latest: dict = {}
    assert not poll_live(latest, {"weekly": lambda: 3.6, "advisory": lambda: None})
    assert latest == {"weekly": 3.6}
    poll_live(latest, {"weekly": lambda: None, "advisory": lambda: "El Niño Advisory"})
    assert latest == {"weekly": 3.6, "advisory": "El Niño Advisory"}

    # The real source must report failure, not hand back the older committed snapshot:
    # one failed poll used to move the desk from 16 Dec back to 25 Nov.
    import weekly_nino34 as w

    real = w.fetch_weekly
    try:
        w.fetch_weekly = lambda **k: (_ for _ in ()).throw(OSError("NOAA down"))
        assert w.live_weekly() is None
        assert w.latest_weekly() == w.snapshot_weekly() is not None
    finally:
        w.fetch_weekly = real


def test_sst_cache_holds_the_player_windows() -> None:
    """Wide int8 months, plus the one date column the freshness checks read."""
    from ersst_fetcher import encode_wide, window_months

    months = window_months(pd.Timestamp("2026-11-01"))
    assert len(months) == 4 * 24 + 23 and months[-1] == "2026-11"
    assert "2025-01" in months and "2024-12" in months and "1999-01" not in months
    assert window_months(pd.Timestamp("2027-01-01"))[-1] == "2027-01"
    assert "2026-01" in window_months(pd.Timestamp("2028-01-01")), "2026 event dropped"

    cells = pd.MultiIndex.from_tuples([(0, 190), (2, 358)], names=["lat", "lon"])
    wide = encode_wide({"2026-10": pd.Series([3.14, -0.26], cells),
                        "2026-11": pd.Series([20.0, 0.0], cells)})
    assert wide["lon"].tolist() == [-170, -2] and wide["2026-10"].tolist() == [31, -3]
    assert wide["2026-11"].tolist() == [127, 0], "clipped, not wrapped to a cold anomaly"

    cache = pd.read_parquet(_ROOT / "data" / "cache" / "sst_anomaly_grids.parquet")
    cached = [c for c in cache.columns if c not in ("date", "lat", "lon")]
    assert cached == window_months(pd.Timestamp(f"{cached[-1]}-01"))
    assert (cache[cached].dtypes == "int8").all()
    assert (cache["date"] == pd.Timestamp(f"{cached[-1]}-01")).all()


def test_map_and_roni_come_from_the_same_ersst_release() -> None:
    """NOAA revises recent months, so caches built from two downloads disagree quietly:
    the map once held an Oct 2026 box mean of +3.07 while RONI used the revised +3.23."""
    page = _page("02_global_map")
    roni = pd.read_parquet(_ROOT / "data" / "cache" / "roni.parquet").set_index("date")
    checked = 0
    for month in page.MONTHS[-23:]:
        ts = pd.Timestamp(f"{month}-01")
        if ts in roni.index and pd.notna(roni.loc[ts, "nino34_anom"]):
            box = page._nino34_mean(page.sst_field(page.GRID, month))
            assert abs(box - roni.loc[ts, "nino34_anom"]) < 0.02, f"{month}: {box:+.3f}"
            checked += 1
    assert checked >= 12


def test_map_compares_the_same_month_of_each_event() -> None:
    from ersst_fetcher import LANDMARK_YEARS, window_months

    page = _page("02_global_map")
    assert page.LANDMARK_YEARS == LANDMARK_YEARS
    for newest, first, second in (("2026-11", "2025–26", "2023–24"),
                                  ("2027-06", "2026–27", "2023–24"),
                                  ("2028-01", "2027–28", "2026–27")):
        windows = page._windows(window_months(pd.Timestamp(f"{newest}-01")))
        assert list(windows)[:2] == [first, second]
        assert all(len(w) <= 24 for w in windows.values())
    year = {k: page._onset_year(w) for k, w in page.WINDOWS.items()}
    assert year["1997–98"] == 1997 and year["2015–16"] == 2015

    if page.MONTHS[-1] < "2028":
        assert year[next(iter(year))] == 2026
    figure_caption = page.build_map(page.MONTHS[-1], page.WINDOWS[next(iter(year))], 1997)[1]
    here, there, gap = (float(v.replace("−", "-")) for v in
                        re.findall(r"<b>([+−][\d.]+) °C</b>", figure_caption))
    assert round(here - there, 2) == gap, "the caption's own subtraction must add up"

    w = page.WINDOWS["2015–16"]
    assert page.reference_month("2015-11", w, 1997) == "1997-11"
    assert page.reference_month("2016-03", w, 1997) == "1998-03"
    assert page.reference_month("2015-11", w, 2015) is None, "an event minus itself"
    # The newest SST month outruns the ONI, so it borrows the latest ONI row and says so.
    row, exact = page._phase_at("2099-01")
    assert not exact and row.name == page.PHASES.index[-1]
    # Zones describe El Niño: Dec 1997 draws them, Dec 1998 (La Niña) must not.
    nino, _ = page.build_map("1997-12", page.WINDOWS["1997–98"])
    nina, caption = page.build_map("1998-12", page.WINDOWS["1997–98"])
    assert len(nino.layout.shapes) == 10 and len(nina.layout.shapes) == 1
    assert "hidden" in caption
    # Globe on a phone crashed once: its colour bar hangs off the marker, not the trace.
    field = page.sst_field(page.GRID, "1997-12")
    for globe in (False, True):
        for phone in (False, True):
            assert page.build_sst_map(field, globe=globe, phone=phone).data


def test_la_ninas_are_not_billed_for_el_nino_losses() -> None:
    page = _page("06_historical")
    for _, ev in page.EVENTS.iterrows():
        html = page._card(ev)
        if ev["phase"] == "La Nina":
            assert "$" not in html, f"{ev['start']:%Y} La Niña carries an El Niño bill"
        peak = page._roni_peak(ev)
        span = page._RONI[page._RONI["date"].between(ev["start"], ev["end"])]["roni"]
        if peak is not None:
            assert peak == (span.max() if ev["phase"] == "El Nino" else span.min())


def test_causation_page_leads_with_the_tested_verdict() -> None:
    """It once headlined "Evidence supports ONI → Wheat" over a surrogate p of 0.42."""
    page = _page("05_causation")
    fwd = pd.DataFrame({"p_value": [0.001] * 24})  # everything the live pass can offer
    ccm = pd.DataFrame({"direction": ["ONI->target"] * 2 + ["target->ONI"] * 2,
                        "lib_size": [50, 800] * 2, "rho": [0.1, 0.9, 0.1, 0.1]})
    for name, key in page.VERDICT_KEY.items():
        row = page.VERDICTS[page.VERDICTS["commodity"] == key].iloc[0]
        html = page._verdict(fwd, ccm, name, 0.05)
        assert row["verdict"] in html and "Evidence supports" not in html
        assert f"p = {row['ccm_p']:.3f}" in html
    assert "UNTESTED" in page._verdict(fwd, ccm, "Coffee, Arabica", 0.05)


def test_shared_links_only_accept_known_values() -> None:
    """URL text is untrusted input: anything not on the list falls back to the default."""
    import panel as pn

    sys.path.insert(0, str(_ROOT / "dashboard"))
    import theme

    class _State:
        session_args = {"commodity": [b"Cocoa"], "lag": [b"99"], "tab": [b"\xff<script>"]}

    real, pn.state = pn.state, _State()
    try:
        assert theme.url_pick("commodity", {"Cocoa": "Cocoa"}, "Wheat") == "Cocoa"
        assert theme.url_pick("lag", {str(n): n for n in range(6, 25)}, 24) == 24
        assert theme.url_pick("tab", {"climate": 0}, 0) == 0
        assert theme.url_pick("absent", {"a": 1}, "default") == "default"
    finally:
        pn.state = real


def test_every_country_on_the_landing_map_leads_somewhere() -> None:
    from positioning import VERDICT_KEY

    page = _page("00_landing")
    exposure = pd.read_parquet(_ROOT / "data" / "cache" / "exposure_index.parquet")
    pages = {p.stem for p in (_ROOT / "dashboard" / "pages").glob("*.py")}
    for _, row in exposure.iterrows():
        url = page.drill_url(row["iso3"], row["commodity"])
        if url.startswith("/05_causation?"):
            assert row["commodity"] in VERDICT_KEY, "sent to a verdict that does not exist"
        else:
            assert url.lstrip("/") in pages, url


def test_hover_formats_do_not_start_with_a_plus() -> None:
    """Plotly 3.6 ignores "%{y:+.2f}" and prints every decimal."""
    for path in (_ROOT / "dashboard").rglob("*.py"):
        hits = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                if re.search(r"%\{+[\w.\[\]]+:\+", ln) and "never" not in ln]
        assert not hits, f"{path.name}: {hits}"


def test_shared_page_links_carry_a_preview() -> None:
    """Every page needs its own title, the canonical description and a real image."""
    import app
    from PIL import Image

    about = (_ROOT / "docs" / "ABOUT.md").read_text(encoding="utf-8")
    line = " ".join(re.search(r"oneline:start -->(.*?)<!-- oneline", about, re.S)[1].split())
    titles = app.titles()
    assert len(set(titles.values())) == len(titles), "two pages share a browser title"
    for slug, title in titles.items():
        head = app.page_head(slug, title)
        for needed in ('name="viewport"', f'"og:title" content="{title}"', line,
                       f"{app.APP_URL}/{slug}\"", app.PREVIEW_IMAGE):
            assert needed in head, f"/{slug} lacks {needed}"

    name = app.PREVIEW_IMAGE.rsplit("/", 1)[1]
    image = _ROOT / "web" / "public" / "assets" / name
    assert Image.open(image).size == (1200, 630)
    assert f"assets/{name}" in (_ROOT / "web" / "app" / "layout.tsx").read_text("utf-8")
    assert app.PREVIEW_IMAGE in (_ROOT / "deploy" / "hf" / "README.md").read_text("utf-8")


def test_new_price_editions_extend_the_history_and_never_rewrite_it() -> None:
    """The current workbook rounds its history, and a changed unit would rewrite verdicts."""
    import pink_sheet as ps

    months = pd.date_range("2005-01-01", "2024-12-01", freq="MS")
    later = pd.date_range("2005-01-01", "2026-11-01", freq="MS")

    def edition(dates, price):
        return pd.concat([pd.DataFrame({"date": dates, "commodity": c, "unit": "($/kg)",
                                        "price": price, "source": "t"})
                          for c in ps.CHECKED_COMMODITIES])

    precise, current = edition(months, 0.4144), edition(later, 0.41)
    out = ps.extend(precise, current)
    assert (out[out["date"] <= ps.PRECISE_THROUGH]["price"] == 0.4144).all()
    assert (out[out["date"] > ps.PRECISE_THROUGH]["price"] == 0.41).all()
    assert out["date"].max() == pd.Timestamp("2026-11-01")
    # Running it again on its own output must not drift.
    pd.testing.assert_frame_equal(ps.extend(out, current), out)

    for bad in (edition(later, 410.0), current[current["commodity"] != "Cocoa"]):
        try:
            ps.extend(precise, bad)
        except ValueError:
            continue
        raise AssertionError("a mismatched edition was accepted")

    assert ps.WORKBOOK_RE.search('href="https://x.org/2027/CMO-Historical-Data-Monthly.xlsx"')
    assert not ps.WORKBOOK_RE.search('href="https://x.org/CMO-Historical-Data-Annual.xlsx"')


def test_shown_rho_is_the_tested_rho() -> None:
    """The landing once showed Robusta at 0.34 beside a p computed for 0.04."""
    from granger_ccm import ccm_surrogate_test
    from landing_causation import _verdict

    rng = np.random.default_rng(3)
    dates = pd.date_range("1990-01-01", periods=300, freq="MS")
    a = pd.Series(np.sin(np.arange(300) / 6) + rng.normal(0, 0.4, 300), dates)
    b = pd.Series(np.roll(a.to_numpy(), 2) + rng.normal(0, 0.6, 300), dates)
    curve = ccm_convergence(a, b)
    # Same number whatever the seed: nothing about the scoring is drawn at random now.
    tests = [ccm_surrogate_test(a, b, n_surrogates=5, seed=k) for k in (0, 1)]
    assert abs(tests[0]["rho_obs"] - tests[1]["rho_obs"]) < 1e-9
    end = curve[curve["direction"] == "ONI->target"].sort_values("lib_size")["rho"].iloc[-1]
    assert abs(end - tests[0]["rho_obs"]) < 1e-9
    shown = _verdict(pd.DataFrame({"lag": [1], "p_value": [0.5]}), curve, tests[0])[3]
    assert shown == tests[0]["rho_obs"]


def test_landing_headline_says_which_test_failed() -> None:
    page = _page("00_landing")
    row = dict(commodity="Soybeans", cls="none", granger_sig=0, ccm_rho=0.28, ccm_p=0.006,
               ccm_null=0.10)
    beats = page._causation_lead(pd.DataFrame([row]))
    assert "does beat" in beats and "significant at 0 of 24 lags" in beats
    fails = page._causation_lead(pd.DataFrame([{**row, "ccm_p": 0.4}]))
    assert "does not beat" in fails and "Not one of the 1" in fails


def test_track_record_history_is_untouched() -> None:
    """A track record that can be edited is not one."""
    import hashlib
    import subprocess

    recovered = {"record_calls.csv": (168, "cc91d3c2db190ed447e2f21780ff3e95bb2635b049df03eeb9467bf8b6be79dc"),
                 "record_outcomes.csv": (7, "fbbfdf95bf17e774551cc34690fa217774582f9724c5f1cb959d6b1b02411751")}
    for name, (count, digest) in recovered.items():
        lines = (_ROOT / "data" / "cache" / name).read_text(encoding="utf-8").splitlines()
        start = "\n".join(lines[:count]).encode()
        assert hashlib.sha256(start).hexdigest() == digest, f"{name}: old rows changed"
        try:
            git = subprocess.run(["git", "-C", str(_ROOT), "show", f"HEAD:data/cache/{name}"],
                                 capture_output=True)
        except OSError:
            continue  # no git here; the digest above still holds
        if git.returncode == 0:
            committed = git.stdout.decode("utf-8").splitlines()
            assert lines[:len(committed)] == committed, f"{name}: a committed row changed"


def _record_inputs(origin: str, level: float) -> tuple:
    start = pd.Timestamp(origin)
    ahead = pd.date_range(start + pd.DateOffset(months=1), periods=12, freq="MS")
    oni = pd.Series(level, pd.date_range("2026-01-01", start, freq="MS"))
    forecasts = pd.DataFrame({"date": ahead, "mean": 1.0, "lower": 0.5, "upper": 1.5,
                              "level": 90, "model": "Ensemble"})
    stances = pd.DataFrame({"commodity": ["Cocoa", "Cocoa"], "impact": [-0.2, -0.2],
                            "badge": "● WATCH", "date": start})
    prices = pd.DataFrame({"date": pd.date_range("2026-01-01", "2027-12-01", freq="MS"),
                           "commodity": "Cocoa", "price": 5.0})
    return oni, forecasts, stances, prices


def test_track_record_appends_once_and_keeps_first_values() -> None:
    import tempfile

    import track_record as tr

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        oni, forecasts, stances, prices = _record_inputs("2026-05-01", 1.0)
        made = pd.Timestamp("2026-07-10")
        now = prices[prices["date"] < "2026-07-01"]
        assert tr.record(made, oni, forecasts, stances, now, folder=folder)[0] == 13
        before = (folder / tr.CALLS).read_bytes()
        # The same month again, with a different forecast: nothing is added or replaced.
        again = forecasts.assign(mean=9.0)
        assert tr.record(made, oni, again, stances, now, folder=folder) == (0, 0)
        assert (folder / tr.CALLS).read_bytes() == before

        # Next month: new rows go after the old ones, and June settles at +1.40.
        oni, forecasts, stances, prices = _record_inputs("2026-06-01", 1.4)
        tr.record(pd.Timestamp("2026-08-10"), oni, forecasts, stances, prices, folder=folder)
        assert (folder / tr.CALLS).read_bytes().startswith(before)
        # NOAA revises June afterwards. The score does not move.
        tr.record(pd.Timestamp("2026-09-10"), oni + 0.3, forecasts, stances, prices, folder=folder)
        out = tr.load(tr.OUTCOMES, folder)
        june = out[(out["kind"] == "oni") & (out["target"] == "2026-06-01")]
        assert june["value"].tolist() == [1.4]


def test_track_record_leaves_out_months_already_public() -> None:
    """June's ONI is published in early August, so a forecast made then is not a forecast."""
    import track_record as tr

    oni, forecasts, _, _ = _record_inputs("2026-05-01", 1.0)
    on_time = tr.oni_calls(forecasts, oni, pd.Timestamp("2026-07-31"))
    late = tr.oni_calls(forecasts, oni, pd.Timestamp("2026-08-06"))
    assert on_time["target"].min() == pd.Timestamp("2026-06-01") and len(on_time) == 12
    assert late["target"].min() == pd.Timestamp("2026-07-01") and len(late) == 11

    # Prices published late: lean from the newest month there is, rather than logging nothing.
    _, _, stances, prices = _record_inputs("2026-05-01", 1.0)
    row = tr.price_calls(stances, prices[prices["date"] <= "2026-05-01"], pd.Timestamp("2026-07-10"))
    assert row["target"].tolist() == [pd.Timestamp("2026-11-01")]


def test_track_record_scoring_and_headline() -> None:
    import track_record as tr

    day = pd.Timestamp("2026-07-10")
    base = dict(made_on=day, origin=pd.Timestamp("2026-05-01"), source="live")
    calls = pd.DataFrame([
        dict(base, kind="oni", model="Ensemble", subject="ONI", target="2026-06-01", value=1.0,
             lower=0.5, upper=1.5, baseline=0.9),
        dict(base, kind="oni", model="Ensemble", subject="ONI", target="2026-07-01", value=1.0,
             lower=0.5, upper=1.5, baseline=0.9),
        dict(base, kind="oni", model="Ensemble", subject="ONI", target="2026-08-01", value=1.0,
             lower=0.5, upper=1.5, baseline=0.9),
        dict(base, kind="price", model="WATCH", subject="Cocoa", target="2026-12-01",
             value=-0.2, lower=None, upper=None, baseline=5.0)])[tr.CALL_COLUMNS]
    outcomes = pd.DataFrame([("oni", "ONI", "2026-06-01", 1.2, day),
                             ("oni", "ONI", "2026-07-01", 1.8, day),
                             ("price", "Cocoa", "2026-12-01", 4.0, day)],
                            columns=tr.OUTCOME_COLUMNS)
    rows = tr.scored(calls, outcomes)
    s = tr.oni_summary(rows)
    assert (s["n"], s["low"], s["inside"], s["forecasts"]) == (2, 2, 1, 1), "pending not counted"
    assert abs(s["miss"] - 0.5) < 1e-9 and abs(s["no_change"] - 0.6) < 1e-9
    price = rows[rows["kind"] == "price"].iloc[0]
    assert price["right"] and abs(price["move"] + 0.2) < 1e-9, "leaned down, fell 20%"

    page = _page("14_record")
    assert "too low <b>every time</b>" in page.lead(s, 1) and "better" in page.lead(s, 1)
    assert "too high" in page.lead({**s, "low": 0}, 1)
    assert "1 times out of 2" not in page.lead({**s, "low": 1}, 1)
    assert "worse" in page.lead({**s, "miss": 0.9}, 1)
    assert "No forecast" in page.lead(None, 0)
    assert "1 of 1" in page.price_lead(rows[rows["kind"] == "price"])


def _run() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"\n{len(tests)} passed.")


if __name__ == "__main__":
    _run()
