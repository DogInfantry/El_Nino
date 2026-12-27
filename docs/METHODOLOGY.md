# Methodology: ENSO Macro Risk Desk

`exposure-v2 (2026-08-08)` · `stance-v1 (2026-08-07)`

Every number this desk shows is either **computed** from a public source or **curated** by
hand. This page says which is which, publishes the weights, and states the limits. If a
figure is not derived here, it is not on the desk.

---

## What this desk is, and is not

**It is** a triage tool for one question: when the ENSO cycle shifts, which commodity and
regional exposures are worth re-examining, and which apparent links do not survive causal
testing.

**It is not** a trade recommendation, a price forecast, a backtested signal, or investment
advice. The stances are formula outputs over one correlation and one causal test. Nothing
here has been validated against realised P&L, and no claim of predictive skill is made for
the positioning layer.

The honest headline from our own data: **ENSO → commodity-*price* links do not survive
causal testing.** Of seven tested links, **none** clears the bar, which asks for both
Granger support and cross-map skill that beats a phase-randomized null preserving each
series' own seasonality. The clean, strong ENSO signal lives on the climate and production side
(monsoon rainfall, Maritime Continent drought), not in noisy monthly prices. Any page that
implied otherwise would be selling a story the data does not support.

---

## Computed vs curated

| Layer | Status | Source |
|---|---|---|
| ONI, weekly Niño-3.4, ERSSTv5 grids, commodity prices | computed | NOAA CPC / NOAA PSL / World Bank |
| RONI | computed, **approximate** | in-repo from ERSSTv5, fixed 1991–2020 base |
| ENSO phases, event tiers | computed | in-repo from the ONI |
| SARIMA / LSTM / ensemble forecasts | computed | in-repo |
| Granger + CCM verdicts | computed | in-repo |
| Exposure Index, factor `C` | computed | peak lagged correlation |
| Exposure Index, factor `E` | **curated** | public production/export shares |
| Positioning badge, conviction, horizon | computed | this page's rules |
| Catalyst / key-risk text, hotspot annotations | **curated** | editorial |

---

## Exposure Index (`exposure-v2`)

A **constructed** score ranking ENSO-exposed agricultural exporters. Labelled as
constructed everywhere it appears; it is not an observed quantity.

```
index = 100 * (0.5 * C + 0.5 * E)
```

- **`C`, link strength (computed).** Peak `|r|` between the ONI and the country's dominant
  Pink Sheet commodity over lags 0–24 months, both series linearly detrended, scaled so
  `|r| = 0.45` maps to `C = 1.0` and clipped there. `|r| ≈ 0.45` is strong for a detrended
  ENSO–price link; the cap stops one outlier dominating the ranking.
- **`E`, structural exposure (curated).** The country's reliance on that commodity,
  global market share × agricultural weight, 0–1, from public FAO/USDA production shares.
  **These are editorial judgements**, reviewed by hand, not fitted to anything.

`sign` (`dry` / `wet` / `mixed`) is the climate direction, used for the choropleth's
diverging palette. It is **not** a price direction.

| iso3 | Country | Commodity | C (computed) | E (curated) | Index | sign |
|---|---|---|---|---|---|---|
| IDN | Indonesia | Palm oil | 0.55 | 0.85 | 70.0 | dry |
| AUS | Australia | Wheat, US HRW | 0.62 | 0.65 | 63.3 | dry |
| MYS | Malaysia | Palm oil | 0.55 | 0.70 | 62.5 | dry |
| CIV | Côte d'Ivoire | Cocoa | 0.35 | 0.90 | 62.5 | dry |
| PER | Peru | Fish meal | 0.39 | 0.85 | 62.1 | wet |
| GHA | Ghana | Cocoa | 0.35 | 0.80 | 57.5 | dry |
| IND | India | Sugar, world | 0.29 | 0.80 | 54.6 | dry |
| ARG | Argentina | Soybeans | 0.38 | 0.70 | 54.2 | mixed |
| THA | Thailand | Sugar, world | 0.29 | 0.60 | 44.6 | dry |
| VNM | Vietnam | Coffee, Robusta | 0.14 | 0.70 | 41.9 | dry |
| USA | United States | Soybeans | 0.38 | 0.45 | 41.7 | mixed |
| BRA | Brazil | Coffee, Arabica | 0.07 | 0.75 | 41.0 | mixed |

