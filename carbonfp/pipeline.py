"""End-to-end pipeline: raw CSVs -> validated data -> inventory -> analysis -> outputs."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import DATA_DIR, DEFAULT_FACTORS, analysis, report, scenarios
from .engine import calculate, view
from .factors import FactorLibrary
from .ingest import ValidationContext, load_and_validate, read_raw
from .units import FxTable


def load_context(data_dir: Path = DATA_DIR) -> tuple[ValidationContext, dict[str, str]]:
    sites = pd.read_csv(Path(data_dir) / "sites.csv")
    fx = FxTable.from_csv(Path(data_dir) / "fx_rates.csv")
    return ValidationContext(sites=set(sites.site_id), fx=fx), dict(zip(sites.site_id, sites.grid_region))


def compute(raw: dict[str, pd.DataFrame], data_dir: Path = DATA_DIR, factors_path: Path = DEFAULT_FACTORS) -> dict:
    ctx, regions = load_context(data_dir)
    lib = FactorLibrary.from_csv(factors_path)
    clean, errors = load_and_validate(raw, ctx)
    lines = calculate(clean, lib, regions)
    return {"clean": clean, "errors": errors, "lines": lines, "library": lib}


def summarise(res: dict, scenario_year: int = 2025, levers=None, discount_rate: float = 0.08) -> dict:
    lines, prod = res["lines"], res["clean"]["production"]
    years = sorted(lines["year"].unique())
    totals = {}
    for basis in ("location", "market"):
        for y in years:
            s = analysis.by_scope(lines, basis, y)
            totals[f"{y} {basis}"] = {**s.to_dict(), "Total": float(s.sum())}
    base = scenarios.drivers_from_lines(lines, scenario_year)
    lv = levers if levers is not None else scenarios.DEFAULT_LEVERS
    m = scenarios.macc(base, lv, discount_rate)
    comb = scenarios.combined(base, lv, discount_rate)
    inten = {b: analysis.intensity(lines, prod, b) for b in ("location", "market")} if len(prod) else {}
    return {
        "totals": totals,
        "yoy_market": analysis.yoy(lines, "market", years[0], years[-1]) if len(years) > 1 else None,
        "yoy_location": analysis.yoy(lines, "location", years[0], years[-1]) if len(years) > 1 else None,
        "intensity": inten,
        "dq": {y: analysis.data_quality(lines, "market", y) for y in years},
        "hotspots": analysis.hotspots(lines, "market", scenario_year),
        "macc": m, "combined": comb,
        "by_site": analysis.by_site(lines, "market", scenario_year),
        "by_month_market": analysis.by_month(lines, "market"),
        "by_month_location": analysis.by_month(lines, "location"),
        "by_category": analysis.by_category(lines, "market", scenario_year),
    }


def run(data_dir: Path = DATA_DIR, out_dir: Path = Path("outputs"), factors_path: Path = DEFAULT_FACTORS,
        scenario_year: int = 2025) -> dict:
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = read_raw(data_dir / "raw")
    res = compute(raw, data_dir, factors_path)
    s = summarise(res, scenario_year)
    lines = res["lines"]

    scope_rows = pd.DataFrame({k: {sc: v[sc] for sc in analysis.SCOPES} for k, v in s["totals"].items()}).T
    files = {
        "scope_png": report.chart_scope_breakdown(scope_rows, out_dir / "scope_breakdown.png"),
        "trend_png": report.chart_monthly_trend(s["by_month_market"], out_dir / "monthly_trend.png", "market"),
        "macc_png": report.chart_macc(s["macc"], out_dir / "macc.png"),
    }
    summary_tbl = scope_rows.copy()
    summary_tbl["Total"] = summary_tbl.sum(axis=1)
    inten_tbl = pd.concat({b: t for b, t in s["intensity"].items()}, names=["basis", "year"])
    dq_tbl = pd.DataFrame({y: {"overall": d["overall"], "spend_based_share_pct": d["spend_based_share_pct"],
                               **d["by_category"]} for y, d in s["dq"].items()})
    lines_out = lines.copy()
    sheets = {
        "Summary": summary_tbl, "YoY_market": s["yoy_market"], "YoY_location": s["yoy_location"],
        "Intensity": inten_tbl, f"BySite_{scenario_year}": s["by_site"],
        "ByMonth_market": s["by_month_market"], "ByMonth_location": s["by_month_location"],
        f"Hotspots_{scenario_year}": s["hotspots"], "MACC": s["macc"],
        "Combined_scenario": pd.DataFrame(s["combined"]["steps"]), "DataQuality": dq_tbl,
        "ValidationErrors": res["errors"], "LineItems": lines_out, "EmissionFactors": res["library"].df,
    }
    files["excel"] = report.write_excel(out_dir / "carbon_inventory_report.xlsx", sheets)
    payload = {
        "client": "Fernhollow Packaging Ltd. (fictional)",
        "disclaimer": report.DISCLAIMER,
        "factor_library_version": res["library"].version,
        "records_valid": {k: int(len(v)) for k, v in res["clean"].items()},
        "records_rejected": int(res["errors"]["record_id"].nunique()) if len(res["errors"]) else 0,
        "validation_errors": res["errors"].to_dict(orient="records"),
        "totals_tco2e": s["totals"],
        "yoy_market": s["yoy_market"].reset_index().rename(columns=str).to_dict(orient="records"),
        "intensity": {b: t.reset_index().to_dict(orient="records") for b, t in s["intensity"].items()},
        "data_quality": s["dq"],
        "hotspots": s["hotspots"][s["hotspots"].in_hotspot].to_dict(orient="records"),
        "macc": s["macc"].to_dict(orient="records"),
        "combined_scenario": {k: v for k, v in s["combined"].items() if k != "end_drivers"},
    }
    files["json"] = report.write_json(out_dir / "carbon_inventory.json", payload)
    res_err = res["errors"]
    res_err.to_csv(out_dir / "validation_errors.csv", index=False)
    files["errors_csv"] = out_dir / "validation_errors.csv"
    return {"result": res, "summary": s, "files": files, "payload": payload}
