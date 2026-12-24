# SME Carbon Footprint Calculator (Scope 1-3)

GHG Protocol-style carbon inventory pipeline for a small/medium manufacturer, built in Python.
Everything here runs on **synthetic data for a fictional client** and **illustrative emission factors**.

> **Important:** the factors in `data/emission_factors_v1.csv` are *illustrative, replace with your
> jurisdiction's official factors*. They are not official government/agency factors, and the results
> below are not audited or assured.

## Client problem

*Fernhollow Packaging Ltd.* (fictional) runs three sites (corrugated mill, carton converting, flexible film)
and needs its first Scope 1-3 inventory for a customer questionnaire. Its activity data is messy:

- fuel in litres, imperial and US gallons, kWh and therms
- electricity in kWh and MWh from three suppliers, one site on a green tariff from 2025
- business travel in km and miles, with two date formats (ISO and DD/MM/YYYY)
- freight in tonnes, kg and lb over km and miles
- purchased goods in GBP and EUR, sometimes with supplier weights and sometimes spend only
- broken rows: negative quantities, unknown units, ambiguous "gal", impossible dates, duplicate IDs, unknown sites

## Solution

| Need | Implementation |
|---|---|
| Ingestion + validation | `carbonfp/ingest.py`: per-file validators, row-level error report (file, row, record_id, field, message) |
| Unit normalisation | `carbonfp/units.py`: L / kWh / km / kg / t.km base units, alias table, ambiguous units rejected, annual FX to GBP |
| Factor library | `data/emission_factors_v1.csv`: versioned, `valid_from/valid_to`, region, source, notes. Checked on load for duplicates, negative values and overlapping validity |
| Scope 1 | stationary combustion (gas, diesel, LPG) and mobile combustion (diesel, petrol) |
| Scope 2 | dual reporting: location-based (grid region and year) and market-based (supplier-specific factor if known, otherwise residual mix) |
| Scope 3 | Cat 1 purchased goods (activity-based when a mass is given, else spend-based), Cat 4 upstream freight (t.km), Cat 6 business travel |
| Analysis | per-site, per-month, per-category, intensity (tCO2e per GBP m revenue, kgCO2e per 1,000 units), YoY, emission-weighted data-quality score, Pareto hotspots |
| Scenarios | 6 levers (efficiency, renewable electricity, fleet electrification, heat pumps, road-to-rail, supplier engagement), annualised cost via capital recovery factor, MACC + combined sequential scenario that avoids double counting |
| Outputs | Excel (14 sheets), JSON, validation CSV, 3 PNG charts |
| Interfaces | CLI (`python3 -m carbonfp ...`) and FastAPI (`/health`, `/factors`, `/calculate`, `/scenarios`) |

## Architecture

```
 data/raw/*.csv  (messy)          data/emission_factors_v1.csv   data/fx_rates.csv   data/sites.csv
        |                                    |                          |                  |
        v                                    v                          v                  v
 ingest.py  -- validate + normalise -->  clean frames  +  validation error report
        |                                    |
        v                                    v
 engine.py   activity x factor  -->  line items (record, scope, category, method, basis, factor_id, kgCO2e, DQ score)
        |
        +--> analysis.py   by scope / site / month / category, intensity, YoY, data quality, hotspots
        +--> scenarios.py  drivers -> levers -> MACC + combined scenario
        |
        v
 report.py  -> outputs/carbon_inventory_report.xlsx, carbon_inventory.json, *.png
 cli.py / api.py (FastAPI) wrap pipeline.py
```

Each electricity record produces two line items (`basis = location` and `basis = market`); every other line has
`basis = both`. `engine.view(lines, basis)` builds either inventory without double counting. Every line keeps its
`factor_id`, so each number can be traced back to one factor row.

## How to run

Requires Python 3.11+ (developed on 3.13) with numpy, pandas, matplotlib, openpyxl, fastapi, pydantic, httpx, pytest.

```bash
pip install -r requirements.txt
python3 -m carbonfp generate            # optional: regenerate seeded data (seed 42) into data/raw/
python3 -m carbonfp validate            # print the validation error report
python3 -m carbonfp run --out outputs   # inventory + Excel + JSON + charts
python3 -m pytest -q                    # tests
uvicorn carbonfp.api:app --reload       # API (uvicorn not bundled; install it to serve)
```

Example API call:

```bash
curl -X POST localhost:8000/calculate -H 'content-type: application/json' -d '{
  "fuel": [{"record_id":"a","site_id":"S01","date":"2024-02-01","fuel_type":"diesel",
            "use":"stationary","quantity":1000,"unit":"L","source":"invoice"}]}'
```