Values from the December 2026 refresh. Half the score is data, half is a documented opinion. Treat the ranking as opinionated.

---

## Causal verdicts

Granger causality (linear **detrend**, never first-differencing, because differencing monthly data
is a high-pass filter that kills the low-frequency ENSO band and makes everything look
null) plus self-coded Convergent Cross Mapping, both at `maxlag = 24`, `α = 0.05`.
`sig` = the count of lags with `p < α`; `converges` = forward CCM skill rising with library
size; `rho_end` = forward `ρ` at the largest library.

### Surrogate significance (added 2026-08-07)

A raw `ρ` is not evidence. Cross-map skill is high between **any** two smooth, seasonal
series, coupled or not: two independent sine-plus-noise series sharing only an annual
cycle score `ρ ≈ 0.83` in this engine. A bare `rho_end ≥ 0.30` threshold was therefore
measuring smoothness as much as coupling.

Each link's forward `ρ` is now tested against **500 phase-randomized (Ebisuzaki)
surrogates** of the ONI. The surrogate preserves the amplitude spectrum exactly, so the
annual cycle, the persistence and the smoothness all survive, and it randomizes only the
Fourier phases, destroying the phase-locking that carries coupling. Skill that beats that
null is skill shared seasonality cannot explain.

`p` is one-sided, `(k+1)/(n+1)` where `k` counts surrogates scoring at least the observed
`ρ`. That form can never report `p = 0`, which a finite ensemble cannot justify. Only the
ONI→target direction at the largest library is tested, which is the number the verdict
rests on.

| Verdict | Rule |
|---|---|
| `CAUSAL` | `sig ≥ 3` **and** converges **and** `rho_end ≥ 0.30` **and** `p < α` |
| `MODERATE` | `sig ≥ 3` **and** converges **and** `p < α` |
| `WEAK · confounded` | `sig ≥ 2` **or** converges |
| `NONE` | otherwise |

An untested link does not pass. A missing or failed surrogate run leaves `p = NaN`, and the
gate treats that as failure, so a silent error downgrades rather than promotes.

Skill is scored on **every** embedded point. Until 2026-12-27 it was scored on 200 points
drawn at random, and that draw alone moved Robusta's `ρ` between 0.04 and 0.35 across seeds.
The `ρ` shown is the one the `p` was computed for.

**Results at the December 2026 refresh: none of the seven links survives.** These figures are
dated; the landing strip carries the current ones. Palm oil (`p = 0.26`) and Wheat
(`p = 0.07`) were `MODERATE` before the surrogate gate and no longer are. Robusta, whose raw
`ρ = 0.32` this desk once quoted as its strongest causal evidence, sits level with its null:
`ρ = 0.21` against `0.21`.

**Soybeans is the instructive case.** It has the highest `ρ` on the board (`0.28`) and beats
its null comfortably (`p = 0.006`), yet reads `NONE`, because Granger fires on 0 of 24 lags and
the skill does not grow with library size. A nonlinear link that Granger cannot see is
possible, and this table does not rule one out. The rule asks for both tests all the same, and
it was written before this result, so it is not relaxed to admit it.

Granger over-detects (palm fires on 14 of 24 lags), CCM declines to confirm it, and the
surrogate test declines to confirm CCM, which is the whole reason all three are run.

The live charts on page 05 do **not** run surrogates: 500 extra cross-map passes per
commodity is a precompute cost, not a page-load cost. That page therefore leads with the
surrogate-tested verdict from the same cache as the landing strip, and labels the live
reading beneath it as exploratory.

