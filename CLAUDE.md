# CLAUDE.md — ENSO Intelligence Platform

This file is the complete working memory for any Claude session on this repo.
Read it before touching any file. Update it whenever state changes.

---

## Project

**Name:** ENSO Intelligence Platform (`El_Nino` repo)
**What it is:** A production-grade, GitHub-portfolio El Niño / ENSO interactive
intelligence dashboard. Target aesthetic: "Bloomberg-meets-climate-science
terminal." Not a plain Streamlit app — dark, data-dense, Bloomberg-quality.

**Product thesis (LOCKED 2026-06-28):** the **"ENSO Macro Risk Desk"** — for a
macro/commodity research analyst or climate-aware PM. Job: *"when the ENSO cycle
shifts, tell me what commodity & sector exposure to reposition, and which links are
causally real vs. spurious."* Moat = causal rigor (Granger+CCM). Real audience =
recruiters for commodity/climate-risk/energy-transition research. **Implication:
DESCRIBE → PRESCRIBE** — every region/commodity ends in a positioning view
(constructive/cautious/watch + swing catalyst + risk). See `memory/product-thesis.md`.

**Owner:** Anklesh Rawat — MBA, equity research background, Python/Streamlit
proficient, sector analysis (energy transition, metals, infrastructure).
Communication style: casual ("yooo dawgggg"). Wants sharp design rationale,
flagged data caveats, clear next-step guidance.

**COMMIT POLICY (hard rule):** every commit authored by **DogInfantry**, with
**no `Co-Authored-By: Claude` trailer** and no Claude attribution anywhere in the
message. This overrides the default harness behaviour. Verify after committing:
`git log -1 --format='%B' | grep -i claude` must find nothing.

**COPY STYLE (hard rule):** no em dashes in user-facing copy, and **never** a hyphen
standing in for one, which is worse than the dash. Recast with a comma, a colon or a
full stop. Keep hyphens that do real work (area-weighted, walk-forward). En dashes in
numeric ranges (1950–2026) are correct and stay. Enforced by
`test_user_facing_copy_has_no_em_dashes` over the published prose files; browser-facing
dashboard strings were cleared in the same pass. The project description is
single-sourced in `docs/ABOUT.md` and gated by `test_about_copy_is_single_sourced`:
**edit that file, never the copies** in `README.md`, `deploy/hf/README.md` or
`web/app/layout.tsx`.

**Tech stack:** Python 3.12 (NOT 3.14) · Panel 1.9.3 · Plotly 6.x · Altair 6.x ·
statsmodels · PyTorch 2.x · xarray/netCDF4 · imdlib · pandas/numpy/scipy ·
kaleido/vl-convert (static export). No Streamlit, no pydeck, no pyEDM.

**Run a page:**
```
.venv\Scripts\activate
panel serve dashboard/pages/01_enso_monitor.py --show
```

---

## Architecture

### Data pipeline (ingest → process → cache → dashboard)

```
NOAA CPC ASCII    ──► oni_fetcher.py       ──► oni.parquet
NOAA CPC weekly   ──► weekly_nino34.py     ──► weekly_nino34.parquet (+ live read)
NOAA CPC PDF      ──► advisory_fetcher.py  ──► (live at page load, never cached)
PSL indices + CPC SOI ──► climate_indices.py ──► climate_indices.parquet
World Bank XLSX   ──► pink_sheet.py        ──► commodities.parquet
ERSSTv5 netCDF    ──► ersst_fetcher.py     ──► sst_anomaly_grids.parquet
IMD 0.25° grids   ──► imd_gridded.py       ──► monsoon_india_grid.parquet  (MANUAL, 3 GB)
data/raw/ + ONI   ──► roni_calculator.py   ──► roni.parquet
oni               ──► enso_phase_labeler   ──► enso_phases.parquet
oni + commodities ──► exposure_index.py    ──► exposure_index.parquet
oni + commodities ──► landing_causation.py ──► landing_{ccm,verdicts}.parquet
above + forecasts ──► positioning.py       ──► positioning.parquet
oni + indices     ──► analogs.py           ──► analogs.parquet
ERSST + IMD grid  ──► enso_flavor_iod.py   ──► india_{enso_iod,enso_iod_hadisst,regression,robustness,iod_now,years}.parquet

forecasting/baselines/arima_model.py    ──► arima_{forecast,backtest}.parquet
forecasting/ml_models/lstm_enso.py      ──► lstm_{forecast,backtest}.parquet
forecasting/ensemble.py                 ──► forecasts_all.parquet, skill_all.parquet
```

