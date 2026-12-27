"""Fetch ERSSTv5 and build SST-anomaly grids for the global map.

ERSSTv5 (NOAA, 2°x2°, monthly, 1854-present) is free and needs no auth. The raw
netCDF is ~150 MB so it lives in gitignored ``data/raw/``; this module computes
anomalies against a 1991–2020 climatology and persists only the months the map's
player steps through: the current event window plus the landmark El Niños.

Data source (free, no auth)
---------------------------
https://downloads.psl.noaa.gov/Datasets/noaa.ersst.v5/sst.mnmean.nc

Output
------
``data/cache/sst_anomaly_grids.parquet``, one row per ocean cell, 60°S–60°N:
    date (datetime64, constant: the newest month) · lat · lon (−180..180) ·
    one int8 column per month, named ``YYYY-MM``, in tenths of a degree C

Wide and int8 because this file is committed every month. Old month columns are
byte-identical between refreshes, so git stores about 10 KB per refresh for five times
the months the previous long table held at 60 KB. ``date`` is there for the two checks
that read a cache's vintage: ``refresh_data.cache_dates`` and ``source_registry``.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd
import xarray as xr

from _common import CACHE_DIR, PROJECT_ROOT, get_session, is_fresh

logger = logging.getLogger(__name__)

ERSST_URL = "https://downloads.psl.noaa.gov/Datasets/noaa.ersst.v5/sst.mnmean.nc"
RAW_DIR = PROJECT_ROOT / "data" / "raw"
RAW_FILE = RAW_DIR / "ersst_v5_sst.mnmean.nc"

CLIM_BASE = ("1991-01-01", "2020-12-31")
# Each landmark contributes its onset year and the year after.
LANDMARK_YEARS = (1982, 1997, 2015, 2023, 2026)
LAT_LIMIT = 60  # poleward cells are mostly sea ice, whose anomaly reads as a flat zero


def download_raw(*, max_age_days: float = 30.0) -> Path:
    """Download the ERSSTv5 netCDF to data/raw (cached up to ``max_age_days``)."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if is_fresh(RAW_FILE, max_age_days):
        logger.info("Using cached ERSST netCDF: %s", RAW_FILE)
        return RAW_FILE
    logger.info("Downloading ERSSTv5 (~150 MB)…")
    with get_session().get(ERSST_URL, stream=True, timeout=300) as resp:
        resp.raise_for_status()
        tmp = RAW_FILE.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                fh.write(chunk)
        tmp.replace(RAW_FILE)
    logger.info("Saved %s (%.1f MB)", RAW_FILE, RAW_FILE.stat().st_size / 1e6)
    return RAW_FILE


def window_months(latest: pd.Timestamp) -> list[str]:
    """Every month the player offers, oldest first, as ``YYYY-MM``.

    The current window opens the January before the latest month's year, so the quiet
    months ahead of an onset stay in view and it rolls forward by itself.
    """
    spans = [(y, pd.Timestamp(y + 1, 12, 1)) for y in LANDMARK_YEARS]
    spans.append((latest.year - 1, latest))
    months = {f"{m:%Y-%m}" for y, end in spans
              for m in pd.date_range(f"{y}-01-01", min(end, latest), freq="MS")}
    return sorted(months)


def encode_wide(fields: dict[str, pd.Series]) -> pd.DataFrame:
    """``{YYYY-MM: anomaly indexed by (lat, lon)}`` -> the wide int8 cache table."""
    wide = pd.DataFrame(fields).dropna()
    # int8 tenths hold ±12.7 °C; the 60S-60N field has stayed within -7.6..+6.6 since 1950.
    out = (wide * 10).round().clip(-127, 127).astype("int8").reset_index()
    out["lat"] = out["lat"].astype("int8")
    out["lon"] = ((out["lon"] + 180) % 360 - 180).astype("int16")
    out = out.sort_values(["lat", "lon"], ignore_index=True)
    out.insert(0, "date", pd.Timestamp(f"{max(fields)}-01"))
    return out


def build_anomaly_grids(path: Path | None = None) -> pd.DataFrame:
    """Compute the player's anomaly fields as the wide cache table."""
    with xr.open_dataset(path or RAW_FILE) as ds:
        sst = ds["sst"].where(abs(ds["lat"]) <= LAT_LIMIT, drop=True)
        clim = sst.sel(time=slice(*CLIM_BASE)).groupby("time.month").mean("time")
        times = pd.DatetimeIndex(ds["time"].values)
        fields = {}
        for month in window_months(times[-1].normalize().replace(day=1)):
            ts = pd.Timestamp(f"{month}-01")
            anom = sst.sel(time=ts, method="nearest") - clim.sel(month=ts.month)
            fields[month] = anom.to_series().dropna()
    return encode_wide(fields)


def get_sst_grids(*, use_cache: bool = True, max_age_days: float = 30.0) -> pd.DataFrame:
    """Return the wide anomaly table, building from raw netCDF if needed."""
    out_path = CACHE_DIR / "sst_anomaly_grids.parquet"
    if use_cache and is_fresh(out_path, max_age_days):
        logger.info("Using fresh SST grid cache: %s", out_path)
        return pd.read_parquet(out_path)
    download_raw(max_age_days=max_age_days)
    grids = build_anomaly_grids()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    grids.to_parquet(out_path, index=False, compression="zstd", compression_level=19)
    return grids


def main() -> None:
    parser = argparse.ArgumentParser(description="Build ERSSTv5 SST anomaly grids.")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    grids = get_sst_grids(use_cache=not args.no_cache)
    months = [c for c in grids.columns if c not in ("date", "lat", "lon")]
    values = grids[months]
    print(f"SST anomaly grids: {len(grids):,} ocean cells x {len(months)} months")
    print(f"Months: {months[0]} … {months[-1]}")
    print(f"Anomaly range: {values.min().min() / 10:+.1f} … {values.max().max() / 10:+.1f} °C")
    print(f"Saved: {CACHE_DIR / 'sst_anomaly_grids.parquet'}")


if __name__ == "__main__":
    main()