---

## Positioning stances (`stance-v1`)

Recomputed every month by `data/process/positioning.py`, after the verdicts it depends on.

1. **`r_peak`, `L`.** Signed Pearson r at the peak-`|r|` lag over 0–24 months, detrended.
   The Exposure Index deliberately discards this sign; the stance needs it, because it says
   whether a warm ENSO pushes that price up or down.
2. **`state`.** The forcing the lagged price will respond to, in ONI standard deviations:
   the mean of the latest observed ONI and the ensemble path over the next `L` months. A
   stance therefore inherits the forecast's decay instead of freezing today's reading.
3. **`impact = r_peak × state`**.
4. **Causal gate.** Only `CAUSAL` and `MODERATE` links may carry a direction. `WEAK`,
   `NONE` and untested links are capped at **WATCH** however large `impact` is. This is the
   misattribution guard applied to the prescription, not just to the description.
5. **Noise floor.** `|impact| < 0.25` ⇒ WATCH.
6. **Direction.** `impact > 0` ⇒ CONSTRUCTIVE, `impact < 0` ⇒ CAUTIOUS.
7. **Conviction (1–4).** Seeded by verdict class (`causal` 4, `mod` 3, `weak` 2, `none` /
   untested 1); `+1` if `|impact| ≥ 0.60`; `−1` if observed-minus-forecast exceeds `1.0 °C`;
   clamped to 1–4.
8. **Overrides.** `positioning.OVERRIDES` lets a human pin a badge. An override renders
   *as* an override with its written reason, because a formula cannot see an export-policy
   catalyst, but it should not pretend the pin was computed either.

### Worked example: output on 2026-08-07

This is a dated snapshot, kept to show how the numbers combine. Stances are re-estimated on
every monthly refresh, so the current values are on each region page and at `/api/positioning`.

That month the regime read **WEAK EL NIÑO · 2026 · STRENGTHENING**. Observed-minus-forecast was
**+1.01 °C**, past the 1.0 tolerance, so the conviction haircut was **active on every row**,
because the ensemble decayed toward neutral while the observed weekly read +2.15, and the desk
does not get to ignore that disagreement.

| iso3 | Commodity | r_peak | Lag | Impact | Verdict | Stance | Conv. |
|---|---|---|---|---|---|---|---|
| AUS | Wheat, US HRW | −0.270 | 4 mo | −0.397 | WEAK | ● WATCH | 1/4 |
| MYS | Palm oil | −0.259 | contemp. | −0.306 | WEAK | ● WATCH | 1/4 |
| IDN | Palm oil | −0.259 | contemp. | −0.306 | WEAK | ● WATCH | 1/4 |
| PER | Fish meal | **+0.191** | 8 mo | +0.268 | WEAK | ● WATCH | 1/4 |
| ARG | Soybeans | −0.173 | contemp. | −0.204 | WEAK | ● WATCH | 1/4 |
| USA | Soybeans | −0.173 | contemp. | −0.204 | WEAK | ● WATCH | 1/4 |
| GHA | Cocoa | −0.190 | 24 mo † | −0.188 | WEAK | ● WATCH | 1/4 |
| CIV | Cocoa | −0.190 | 24 mo † | −0.188 | WEAK | ● WATCH | 1/4 |
| IND | Sugar, world | −0.138 | 12 mo | −0.136 | WEAK | ● WATCH | 1/4 |
| THA | Sugar, world | −0.138 | 12 mo | −0.136 | WEAK | ● WATCH | 1/4 |
| BRA | Coffee, Arabica | −0.066 | 24 mo † | −0.065 | UNTESTED | ● WATCH | 1/4 |
| VNM | Coffee, Robusta | +0.038 | 12 mo | +0.037 | WEAK | ● WATCH | 1/4 |

