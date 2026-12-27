"""The desk's public track record: what it said, when, and what then happened.

Two append-only files in ``data/cache/``, plain CSV so that a git diff shows every entry:

``record_calls.csv``     one row per call, written when the call is made
    kind      "oni" or "price"
    made_on   the day the call was committed
    origin    newest ONI month the desk had when it made the call
    model     forecasting model, or the badge shown for a price call
    subject   "ONI" or a commodity
    target    the month the call is about
    value     forecast ONI, or the signed impact behind a price stance (sign = direction)
    lower, upper   the forecast's 90% range (ONI only)
    baseline  the ONI at ``origin``, or the newest full month's price at the time
    source    "live", or "git:<commit>" for calls recovered from this repo's history
``record_outcomes.csv``  one row per thing that later happened
    kind · subject · target · value (the first the desk saw) · first_seen

Rules, in force from the first entry and enforced by tests:

* A row is never edited. New rows are appended as text; nothing rewrites the file.
* One entry per new month of data. A re-run, or a refresh that found nothing new, adds
  nothing, so there is no picking the best of several attempts.
* A month whose ONI was already public when the forecast was made is left out.
* Outcomes keep the first value seen. NOAA revises the ONI, and a score that moves after
  the fact is not a record.
* A WATCH is not a call. The direction the desk leaned is kept beside it, to show whether
  the causal gate was right to hold it back.

Usage::

    python data/process/track_record.py             # the monthly step
    python data/process/track_record.py --recover   # rebuild the pre-2027 rows from git
"""

from __future__ import annotations

import argparse
import io
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data" / "cache"
CALLS, OUTCOMES = "record_calls.csv", "record_outcomes.csv"

CALL_COLUMNS = ["kind", "made_on", "origin", "model", "subject", "target", "value",
                "lower", "upper", "baseline", "source"]
OUTCOME_COLUMNS = ["kind", "subject", "target", "value", "first_seen"]
# One horizon for every commodity, fixed in advance. Scoring each at whichever horizon
# suits it would be choosing the winner afterwards.
PRICE_HORIZON_MONTHS = 6


# ---- making calls --------------------------------------------------------
def oni_calls(forecasts: pd.DataFrame, oni: pd.Series, made_on: pd.Timestamp,
              source: str = "live") -> pd.DataFrame:
    """The forecast table as record rows, minus months already public on ``made_on``."""
    origin = forecasts["date"].min() - pd.DateOffset(months=1)
    # A 3-month mean centred on month m needs m+1 to finish, and is published early in m+2.
    public_from = forecasts["date"] + pd.DateOffset(months=2)
    f = forecasts[made_on < public_from]
    return pd.DataFrame({
        "kind": "oni", "made_on": made_on, "origin": origin, "model": f["model"],
        "subject": "ONI", "target": f["date"], "value": f["mean"].round(3),
        "lower": f["lower"].round(3), "upper": f["upper"].round(3),
        "baseline": round(float(oni.loc[origin]), 2), "source": source})[CALL_COLUMNS]


def price_calls(stances: pd.DataFrame, prices: pd.DataFrame, made_on: pd.Timestamp,
                source: str = "live") -> pd.DataFrame:
    """One row per commodity. Countries sharing a commodity share its stance."""
    # Normally last month; an older one if the World Bank publishes late.
    base = prices.loc[prices["date"] < made_on.to_period("M").to_timestamp(), "date"].max()
    s = stances.drop_duplicates("commodity").dropna(subset=["impact"])
    then = prices[prices["date"] == base].set_index("commodity")["price"]
    s = s[s["commodity"].isin(then.index)]
    return pd.DataFrame({
        "kind": "price", "made_on": made_on, "origin": s["date"],
        "model": s["badge"].str.split().str[-1], "subject": s["commodity"],
        "target": base + pd.DateOffset(months=PRICE_HORIZON_MONTHS),
        "value": s["impact"], "lower": float("nan"), "upper": float("nan"),
        "baseline": s["commodity"].map(then), "source": source})[CALL_COLUMNS]


def due_outcomes(calls: pd.DataFrame, oni: pd.Series, prices: pd.DataFrame,
                 seen_on: pd.Timestamp) -> pd.DataFrame:
    """Values now known for months some call is about."""
    actual = {("oni", "ONI", t): v for t, v in oni.dropna().round(2).items()}
    actual |= {("price", c, t): v
               for c, t, v in prices[["commodity", "date", "price"]].itertuples(index=False)}
    keys = calls[["kind", "subject", "target"]].drop_duplicates().itertuples(index=False)
    rows = [(*k, actual[tuple(k)], seen_on) for k in keys if tuple(k) in actual]
    return pd.DataFrame(rows, columns=OUTCOME_COLUMNS)


# ---- the files -----------------------------------------------------------
def load(name: str, folder: Path = CACHE_DIR) -> pd.DataFrame:
    path = folder / name
    columns = CALL_COLUMNS if name == CALLS else OUTCOME_COLUMNS
    if not path.exists():
        return pd.DataFrame(columns=columns)
    dates = [c for c in ("made_on", "origin", "target", "first_seen") if c in columns]
    return pd.read_csv(path, parse_dates=dates)