## Measured demo results

From `python3 -m carbonfp run --out outputs` on the committed seed-42 data (3 sites x 24 months).

**Validation:** 1,389 valid records kept (177 fuel, 72 electricity, 332 travel, 520 freight, 216 spend, 72 production);
12 broken rows rejected with explicit messages (see `outputs/validation_errors.csv`).

**Inventory (tCO2e):**

| Year / Scope 2 basis | Scope 1 | Scope 2 | Scope 3 (Cat 1, 4, 6) | Total |
|---|---:|---:|---:|---:|
| 2024 location | 2,740.7 | 3,084.8 | 16,046.8 | 21,872.2 |
| 2024 market   | 2,740.7 | 3,839.7 | 16,046.8 | 22,627.2 |
| 2025 location | 2,719.5 | 2,980.8 | 16,851.1 | 22,551.4 |
| 2025 market   | 2,719.5 | 2,582.7 | 16,851.1 | 22,153.3 |

- **YoY (market-based):** total -2.1%; Scope 2 -32.7% (the mill moved to a certified green tariff in 2025);
  Scope 3 +5.0% (4% more output).
- **Intensity (market-based):** 614.8 -> 585.3 tCO2e per GBP 1m revenue; 430.3 -> 404.5 kgCO2e per 1,000 units.
- **Data quality (emission-weighted, 0-100):** 83.2 (2024), 82.1 (2025); spend-based lines are 21.4% of 2025 emissions.
- **Hotspots 2025:** S01 paper/pulp purchases = 53.1% of the market-based footprint; the top 5 sources cover 87.5%.
- **Scenario (2025 baseline, 6 default levers applied cheapest-first):** -3,690 tCO2e (-16.7%) for a net
  annualised cost of about GBP 296k. Lighting/compressed-air fixes and road-to-rail come out as net savings;
  heat pumps and fleet electrification cost over GBP 1,400 per tonne under the illustrative cost assumptions.
- **Data issue the tool surfaced:** Scope 3 drops to about 865-966 t in May and October, against roughly 1,400-1,580 t in other
  months. In those months the paper invoice has no weight, so the calculator falls back to spend-based factors,
  which give less than half the activity-based figure here. That is a method-consistency gap the client should close
  (ask the paper supplier for weights every month) before trusting the monthly trend.

Charts produced by the run: `outputs/scope_breakdown.png`, `outputs/monthly_trend.png`, `outputs/macc.png`.

## What is tested / not tested

**Tested (118 pytest cases, `python3 -m pytest -q`):**
- unit conversions and aliases, ambiguous-unit rejection, FX by year
- every validation rule (13 fuel error types plus electricity, travel, freight, spend and production checks); the demo
  error report must contain exactly the 12 injected bad rows
- factor library: versioning, time-dependent grid factors, region fallback, schema/duplicate/overlap/negative checks
- calculation engine against **hand-calculated** values for every activity type, both Scope 2 bases, residual mix,
  green tariff, activity-vs-spend selection, and totals
- analysis: intensity, YoY, data-quality weighting and Pareto hotspots on hand-made frames
- scenario levers against hand calculations, capital recovery factor, MACC ordering, no double counting in the
  combined scenario, reconciliation of scenario baseline with the inventory
- outputs (PNG signature, Excel sheets, JSON), CLI commands, deterministic generator, FastAPI endpoints via TestClient

**Not tested / not claimed:**
- Emission factors, FX rates and lever costs are **illustrative**. They have not been checked against any official
  dataset and must be replaced before real reporting.
- Results are not audited, verified or assured, and this is not a certified GHG Protocol or ISO 14064 tool.
- Only Scope 3 categories 1, 4 and 6 are covered; other categories (waste, end-of-life, commuting, etc.) are out of scope.
- No biogenic CO2, gas-by-gas (CO2/CH4/N2O) split, refrigerant leakage or uncertainty ranges.
- The API was exercised only through FastAPI's TestClient, not under a production server or load.
- Data is synthetic; behaviour on a real client's exports has not been measured.

## Project layout

```
carbonfp/      ingest, units, factors, engine, analysis, scenarios, report, pipeline, cli, api, synthetic
data/          emission_factors_v1.csv, fx_rates.csv, sites.csv, generate_data.py, raw/*.csv
outputs/       demo Excel, JSON, validation CSV, PNG charts
tests/         pytest suite
```