All caches are tracked in git (small, reproducible). Raw files (`data/raw/`, now
**3.1 GB**: ERSST netCDF + 124 IMD year-binaries) are gitignored. The dashboard reads
caches only.

### Key design decisions

- **ONI primary, RONI overlay.** ONI from CPC ASCII. RONI computed in-repo from
  ERSSTv5 (fixed 1991–2020 base) → approximate, not official.
- **SARIMA beats LSTM** on this short univariate series — framed honestly.
- **CCM is self-coded** (numpy/scipy simplex projection), not pyEDM (Windows
  multiprocessing re-spawn crashes the Panel server).
- **Granger uses detrend, not first-difference** (differencing kills the ENSO band).
- **Map uses Plotly Scattergeo, not pydeck** (WebGL is unverifiable headless).
- **Stances are computed, not typed** (`positioning.py`), gated by the causal verdict.
- **Freshness is measured net of structural label lag** (`source_registry.py`).
- **The methodology doc is the single source of truth**, rendered by page 09 and
  enforced against code by a test.

---

## File Map

### Dashboard
| File | Role |
|------|------|
| `dashboard/theme.py` | Palette (`COLORS`), `plotly_dark_layout()`, `style_figure()`, loaders, **`setup_page()`** (dark theme + `BASE_CSS`; every page calls it instead of `pn.extension`), **`NAV` / `nav_html()`** (the menu, inserted on every page by `app.py`) |
| `dashboard/region_template.py` | Generic region shell. **`stance_from_cache()` / `_apply_stance()` overlay computed stances**; `_horizon_txt()` renders lag 0 as "contemporaneous" and lag 24 as "24 mo (window edge)" |
| `dashboard/components/oni_gauge.py` · `timeseries.py` · `globe_layer.py` | Gauge, ONI series + event shading, SST map (`go.Contour` plane, Scattergeo globe) |
| `dashboard/pages/00_landing.py` | Landing — command bar, exposure choropleth, leaderboard, causation strip (Option A honest verdicts) |
| `dashboard/pages/01_enso_monitor.py` | ONI/RONI cards, gauge, series, advisory badge, weekly nowcast card |
| `dashboard/pages/02_global_map.py` | SST anomaly player (current event + 1982/1997/2015/2023), minus-1997 / minus-2015 view, Pacific-centred plane or globe, zones in El Niño months only |
| `dashboard/pages/03_forecast.py` | Fan chart, skill-vs-lead, observed-vs-forecast nowcast, **analog panel** (`build_analog_chart`, `_analog_card`) |
| `dashboard/pages/04_sector_impact.py` | Altair lag heatmap, ranked bar |
| `dashboard/pages/05_causation.py` | Leads with the surrogate-tested verdict from `landing_verdicts.parquet`; live Granger + CCM charts below are labelled exploratory |
| `dashboard/pages/06_historical.py` | Per-event cards since 1950 |
| `dashboard/pages/07_india.py` | India deep-dive. **Every number reads from a cache**, including this season's ENSO and IOD. Never type a current figure into it |
| `dashboard/pages/08_seasia.py` | SE Asia (palm oil); ENSO-phase composite = second misattribution example |
| `dashboard/pages/09_methodology.py` | **NEW.** Renders `docs/METHODOLOGY.md` directly (no second copy) |
| `dashboard/pages/14_record.py` | Track record. Every sentence with a number is computed |
| `dashboard/pages/10_status.py` | **NEW.** Source freshness table; leads with "Behind", not "Age" |