`PER` is the registry's only `wet`-sign row and the only meaningfully **positive** `r_peak` on
the desk. Every other entry is a drought story where El Niño suppresses supply; Peru is the
opposite and oldest mechanism: warm coastal water shuts down the Humboldt upwelling, the
anchoveta fishery closes, and fishmeal tightens about eight months later. It had the most
Granger support on the desk: **21 of 24 lags** significant, cross-map `ρ = 0.29` against a
seasonal null of `0.10`, and a surrogate `p = 0.078`, which does not clear `α = 0.05`.
So it stayed `WEAK · confounded` and `● WATCH`. Being the best available link does not earn
a promotion; clearing the bar does.

**Every row read WATCH at conviction 1/4.** That is the surrogate gate arriving at the
positioning layer: with no link clearing the causal test, nothing is entitled to carry a
direction, and a desk that still printed CAUTIOUS on palm oil would be asserting exactly
the confidence its own evidence just withdrew. The flatness is the finding, not a bug,
the directional work belongs on the climate and production side, where the signal is real.

These figures move every month. They are regenerated by the cron, not typed, so the table is
a snapshot of the committed cache, and the live values are on the desk itself.

### Known limitations

- **† Boundary lags.** Cocoa and Arabica peak at lag 24, the edge of the search window,
  so the true peak may lie outside it and the number must not be read as a horizon. The UI
  renders these as `24 mo (window edge)`. Lag 0 renders as `contemporaneous`.
- **`r_peak` is negative for 10 of 11 rows.** A warm ENSO maps to *lower* prices at the peak
  lag across almost the whole registry. Given that 9 of those links are WEAK or untested,
  the honest reading is that the price channel is mostly confounded, not that El Niño is
  broadly deflationary for softs.
- Selecting the peak lag from 25 candidates inflates `|r|`; no multiple-comparison
  correction is applied, which is another reason the causal gate, not the correlation, sets
  the stance.
- The correlation is fitted on decades of history while the state is current. A stance is a conditional expectation, not an observed relationship holding today.

---

## Track record

Every monthly forecast and price lean is appended to `data/cache/record_calls.csv` when it is
made, and to `record_outcomes.csv` once its month is known. The Track Record page is computed
from those two files.

- **Entries are never edited.** The writer opens the files for append only, and the tests
  compare them with the committed version.
- **One entry per new month of data.** Re-running the pipeline adds nothing, so there is no
  choosing the best of several attempts.
- **No calls about the past.** A month whose ONI was already public on the day of the forecast
  is left out.
- **ONI is scored against the first value the desk saw.** NOAA revises it; a score that moves
  afterwards is not a record. The comparison is "no change", the ONI at the time of the call.
- **Prices are scored once, 6 months on, for every commodity.** One horizon was fixed before
  any result was known. A `WATCH` is not a call: its lean is logged to show whether the causal
  gate was right to hold it back.
- **Forecasts made together are not independent.** The page always gives the number of separate
  forecasts and ENSO events beside the number of results.
- **The first four entries were recovered from this repository's history**, by replaying each
  commit under the same rules (`track_record.py --recover`). The page links each one.

---

## Data cutoffs and label conventions

- **The ONI is labelled by its centre month.** It is a 3-month running mean, so CPC's newest
  row is a *season* (AMJ 2026) stored under `2026-05-01`. A perfectly current value looks
  ~2.5 months old. Freshness is therefore measured against a per-source structural label lag
  (`expected_lag_days`, 75 for the ONI), never raw age. Getting this wrong is what caused a
  false staleness alarm on 2026-07-30.
- **Weekly Niño-3.4 is a different quantity from the ONI.** Different product, different
  cadence. It is never compared against the ONI's ±0.5 °C event thresholds. Only
  `wksst9120.for` is live; `wksst8110.for` is frozen at 27 Jan 2021 yet still returns HTTP
  200, so fetching it would silently ship years-old data.