def append(name: str, rows: pd.DataFrame, key: list[str], folder: Path = CACHE_DIR) -> int:
    """Add rows whose ``key`` is not on file yet. Opens for append, so it cannot rewrite."""
    have = load(name, folder)
    known = set(have[key].itertuples(index=False, name=None))
    new = rows[[k not in known for k in rows[key].itertuples(index=False, name=None)]]
    if new.empty:
        return 0
    path = folder / name
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        new.to_csv(fh, index=False, header=not path.stat().st_size, date_format="%Y-%m-%d",
                   lineterminator="\n")
    return len(new)


def record(made_on: pd.Timestamp, oni: pd.Series, forecasts: pd.DataFrame,
           stances: pd.DataFrame | None, prices: pd.DataFrame, source: str = "live",
           folder: Path = CACHE_DIR) -> tuple[int, int]:
    """Append this month's calls and any outcomes now known. Safe to repeat."""
    added = append(CALLS, oni_calls(forecasts, oni, made_on, source), ["kind", "origin"], folder)
    if stances is not None:
        added += append(CALLS, price_calls(stances, prices, made_on, source),
                        ["kind", "origin"], folder)
    seen = append(OUTCOMES, due_outcomes(load(CALLS, folder), oni, prices, made_on),
                  ["kind", "subject", "target"], folder)
    return added, seen


# ---- scoring -------------------------------------------------------------
def scored(calls: pd.DataFrame, outcomes: pd.DataFrame) -> pd.DataFrame:
    """Every call with its outcome beside it; ``actual`` is NaN while it is pending."""
    out = calls.merge(outcomes.rename(columns={"value": "actual"}),
                      on=["kind", "subject", "target"], how="left")
    oni = out["kind"] == "oni"
    out["miss"] = (out["value"] - out["actual"]).where(oni)
    out["inside"] = ((out["actual"] >= out["lower"]) & (out["actual"] <= out["upper"])
                     ).where(oni & out["actual"].notna())
    out["move"] = (out["actual"] / out["baseline"] - 1).where(~oni)
    out["right"] = (out["move"] * out["value"] > 0).where(~oni & out["actual"].notna())
    return out


def oni_summary(rows: pd.DataFrame) -> dict | None:
    """The headline figures for one model's settled ONI calls, or None if there are none."""
    done = rows[(rows["kind"] == "oni") & rows["actual"].notna()]
    if done.empty:
        return None
    return dict(n=len(done), forecasts=done["origin"].nunique(), months=done["target"].nunique(),
                miss=float(done["miss"].abs().mean()), bias=float(done["miss"].mean()),
                low=int((done["miss"] < 0).sum()), inside=int(done["inside"].sum()),
                no_change=float((done["baseline"] - done["actual"]).abs().mean()))


# ---- entry points --------------------------------------------------------
def _oni(df: pd.DataFrame) -> pd.Series:
    return df.set_index("date")["oni"].astype(float)


def recover() -> tuple[int, int]:
    """Rebuild the record from the caches this repo committed before the record existed.

    Each commit is replayed in order as if it were a monthly run, so every rule above
    applies to it unchanged. Prices are today's: the cache then stopped at 2024-12.
    """
    def git(*args: str) -> bytes:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                              check=True).stdout

    def cache(commit: str, name: str) -> pd.DataFrame | None:
        try:
            return pd.read_parquet(io.BytesIO(git("show", f"{commit}:data/cache/{name}")))
        except subprocess.CalledProcessError:
            return None

    prices = pd.read_parquet(CACHE_DIR / "commodities.parquet")
    log = git("log", "--reverse", "--format=%h %cs", "--", "data/cache/forecasts_all.parquet",
              "data/cache/positioning.parquet", "data/cache/oni.parquet").decode()
    totals = [0, 0]
    for line in log.splitlines():
        commit, day = line.split()
        forecasts, oni = cache(commit, "forecasts_all.parquet"), cache(commit, "oni.parquet")
        if forecasts is None or oni is None:
            continue
        made = pd.Timestamp(day)
        # Only what had happened by then may be settled by this step.
        known = prices[prices["date"] < made.to_period("M").to_timestamp()]
        for i, n in enumerate(record(made, _oni(oni), forecasts,
                                     cache(commit, "positioning.parquet"), known,
                                     source=f"git:{commit}")):
            totals[i] += n
    return totals[0], totals[1]


def main() -> None:
    parser = argparse.ArgumentParser(description="Append to the public track record.")
    parser.add_argument("--recover", action="store_true",
                        help="replay this repo's history first; needs a full clone")
    if parser.parse_args().recover:
        print("Recovered from git: %d calls, %d outcomes" % recover())
    calls, outcomes = record(
        pd.Timestamp.today().normalize(),
        _oni(pd.read_parquet(CACHE_DIR / "oni.parquet")),
        pd.read_parquet(CACHE_DIR / "forecasts_all.parquet"),
        pd.read_parquet(CACHE_DIR / "positioning.parquet"),
        pd.read_parquet(CACHE_DIR / "commodities.parquet"))
    print(f"Track record: {calls} new calls, {outcomes} new outcomes")
    rows = scored(load(CALLS), load(OUTCOMES))
    for model in ("Ensemble", "SARIMA", "LSTM"):
        print(f"  {model:9s} {oni_summary(rows[rows['model'] == model])}")


if __name__ == "__main__":
    main()