### Data ingestion
| File | Role |
|------|------|
| `data/ingest/_common.py` | `cache_path`, `is_fresh`, `save_parquet`, `get_session` |
| `data/ingest/oni_fetcher.py` | CPC ASCII ONI → `oni.parquet` |
| `data/ingest/advisory_fetcher.py` | Live CPC/IRI ENSO Diagnostic Discussion PDF |
| `data/ingest/ersst_fetcher.py` | ERSSTv5 netCDF → **wide int8 table**: one row per ocean cell (60S–60N), one `YYYY-MM` column per month in tenths of °C, plus a constant `date` the freshness checks need |
| `data/ingest/pink_sheet.py` | World Bank Pink Sheet → `commodities.parquet` |
| `data/ingest/weekly_nino34.py` | CPC **weekly** Niño-3.4; live read at page load, parquet fallback |
| `data/ingest/monsoon_fetcher.py` | IMD 36-subdivision monthly (1901–2017). Superseded for all-India; kept for provenance |
| `data/ingest/climate_indices.py` | **NEW.** CPC SOI + NOAA PSL Niño1+2,3,4 / TNI / PDO / AMO / PNA / WP + long DMI. `coverage()` flags frozen upstreams; **`model_features()` drops them before any model** |
| `data/ingest/imd_gridded.py` | **NEW.** IMD 0.25° daily grids 1901–2024 → cos(lat) area-weighted JJAS. **MANUAL, ~3 GB.** `--offline` rebuilds from disk |
| `data/ingest/source_registry.py` | **NEW.** One `Source` row per feed; `status_table()` returns FRESH/AGING/STALE/LIVE/SNAPSHOT/STATIC/MISSING |

### Data processing
| File | Role |
|------|------|
| `data/process/enso_phase_labeler.py` | `simple_phase`, `classify_intensity`, `label_phases`, `event_summary` |
| `data/process/lag_correlator.py` | `lagged_cross_correlation` (signed r by lag), `correlation_matrix`, `peak_lags` |
| `data/process/roni_calculator.py` | RONI from ERSSTv5 |
| `data/process/granger_ccm.py` | `analyze()`, self-coded `ccm_convergence()` |
| `data/process/enso_flavor_iod.py` | India engine. **`_monsoon_series()` prefers the gridded cache, falls back to subdivisions** |
| `data/process/exposure_index.py` | `REGISTRY`, `EXPOSURE_VERSION`, `index=100*(0.5C+0.5E)` |
| `data/process/landing_causation.py` | Verdicts. Emits classes `causal` / `mod` / `weak` / `none` |
| `data/process/positioning.py` | **NEW.** Computed stances: signed peak-lag r × ENSO state, causal gate, conviction haircut, `OVERRIDES` |
| `data/process/track_record.py` | Appends each month's calls and settled outcomes to `record_calls.csv` / `record_outcomes.csv`; `scored()`, `oni_summary()`. `--recover` replays git history |
| `data/process/analogs.py` | **NEW.** Nearest historical states (Euclidean, z-scored) + forward ONI paths |

### Other
| File | Role |
|------|------|
| `docs/METHODOLOGY.md` | **NEW.** Published weights, thresholds, limits, ISRO decision. Rendered by page 09, enforced by a test |
| `docs/ABOUT.md` | **NEW.** Canonical project description. README + HF card embed it between `about:start`/`about:end`; `web/app/layout.tsx` carries the one-liner. Gated by a test |
| `docs/RESOURCES.md` | **NEW.** Evaluated tools and data APIs with verdicts, secret-handling rules, known duplications, house style |
| `tests/test_core.py` | **46 tests**, no network |
| `scripts/take_screenshots.py` | Retakes the README and front-door screenshots and draws `preview.png`, the link-preview card |
| `scripts/check_pages.py` | Opens all 15 pages in Chrome; at desktop and phone size; fails on a missing menu, text under 3:1 contrast, zero-width charts, sideways scrolling or JS errors. **Run it before every push** |
| `app.py` | Entry point; `_ROUTE` maps 15 pages and inserts the menu; `start_live_feed()` polls NOAA in a thread so no page build waits on it; mounts `dashboard/api.py` via `extra_patterns` |
| `scripts/refresh_data.py` | Chains ingest→process in order; `DATE_CACHES` regression gate |
| `Dockerfile` · `requirements-space.txt` | HF Space (serve-only deps) |
| `requirements.txt` | Full deps incl. `imdlib==0.1.21` (offline only) |
| `web/` | Next.js 15 static front-door on Vercel |

---

## Current State

### Done and verified ✅
- **All 15 pages build**; 46 tests pass; deploy live and healthy.
- **Phase 2b — LSTM exogenous channels:** shipped (`a00c56c`). The extra channels
  move where skill sits rather than rescuing the model, and page 03 says so.
- **Phase 4 — JSON API:** shipped (`c42412d`). Eight endpoints under `/api`,
  mounted from `app.py` via `extra_patterns`. **No `mcp_server.py` exists**; that
  half was never built.
- **Surrogate significance:** shipped (`7ed5cc3`). No ONI→price link
  passes, so the causal gate caps **every** region at WATCH.