- **Commodity prices come from two editions of one World Bank series.** Months through
  2024-12 are from the January 2025 workbook, which carries full precision. Later months are
  read from the edition the World Bank links today, and re-read on every refresh because recent
  prices get revised. That edition also covers the whole history but rounds it: sugar in 1968
  reads 0.04 against 0.0414, which would distort the early log prices the tests rest on. An
  edition is refused if any commodity the desk uses differs from the overlap by more than 2%
  (median, last ten shared years). Prices stopped at 2024-12 until 2026-12-27.
- **India monsoon rainfall now comes from IMD's 0.25° gridded daily product**, 1950–2024,
  area-weighted by cos(lat) over valid cells; see the validation note below. The old
  36-subdivision set (frozen 1901–2017, all-India as an *unweighted* subdivision mean) is
  retained only for the pre-1950 record.

### India monsoon: how well the gridded series validates

Coverage: **1901–2024**, 124 years, area-weighted by cos(lat).

| Check | Result |
|---|---|
| 1971–2020 all-India normal | **858.9 mm** vs IMD's published ~868 mm (within 1.1%) |
| Old unweighted subdivision mean | ~1045 mm, about 20% too high |
| Year-to-year agreement with the subdivision series | **r = 0.945** |
| Driest years on record | 1972 (−22.5%), 1918 (−21.8%), 2002 (−18.9%), the canonical ones |
| 1972 drought | −22.5% here vs ~−24% cited |
| 2009 drought | −15.0% here vs ~−22% cited |

**The record length changed a conclusion.** An initial 1950 cutoff was chosen on the
reasoning that pre-1950 years have no ONI to pair with, but the India regression uses
ERSSTv5-derived Niño-3.4 and DMI, which run back to 1854, so the cutoff discarded usable
sample. At n = 75 the IOD coefficient sat at p = 0.059 and read as marginal; over the full
n = 124 it is **p = 0.0037**. The India desk view leans on an "IOD hedge", and at the
shorter sample that lean was not supported. Backfilling ~1.2 GB bought a stronger reading,
though the checks below show how far it goes.

Full-sample OLS, monsoon % departure on concurrent JJAS ENSO and IOD (n = 124):

| Term | Coefficient | p | 
|---|---|---|
| Niño-3.4 | −8.01 | < 0.0001 |
| DMI (IOD) | +5.26 | 0.0037 |
| R² | 0.35 | |

**The result depends on specification, and the desk shows that.** ERSST and HadISST are two
readings of the same ocean (JJAS r = 0.84), and neither is ground truth. The DMI coefficient
across both, also shown on page 07:

| Sample / model | ERSST DMI | HadISST DMI |
|---|---|---|
| 1901–2024 | +5.26, p = 0.004 | +6.28, p = 0.004 |
| 1901–2024, with a year trend | +4.33, p = 0.014 | +3.96, p = 0.086 |
| 1951–2024 | +4.48, p = 0.061 | +4.39, p = 0.105 |
| 1981–2024 | +6.96, p = 0.014 | +9.94, p = 0.006 |

The sign holds in every row, so a positive IOD offsetting El Niño is a fair claim. The
significance does not, so the size should not be leaned on. None of this is corrected for
testing several specifications.

**The P(deficient monsoon) grid carries no call.** Under El Niño it reads 1.00 / 0.80 / 0.43
for a negative / neutral / positive IOD on ERSST, which looks monotonic. On HadISST the same
14 seasons read 0.75 / 0.50 / 0.67, and 7 of the 14 change cell. A one-sided Fisher test of
positive IOD against the rest is not significant on either series (p = 0.13, 0.76). The page
shows both with their counts, as a picture of the record rather than a probability.

**This season is read from the data.** Page 07 reports the season's ENSO and IOD from
`iod_now()`, not from prose, and says so when Niño-3.4 sits outside the range the regression
was fitted on. The rainfall record ends in 2024 because the IMD grid is a manual download, so
the desk does not state a monsoon outcome for later seasons.

