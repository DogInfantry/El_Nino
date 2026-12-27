"""Monthly data refresh — runs the existing pipeline modules in dependency order.

Usage (from the repo root, any Python works — it shells out to .venv):
    python scripts/refresh_data.py            # full refresh
    python scripts/refresh_data.py --no-lstm  # skip the slow LSTM re-train

Each step is an existing module's own `__main__` block; this script adds no
pipeline logic of its own. After a clean run: review `git diff data/cache`,
commit, push — the HF Space redeploys itself (deploy-hf.yml watches
data/cache/**). NOAA CPC publishes the new ONI value ~5th of each month, so
run this shortly after that. The Vercel front-door is static — never needs
a data refresh.

Deliberately NOT run: monsoon_fetcher.py (static 1901-2017 dataset),
advisory_fetcher.py (fetched live at page load), lag_correlator / granger
(computed on-demand in pages 04/05).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():  # non-Windows fallback
    PY = ROOT / ".venv" / "bin" / "python"
if not PY.exists():  # no .venv at all (CI runner) — reuse this interpreter
    PY = Path(sys.executable)

# (label, module path) in dependency order.
STEPS = [
    # --no-cache: is_fresh() trusts file mtime, and a CI checkout stamps every
    # committed cache with mtime = now. Without it the ONI was re-served from the
    # committed parquet on every run after Aug 2026 and never moved past AMJ.
    ("ONI (CPC ascii)",          "data/ingest/oni_fetcher.py --no-cache"),
    # Cheap (one small text file) and the freshest number on the desk. The pages
    # read it live; this only refreshes the offline-fallback snapshot.
    ("Weekly Nino-3.4 snapshot", "data/ingest/weekly_nino34.py"),
    # Cheap text files. Independent of the ONI, so order vs ERSST does not matter.
    ("Ancillary climate indices", "data/ingest/climate_indices.py"),
    # --no-cache: their 30-day caches can straddle a month boundary and miss
    # the newly published ERSST month (raw netCDF is also cleared below).
    ("ERSSTv5 grids (~150MB download)", "data/ingest/ersst_fetcher.py --no-cache"),
    ("RONI",                     "data/process/roni_calculator.py --no-cache"),
    ("ENSO phases",              "data/process/enso_phase_labeler.py"),
    ("Commodities (Pink Sheet)",  "data/ingest/pink_sheet.py --no-cache"),
    ("SARIMA forecast+backtest", "forecasting/baselines/arima_model.py"),
    ("LSTM forecast+backtest (slow, torch)", "forecasting/ml_models/lstm_enso.py"),
    # Paired input-width experiment, not an ensemble member. Runs after the member so a
    # --no-lstm refresh skips both (the filename carries "lstm" for exactly that reason)
    # and never leaves a variant comparison scored against a different ONI vintage.
    ("LSTM exogenous-channel comparison (slow, torch)",
     "forecasting/ml_models/lstm_exog.py"),
    ("Ensemble + skill",         "forecasting/ensemble.py"),
    ("Exposure index",           "data/process/exposure_index.py"),
    ("Landing causation verdicts", "data/process/landing_causation.py"),
    # Must follow the verdicts: the causal gate caps a WEAK link at WATCH.
    ("Positioning stances",       "data/process/positioning.py"),
    # Needs both the ONI and the ancillary indices; raises if an index lags too far.
    ("Analog months",             "data/process/analogs.py"),
    ("India ENSO x IOD engine",  "data/process/enso_flavor_iod.py"),
    # After every input it logs, before the tests that check nothing old was touched.
    ("Track record (append-only)", "data/process/track_record.py"),
    ("Unit tests (sanity gate)", "tests/test_core.py"),
]

DATE_CACHES = [
    "oni.parquet", "roni.parquet", "enso_phases.parquet",
    "sst_anomaly_grids.parquet", "forecasts_all.parquet",
    "weekly_nino34.parquet", "positioning.parquet", "commodities.parquet",
]


def cache_dates() -> dict[str, str]:
    import pandas as pd  # deferred so the run starts printing immediately
    out = {}
    for name in DATE_CACHES:
        p = ROOT / "data" / "cache" / name
        if not p.exists():
            out[name] = "MISSING"
            continue
        df = pd.read_parquet(p)
        col = next((c for c in df.columns if "date" in c.lower() or "month" in c.lower()), None)
        out[name] = str(df[col].max())[:10] if col else f"{len(df)} rows"
    return out


def main() -> int:
    skip_lstm = "--no-lstm" in sys.argv
    before = cache_dates()

    # Force a fresh ERSST download: the fetcher's 30-day raw cache can straddle
    # a month boundary and miss the newly published month (bit us 2026-07-10:
    # raw from Jun 25 was "fresh" but lacked June). 150 MB monthly is fine.
    raw = ROOT / "data" / "raw" / "ersst_v5_sst.mnmean.nc"
    if raw.exists():
        raw.unlink()
        print("-- CLEAR data/raw ERSST netCDF (forces re-download of newest month)")

    for label, rel in STEPS:
        if skip_lstm and "lstm" in rel:
            print(f"-- SKIP  {label}")
            continue
        print(f"== RUN   {label}  ({rel})", flush=True)
        r = subprocess.run(
            [str(PY), *rel.split()], cwd=ROOT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        if r.returncode != 0:
            print(f"!! FAILED at '{label}' (exit {r.returncode}). Caches from earlier "
                  "steps are already updated; fix and re-run — steps are idempotent.")
            return r.returncode

    after = cache_dates()
    print("\nCache freshness (max date, before -> after):")
    for name in DATE_CACHES:
        mark = "  (unchanged)" if before[name] == after[name] else ""
        print(f"  {name:28s} {before[name]} -> {after[name]}{mark}")

    # Regression gate. This is what makes an unattended CI refresh safe to commit:
    # a cache must never come back MISSING or with an OLDER max date than it had.
    # ponytail: date monotonicity only — a truncated series drops its max date too,
    # so a separate row-count check would earn nothing.
    regressions = [
        f"{name}: {before[name]} -> {after[name]}"
        for name in DATE_CACHES
        if after[name] == "MISSING"
        or (before[name] not in ("MISSING",) and after[name] < before[name])
    ]
    if regressions:
        print("\n!! REGRESSION — refusing to vouch for these caches:")
        for r in regressions:
            print(f"   {r}")
        print("Do NOT commit. Investigate upstream before pushing.")
        return 1

    # Staleness gate. The regression gate only catches a date going BACKWARDS; a
    # cache that silently stops moving passed it for two months. Measured net of
    # the ONI's centre-month label lag, so a current value is not a false alarm.
    # Commodities are here because pink_sheet.py serves the old cache when a fetch fails,
    # and their address changes: silence would look like success. Two missed releases trip it.
    # ponytail: these two only. PDO sits behind by design.
    sys.path.insert(0, str(ROOT))
    from data.ingest.source_registry import status_table
    table = status_table().set_index("cache")
    for cache in ("oni.parquet", "commodities.parquet"):
        row = table.loc[cache]
        if row["status"] == "STALE":
            print(f"\n!! {row['name']} is STALE after refresh (latest {row['latest']:%Y-%m}, "
                  f"{row['behind_days']:.0f} d behind net of label lag). Do NOT commit.")
            return 1

    print("\nNext: git diff data/cache  ->  commit  ->  push (HF Space redeploys itself).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