- **Three more regions** (`d8cddee`) and **EM-DAT bubbles** (`1ba1b73`).
- **Copy layer:** `docs/ABOUT.md` single-sources the project description across
  README, HF card and web meta, gated by `test_about_copy_is_single_sourced`.
  Em dashes removed from all published prose and every browser-facing dashboard
  string, gated by `test_user_facing_copy_has_no_em_dashes`.
- **Phase 1 — credibility layer:** computed positioning stances, source freshness
  registry, published methodology + doc-vs-code test.
- **Phase 2a/2c — signal layer:** 10 ancillary climate indices; analog engine +
  panel on page 03.
- **Phase 3 — India:** IMD 0.25° gridded rainfall 1901–2024, area-weighted;
  India engine rewired; sample size read from cache.
- **Deployed:** https://huggingface.co/spaces/DogInfantry/enso-macro-risk-desk
  (verified `RUNNING`, all routes 200, `docs/` present on the Space).

### Key analytical results as of 2026-08-07 (regime/haircut updated 2026-11-04)
- Regime (2026-12-27): **VERY STRONG EL NIÑO · 2026** (ONI +2.73 SON, the highest on
  record; weekly Niño-3.4 +3.52 4-wk). Sep/Oct 2026 caches were silently stuck at AMJ +0.98, see
  the `is_fresh()` gotcha. Conviction haircut now **inactive** (+0.91 < 1.0).
- **Analogs no longer use the DMI** (`analog-v2`, 2026-11-06), so they track the ONI
  month. PSL's HadISST DMI held them 2 months behind and showed no hindcast value;
  ERSST-derived DMI was tested and rejected (r=0.80, opposite sign May/Jun 2026). Reasoning
  and numbers at `analogs.POINT_INDICES`.
- **The September analog set is 1997 and 1982 only:** five matches, two events. The page
  now says so rather than calling it a split.