Averaging 36 subdivisions equally over-weights small very wet ones (the north-east, the
Konkan coast); cos(lat) area weighting removes that bias, which is what the old r = 0.77
caveat was really measuring. Departures use a **fixed 1971–2020 baseline**, IMD's current
normal period. Against a series' own mean they would not be comparable with any published
figure.

**These values are internally consistent and close to the official series, but they do not
reproduce it.** IMD's headline "country as a whole" number uses subdivision-area weights
over its own subdivision set, which is a different estimator from a cos(lat) mean over every
valid grid cell; 2009 is where the two diverge most. Do not quote these as IMD's published
departures.

The IITM official AISMR series would have been the independent cross-check. Its host
(`mol.tropmet.res.in`) serves an incomplete certificate chain that Python rejects and
browsers silently repair by fetching the missing intermediate. Disabling verification in a
pipeline that commits unattended would admit unauthenticated data into the caches the causal
work depends on, so the series is dropped rather than worked around.
- **RONI approximates** NOAA's official index: fixed 1991–2020 base where NOAA uses rolling
  30-year bases. Values are close, not identical.
- **SARIMA beats the LSTM** on this short univariate series. Both beat persistence at all 12
  leads. The result is reported as-is rather than tuned until deep learning wins.
- **Ancillary indices update on ragged schedules.** Each one ends in a different month, and
  the order changes over time. Any model consuming them must handle a ragged right edge
  rather than assume a rectangular matrix. The SOI comes from NOAA CPC directly, because
  PSL's copy has matched it exactly over 907 months while running up to three behind.
- **The analog engine ignores the Indian Ocean.** The DMI was removed from its state vector
  because it held the query two months behind a fast-moving ONI and showed no hindcast
  value: over 549 query months, +6mo RMSE 0.716 with it and 0.698 without. That comparison
  is not out-of-sample and not significance-tested, so it shows the DMI earned no place,
  not that removing it helps. An ERSST-derived DMI was rejected as a substitute (r=0.80
  against HadISST since 1951). The India engine still uses the DMI, and the IOD stays a
  live question for the monsoon even though it does not help match ONI paths.

### Frozen upstreams

Some public index files stop updating while still returning HTTP 200, so a naive fetch
ships years-old data as if it were current. Three are known:

| File | Status | Handling |
|---|---|---|
| CPC `wksst8110.for` | frozen at 2021-01-27 | never fetched; only `wksst9120.for` is used |
| PSL `amon.us.data` (AMO) | frozen at 2023-01 | fetched and flagged, excluded from model input |
| PSL `pdo.data` (PDO) | last value 2025-08 | fetched and flagged, never a model input by design |

`climate_indices.coverage()` computes each index's lag behind the freshest one and marks
anything more than 400 days behind as frozen; `model_features()` drops those columns before
any model sees them, so the exclusion happens once at the source rather than being
remembered at each call site.

### Sources deliberately not used

- **Bureau of Meteorology (RMM / MJO index).** Requesting the RMM file returns a block page
  stating the Bureau "does not support web scraping: if you are trying to access Bureau data
  through automated means, you should stop." That is the data owner declining automated
  access, so the index is out of scope rather than worked around. MJO is a daily
  sub-seasonal index and adds little to a monthly desk.
- **ISRO / IIRS satellite archives.** See the section below.

---

## ISRO, IIRS and Indian satellite data: why they are not in the pipeline

A deliberate exclusion, recorded so it reads as a decision rather than an oversight.

- **INSAT-3D / 3DR / 3DS are geostationary at 82°E.** A geostationary platform sees roughly
  ±81° of longitude, giving a disk of about 1°E–163°E. **Niño-3.4 spans 170°W–120°W, over
  the horizon.** India's meteorological satellites physically cannot observe the ENSO index
  region. They are impact-side instruments (Indian monsoon convection, Bay of Bengal, the
  western edge of the Maritime Continent), not ENSO-monitoring ones.
- **MOSDAC** (ISRO/SAC) requires account signup and approval, credentials in a plain
  `config.json`, and caps downloads at 5 000 files/day. Products are scene-level.
