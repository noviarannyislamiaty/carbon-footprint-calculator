"""Calculation engine: activity x emission factor -> kgCO2e line items.

Scope 2 electricity produces two rows per record (``basis`` = location / market).
All other rows carry ``basis`` = "both" so that :func:`view` can build either
inventory without double counting.
"""
from __future__ import annotations

import pandas as pd

from .factors import FactorLibrary

SOURCE_SCORE = {"meter": 100.0, "invoice": 90.0, "estimate": 60.0}
METHOD_WEIGHT = {"activity": 1.0, "location": 1.0, "market": 1.0, "supplier_specific": 1.0, "spend": 0.5}

CATEGORY_LABELS = {
    "stationary_combustion": "Scope 1 - Stationary combustion",
    "mobile_combustion": "Scope 1 - Mobile combustion",
    "electricity": "Scope 2 - Purchased electricity",
    "cat1": "Scope 3 Cat 1 - Purchased goods & services",
    "cat4": "Scope 3 Cat 4 - Upstream transportation",
    "cat6": "Scope 3 Cat 6 - Business travel",
}

LINE_COLUMNS = ["record_id", "site_id", "date", "month", "year", "scope", "category", "category_label",
                "activity", "method", "basis", "activity_value", "activity_unit", "factor_id",
                "factor_value", "kgco2e", "dq_score"]


def dq_score(source: str, method: str) -> float:
    """0-100 data-quality score: source reliability x method weight (spend-based halves it)."""
    return SOURCE_SCORE.get(source, 50.0) * METHOD_WEIGHT.get(method, 0.5)


def _line(r, scope, category, activity, method, basis, value, unit, f):
    return {
        "record_id": r["record_id"], "site_id": r["site_id"], "date": r["date"], "month": r["month"],
        "year": r["year"], "scope": scope, "category": category, "category_label": CATEGORY_LABELS[category],
        "activity": activity, "method": method, "basis": basis, "activity_value": value, "activity_unit": unit,
        "factor_id": f.factor_id, "factor_value": f.value, "kgco2e": value * f.value,
        "dq_score": dq_score(r["source"], "spend" if method == "spend" else "activity"),
    }


def calc_fuel(df: pd.DataFrame, lib: FactorLibrary) -> list[dict]:
    rows = []
    for r in df.to_dict(orient="records"):
        cat = "stationary_combustion" if r["use"] == "stationary" else "mobile_combustion"
        f = lib.lookup(cat, r["fuel_type"], r["date"])
        rows.append(_line(r, "Scope 1", cat, r["fuel_type"], "activity", "both", r["quantity_base"], r["base_unit"], f))
    return rows


def calc_electricity(df: pd.DataFrame, lib: FactorLibrary, site_regions: dict[str, str]) -> list[dict]:
    rows = []
    for r in df.to_dict(orient="records"):
        region = site_regions[r["site_id"]]
        q = r["quantity_base"]
        f_loc = lib.lookup("electricity_location", "grid", r["date"], region)
        rows.append(_line(r, "Scope 2", "electricity", "grid", "location", "location", q, "kWh", f_loc))
        key = f"{r['supplier']}|{r['tariff']}"
        if r["supplier"] and lib.has("electricity_supplier", key):
            f_mkt, method = lib.lookup("electricity_supplier", key, r["date"]), "supplier_specific"
        else:
            f_mkt, method = lib.lookup("electricity_residual", "residual_mix", r["date"], region), "residual_mix"
        line = _line(r, "Scope 2", "electricity", "grid", "market", "market", q, "kWh", f_mkt)
        line["activity"] = method
        rows.append(line)
    return rows


def calc_travel(df: pd.DataFrame, lib: FactorLibrary) -> list[dict]:
    rows = []
    for r in df.to_dict(orient="records"):
        f = lib.lookup("cat6_travel", r["mode"], r["date"])
        rows.append(_line(r, "Scope 3", "cat6", r["mode"], "activity", "both", r["quantity_base"], r["base_unit"], f))
    return rows


def calc_freight(df: pd.DataFrame, lib: FactorLibrary) -> list[dict]:
    rows = []
    for r in df.to_dict(orient="records"):
        f = lib.lookup("cat4_freight", r["mode"], r["date"])
        rows.append(_line(r, "Scope 3", "cat4", r["mode"], "activity", "both", r["quantity_base"], "tkm", f))
    return rows


def calc_spend(df: pd.DataFrame, lib: FactorLibrary) -> list[dict]:
    """Activity-based (kg x cradle-to-gate factor) when a mass is given and a factor exists, else spend-based."""
    rows = []
    for r in df.to_dict(orient="records"):
        qkg = r.get("quantity_kg")
        if qkg is not None and not pd.isna(qkg) and lib.has("cat1_activity", r["category"]):
            f = lib.lookup("cat1_activity", r["category"], r["date"])
            rows.append(_line(r, "Scope 3", "cat1", r["category"], "activity", "both", float(qkg), "kg", f))
        else:
            f = lib.lookup("cat1_spend", r["category"], r["date"])
            rows.append(_line(r, "Scope 3", "cat1", r["category"], "spend", "both", r["amount_gbp"], "GBP", f))
    return rows


def calculate(clean: dict[str, pd.DataFrame], lib: FactorLibrary, site_regions: dict[str, str]) -> pd.DataFrame:
    rows: list[dict] = []
    if len(clean.get("fuel", [])):
        rows += calc_fuel(clean["fuel"], lib)
    if len(clean.get("electricity", [])):
        rows += calc_electricity(clean["electricity"], lib, site_regions)
    if len(clean.get("travel", [])):
        rows += calc_travel(clean["travel"], lib)
    if len(clean.get("freight", [])):
        rows += calc_freight(clean["freight"], lib)
    if len(clean.get("spend", [])):
        rows += calc_spend(clean["spend"], lib)
    out = pd.DataFrame(rows, columns=LINE_COLUMNS)
    out["tco2e"] = out["kgco2e"] / 1000.0
    return out


def view(lines: pd.DataFrame, basis: str = "market") -> pd.DataFrame:
    """Inventory using one Scope 2 basis ('location' or 'market')."""
    if basis not in ("location", "market"):
        raise ValueError("basis must be 'location' or 'market'")
    return lines[lines["basis"].isin(["both", basis])]