- **`lstm_exog` is still capped by PSL.** The SOI now comes from CPC (907 months identical
  to PSL's copy), but PNA, WP and DMI end 2026-07. If they trail the ONI by more than 3
  months the refresh goes red. PDO reads frozen (last value 2025-08); no model uses it.
- **Every region reads WATCH** (conviction moves with the haircut). Once the surrogate null landed, all
  seven links became `WEAK · confounded`, and the causal gate caps a weak link at
  WATCH regardless of magnitude. This is the gate working, not a placeholder.
  Peru is the only meaningfully positive `r_peak` (Vietnam's is about +0.04).
  **Do not quote a current stance in prose**; it rots on the monthly cron. The
  README used to say "India WATCH, SE Asia CAUTIOUS" and was wrong within a month.
- **India: the IOD offset's sign holds, its significance depends on specification.**
  n=124, Niño-3.4 −8.01 (p<1e-4), DMI +5.26 (p=0.0037) on ERSST, +6.28 (p=0.0043) on
  HadISST. With a year trend HadISST reads p=0.086; from 1951 neither clears 5%. **Do not
  quote p=0.0037 alone.** `india_robustness.parquet` holds the table, page 07 shows it.
- **The El Niño drought cells carry no call.** 1.00/0.80/0.43 on ERSST, 0.75/0.50/0.67 on
  HadISST, 7 of 14 seasons change cell. Never present 0.43 vs 0.80 as a hedge.
- **2026 sits outside the India regression's range:** JJAS Niño-3.4 +2.22 vs a record max
  of +1.69 (2015), and ERSST JJAS DMI read neutral (+0.05). Page 07 reports both from
  `india_iod_now.parquet`.

### Not done ❌ / deliberately deferred
- **`mcp_server.py` never built.** The API half of Phase 4 shipped; the MCP half
  did not. Do not describe it as existing.
- **CSS consolidation, half done.** `.enso-*` rules live once in `theme.BASE_CSS`; the
  page-only blocks remain, and `.chip` still means two things.
- **`emdat_disasters.parquet` is not in `data/cache/`.** The bubble overlay is
  code-complete but dark; page 02 degrades cleanly to no bubbles. Manual export
  required, by the data owner's terms.
- **Brazil is structurally incapable of a view.** `positioning.VERDICT_KEY` has no
  `Coffee, Arabica` entry, so page 11 is permanently UNTESTED and gated to WATCH.
  The fail-safe is working as designed; whether to add Arabica to the verdict pass
  is an open decision.
- **`web/` advertises 5 of 15 pages.** Its FAQ lives in `web/app/faq.ts` and also feeds the
  structured data; `web/public/llms.txt` is the AI-assistant entry point. Neither is on the
  cron, so keep monthly figures out of both.
- **New data sources evaluated, not wired.** data.gov.in Agmarknet and FRED. See
  `docs/RESOURCES.md` for endpoints, series IDs and why neither was taken.
- **IITM AISMR dropped** — TLS chain failure, see Gotchas.
- **BoM RMM/MJO dropped** — the Bureau blocks automated access, see Gotchas.

---

## Active Task

**NOTHING IN FLIGHT.** Pushed 2026-12-27 from `feat/track-record`: the public track record
(`data/process/track_record.py`, two append-only CSVs, page 14). First reading: the ensemble
ONI forecast was too low in 12 of 12 results from 3 forecasts, mean miss 0.97 °C against 1.21
for "no change", inside its 90% range 4 times of 12. Published as is.

Pushed 2026-12-27 from `feat/fresh-prices`: commodity prices extended from
2024-12 to 2026-11 and refreshed monthly from now on; cross-map skill scored on every point.
Result: still 0 of 7 links pass, every stance WATCH. Soybeans moved WEAK to NONE although it
beats its null (p=0.006): Granger fires at 0 of 24 lags. **Owner may want to look at that rule;
do not relax it to admit one result.**

All four phases of the plan approved 2026-12-27 are live: readability,
menu, NOAA polling and corrected claims; the map player; phone layout, shareable URLs, click-
through and unified hover; CDN scripts, link previews, Space tags and fresh screenshots. All
14 live pages passed `scripts/check_pages.py --base` at desktop and phone size. Every preview
tag points at `el-nino-green.vercel.app/assets/preview.png`, so keep that file and domain.

Watch the 2027-01-06 refresh: the first cron run to write the wide SST cache.

**Owner decisions outstanding:**
- No LICENSE file, though the copy says open source.

---

## Next Steps (ordered)

1. **Owner decisions** above. The shared stylesheet now exists (`theme.BASE_CSS`); the
   remaining page-only blocks can fold in as they are touched.
2. **`web/` front door.** It shows 5 of 15 pages. First thing a recruiter sees.
3. **Decide the Brazil question.** Either add `Coffee, Arabica` to
   `landing_causation.LINKS` so page 11 can carry a verdict, or state on the page
   why it cannot. Right now it silently reads WATCH forever.
4. **Optional data work.** data.gov.in Agmarknet mandi prices, or FRED as a cross-check on
   the Pink Sheet. Both are parallel caches, never splices.
   `docs/RESOURCES.md` has the endpoints and the reasoning.
5. **Optional:** `mcp_server.py` (stdio, offline only), Perspective pivot grid for
   the exposure table (see `docs/RESOURCES.md` on how to verify it headless).

---

## Deployment

**Live:** https://huggingface.co/spaces/DogInfantry/enso-macro-risk-desk
(app host `doginfantry-enso-macro-risk-desk.hf.space`). Docker SDK, free `cpu-basic`.

- `app.py` serves the landing at `/` and 10 pages at route slugs.
- `.github/workflows/deploy-hf.yml` — push to `master` syncs `dashboard/`,
  `data/cache/`, `data/process/`, `data/ingest/`, **`docs/`**, `app.py`, `Dockerfile`,
  `requirements-space.txt` to the Space. Token = repo secret `HF_TOKEN`.
- `.github/workflows/refresh-data.yml` — 6th monthly; runs `scripts/refresh_data.py`,
  commits only if caches changed, then explicitly dispatches the deploy (a
  `GITHUB_TOKEN` push does not trigger other workflows).
- `.github/workflows/keepalive.yml` — 6-hourly ping.
- `web/` — Next.js static front-door on Vercel.

---

## Gotchas

### The track record files are append-only
Never edit, reorder or regenerate `data/cache/record_*.csv`, and never re-run `--recover` over
them. A wrong entry stays, with a note on the page. Tests pin the recovered rows by hash and
compare the rest with `HEAD`. Rules are published in `docs/METHODOLOGY.md`.

### `:host` in `raw_css` styles every component, not the page
Panel injects `raw_css` into each component's shadow root. `:host { background }` painted a
page-coloured box inside every card, and text colour set on `body` never arrives: without
`theme="dark"` Panel writes near-black labels, which shipped for months behind HTTP 200s.
Use `setup_page()`, and never call `pn.extension` from a page.

### Phones: the CSS and the figure are separate problems
`BASE_CSS` stacks every `pn.Row` under 768 px and needs the viewport tag in `app.PAGE_HEAD`.
Inside a Plotly figure CSS cannot reach, so `theme.is_phone()` (user agent) wraps titles,
moves legends and turns off drag-zoom, which would otherwise swallow scrolling. Panel also
writes the summed width of fixed columns on every ancestor as `min-width`; the CSS undoes it.

### Shareable URLs go through `url_pick` / `url_keeper`, not `location.sync`
Panel's sync uses `pushState` (every slider step is one more Back press) and turns a bad
value into the first option without a word.

### Plotly 3.6 ignores a hover format that starts with a plus
`%{y:+.2f}` prints every decimal. Use `%{y:.2f}`; a test enforces it.

### `css_classes` land on the shadow host
Style a pane's own content with `:host(.name) h2`, not `.name h2`. The Methodology page's
whole stylesheet matched nothing until 2026-12-27.

### The Space cannot be recreated for free
New Docker Spaces need a paid plan and this account is on the free one. Do not delete,
duplicate or pause it. Test locally with `scripts/check_pages.py` before pushing.

### NOAA revises recent ERSST months, so never mix two downloads
Between the November and December 2026 releases the Oct Niño-3.4 box mean moved from +3.07
to +3.23. The map and RONI caches must come from the same raw file;
`test_map_and_roni_come_from_the_same_ersst_release` fails if they do not.

### Panel's Plotly pane drops `go.Frame`
Animate from the server with `DiscretePlayer`. Keep it under 100 stops, since the handle is
misplaced beyond that, and update one persistent `pane.object` so zoom survives.

### Commit authorship
Author **DogInfantry**, **never** a `Co-Authored-By: Claude` trailer. See the hard
rule under **Project**.

### GateGuard fact-forcing hook
Every first Write/Edit per file and the first Bash call demand a "facts" preamble
(importers, affected API, data schemas, verbatim user instruction) before the tool
runs. It is not a bug. Supply the facts and retry the identical call. `ECC_GATEGUARD=off`
disables it. **Batched edits partially apply** — if two edits are sent together, one
can land while the other is gated, leaving the file half-edited. Re-check before retrying.

### The ONI is labelled by its CENTER month — that is NOT staleness
A 3-month running mean stored under its centre month, so a current value looks ~2.5
months old. `source_registry.expected_lag_days` (75 for the ONI) exists precisely for
this. **The first cut of the freshness module reproduced the 2026-07-30 false alarm
inside the tool built to prevent it** — it called a current ONI STALE at 98 days.
Always measure lateness net of structural label lag.

### `is_fresh()` trusts mtime, and CI resets every mtime
`_common.is_fresh` decides cache freshness from file mtime. A CI checkout stamps every
committed parquet with mtime = now, so any fetcher run without `--no-cache` silently
re-serves the committed file. This froze the ONI at AMJ 2026 through the Sep and Oct
2026 crons while both went green. **Every fetcher in `refresh_data.py` needs
`--no-cache`.** The refresh now also fails if `source_registry` calls the ONI STALE.

### Never type a figure into a region page
`RegionConfig` invites it. Verdict stats move on every refresh (Peru's p went 0.078 to 0.066
in three months), and four pages carried invented rainfall under an "illustrative" footnote.
Use `region_template.region_numbers`, `price_kpis`, `latest_index`, `event_row`. A figure with
no cache behind it is removed, and `test_region_pages_read_their_figures_from_the_caches`
guards the KPIs and hotspots. Page-level physical notes in `event_row` and the impact chips
are still typed and unsourced. Report a price window with both its high and its end: fishmeal
rose 29% after Jun 1997 and ended the window down 3%.

### Frozen upstreams that still return HTTP 200
- CPC `wksst8110.for` — frozen at 2021-01-27. Only `wksst9120.for` is live.
- PSL `amon.us.data` (AMO) — frozen at 2023-01. `climate_indices.coverage()` flags
  anything >400 d behind the pack; **`model_features()` drops it at the source**.
- PSL `pdo.data` — ~11 months behind. Passes the frozen test but is the laggard, and
  because a state vector needs every feature it dragged the analog query back a year.
  **Deliberately excluded from `analogs.POINT_INDICES`.**

### Sources deliberately not used
- **Bureau of Meteorology (RMM/MJO)** — returns a block page: the Bureau "does not
  support web scraping… you should stop." Data owner declining; do not work around.
- **IITM AISMR** (`mol.tropmet.res.in`) — incomplete TLS chain that Python rejects and
  browsers silently repair. `verify=False` in a pipeline that commits unattended would
  admit unauthenticated data into the caches the causal work rests on. Dropped.
- **ISRO/MOSDAC/Bhoonidhi/IIRS** — INSAT-3D sits at 82°E, so its disk spans ~1°E–163°E
  and **physically cannot see Niño-3.4 (170°W–120°W)**. Impact-side instruments only.
  MOSDAC and Bhoonidhi are auth-gated scene archives. IIRS is a training institute.
  Full reasoning in `docs/METHODOLOGY.md`.

### Verdict class literals
`landing_causation._verdict()` emits `causal` / `mod` / `weak` / `none`. `positioning.py`
gates on `("causal", "mod")`. It originally tested for `"strong"`, which is never
emitted — a genuinely CAUSAL link would have been silently capped at WATCH. Covered by
a test now.

### pandas turns None into NaN in float columns
`status_table()` returns `None` ages for sources with no cache; pandas stores them as
`NaN`, so `is None` misses them and `int(NaN)` raises. Use `pd.isna()`.
Also: `df.sub` is the subtract **method** — `j.sub` silently returns a bound method
instead of a column. Use `df["sub"]`.

### Sample length can change a conclusion
The IMD grid was first pulled from 1950 on the reasoning that pre-1950 has no ONI to
pair with — but the India regression uses ERSST-derived Niño-3.4/DMI, which run to 1854.
At n=75 the IOD term read p=0.059 (marginal); at n=124 it is p=0.0037. **Check what a
cutoff actually costs the specific estimator before choosing it.**

### The gridded India series approximates, does not reproduce, official AISMR
1971–2020 normal 858.9 mm vs IMD's published ~868 (within 1.1%); r=0.945 vs the old
subdivision series. But 2009 reads −15.0% against a cited ~−22% — IMD weights its own
subdivisions rather than cos(lat) grid cells. **Never quote these as IMD's published
departures.** The old unweighted subdivision mean sat at ~1045 mm, ~20% too high — that
was the real cause of the r=0.77 caveat.

### Python version — 3.12, not 3.14
System default is 3.14, which lacks wheels for the Phase-2 stack. Always activate `.venv`.

### Windows console encoding
`UnicodeEncodeError` on `−`, `ñ`, `°` under cp1252. Always run with
`PYTHONIOENCODING=utf-8`.

### Verifying Panel pages
Import the module (that runs `build_app()` / `build_region`) and export figures via
kaleido. For the LIVE Space, `get_page_text`/curl return **empty** — Panel mounts into
shadow DOM; walk `shadowRoot`s via JS eval, and allow ~30 s after a deploy. **HTTP 200
is not proof**: page 09 returns 200 while rendering its "docs not found" fallback, so
also check `HfApi().list_repo_files(...)`.

### kaleido Timestamp serialization
A single-point marker trace must pass a Series slice (`x.iloc[[-1]]`), never a
list-wrapped scalar (`[x.iloc[-1]]`).

### Peak lags on the search boundary
`lagged_cross_correlation` searches lags 0–24. Cocoa and Arabica peak at exactly 24 —
the true peak may lie outside the window, so it must not be read as a horizon. Rendered
as "24 mo (window edge)"; lag 0 renders as "contemporaneous".

### Other standing gotchas
- **Commodity prices are two editions of one World Bank series.** Through 2024-12 the
  full-precision workbook, held in the cache; after that whatever `pink_sheet.py` finds linked
  on the World Bank page, which rounds (sugar 1968: 0.04 against 0.0414). `extend()` raises if
  the overlap disagrees by more than 2%. Never replace the history with the current edition.
  A failed fetch serves the old cache, so the refresh goes red once prices are STALE.
- Commodity moves on page 06 are gated to landmark events only.
- `git pull --rebase` before pushing: the monthly cron commits to `master` unattended.
- `.claude/data/` holds plugin sqlite scratch DBs — gitignored.
- **jq is NOT installed.** Use PowerShell `ConvertFrom-Json` or sed/grep.
- Design mockups live in gitignored `.superpowers/brainstorm/`.