- **Bhoonidhi** (ISRO/NRSC) offers a cleaner STAC catalogue with JWT auth (20-minute tokens,
  20 auth requests/hour/IP) over ResourceSat-2/2A, EOS-04, EOS-06 and Cartosat-1, still
  scene-level imagery, not time series.
- **IIRS Dehradun is a training and capacity-building institute.** It publishes courses and
  outreach material, not machine-readable feeds. The actual ISRO data doors are MOSDAC,
  Bhuvan/Bhoonidhi and VEDAS.
- **Used instead for India:** IMD gauge-based gridded rainfall and the IITM area-weighted
  AISMR series: longer records, no authentication, no CI secret.
- **What would justify revisiting:** an INSAT-3D OLR / Hydro-Estimator monsoon-convection
  panel, or Oceansat-3 OCM chlorophyll for the Peru upwelling collapse. Both need a MOSDAC
  account and a CI secret, and both are impact-side, exactly where ISRO data is strong.

---

## Versioning policy

Every stance row carries `stance_version`. **Any change to the weights, thresholds, registry
rows, gate rules, or conviction arithmetic must bump the version constant in the same
commit**: `EXPOSURE_VERSION` in `data/process/exposure_index.py`, `STANCE_VERSION` in
`data/process/positioning.py`, and add a changelog entry below.

`tests/test_core.py` enforces that this document names every `iso3` in the registry and
quotes both current version constants, so the doc cannot silently drift from the code.

### EM-DAT disaster overlay (page 02)

Open access for non-commercial use with attribution, but **manual by design**: the
`public.emdat.be` portal serves its export behind a registration form and the HDX mirror
returns 403 to automated clients. Both are the data owner setting terms, so this project
does not automate around either, the same call already made for the Bureau of Meteorology
and IITM below.

Only the ENSO-relevant natural hazards are kept: **drought, flood, wildfire, storm**.
Earthquakes and volcanic events are in EM-DAT too and are excluded deliberately, because plotting
a tectonic event on a sea-surface-temperature field invites exactly the false association
the causal engine exists to refuse.

Two limits are published on the page itself rather than buried here:

1. **Geocoding is partial and non-random.** EM-DAT carries point coordinates for a
   minority of rows, and large, well-reported events are likelier to be located. The map
   therefore under-draws small and poorly-documented disasters, and prints the geocoded
   count and percentage next to the toggle.
2. **Co-occurrence is not causation.** A disaster inside the ±6-month window sits near an
   SST anomaly in time; that is the hypothesis, not the finding. The verdicts on pages 00
   and 05 are where it gets tested.

Events with no start month are dropped rather than defaulted to January, since a manufactured
date would be indistinguishable from a real one inside a window query.

Attribution: EM-DAT, CRED / UCLouvain, Brussels, Belgium. https://www.emdat.be

## Changelog

- **`exposure-v2 (2026-08-08)`.** CCM verdicts now face a phase-randomized (Ebisuzaki)
  surrogate null, 500 draws per link; `CAUSAL`/`MODERATE` additionally require `p < α`.
  Palm oil and Wheat were `MODERATE` and no longer are, and **no link survives**, every
  stance falls to `● WATCH`. The registry gains `PER` (Peru / fishmeal), its first `wet`
  row and its only positive `r_peak`, plus fishmeal as a seventh tested link. Region pages
  added for Brazil, Australia and Peru. The landing's causation headline was hard-coded
  prose asserting `ρ 0.32` as the strongest evidence; it is now derived from the verdicts,
  because that `ρ` turned out to be the board's *worst* result once tested (`p = 0.976`).
- **`exposure-v1` / `stance-v1` (2026-08-07).** First published methodology. Positioning
  engine replaces hand-typed desk stances; freshness is measured net of structural label
  lag. Fixed at introduction: the causal gate tested for a class literal (`strong`) that
  `landing_causation` never emits, which would have muzzled any genuinely `CAUSAL` link.
