"""Ingestion and validation of messy activity data.

Each validator returns ``(clean_df, errors_df)``. Clean rows carry normalised
quantities in base units (L, kWh, km, kg, t.km, GBP). Every rejected row
produces one or more entries in the error report with file, row number,
record id, field and a human-readable message.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from .units import FxTable, UnitError, to_base

FUEL_TYPES = {"natural_gas", "diesel", "petrol", "lpg"}
FUEL_UNITS = {"natural_gas": "energy", "diesel": "volume", "petrol": "volume", "lpg": "volume"}
FUEL_USES = {"stationary", "mobile"}
TRAVEL_MODES = {"air_short": "distance", "air_long": "distance", "rail": "distance", "car": "distance", "hotel": "count"}
FREIGHT_MODES = {"road", "rail", "sea", "air"}
SPEND_CATEGORIES = {"paper_pulp", "plastics", "inks_chemicals", "services"}
SOURCES = {"meter", "invoice", "estimate"}
TARIFFS = {"standard", "green"}
ERROR_COLUMNS = ["file", "row", "record_id", "field", "error"]


@dataclass
class ValidationContext:
    sites: set[str]
    fx: FxTable
    period_start: pd.Timestamp = pd.Timestamp("2024-01-01")
    period_end: pd.Timestamp = pd.Timestamp("2025-12-31")


@dataclass
class _Row:
    file: str
    idx: int
    record_id: str
    errors: list = field(default_factory=list)

    def err(self, fld: str, msg: str) -> None:
        self.errors.append({"file": self.file, "row": self.idx, "record_id": self.record_id, "field": fld, "error": msg})


def parse_date(raw: object) -> pd.Timestamp:
    """Accept ISO (YYYY-MM-DD) and day-first (DD/MM/YYYY) dates."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or str(raw).strip() == "":
        raise ValueError("missing date")
    s = str(raw).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return pd.Timestamp(datetime.strptime(s, fmt))
        except ValueError:
            continue
    raise ValueError(f"unparseable date '{raw}'")


def _num(row: _Row, value: object, fld: str, allow_zero: bool = True) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        row.err(fld, f"not a number: '{value}'")
        return None
    if pd.isna(v):
        row.err(fld, "missing value")
        return None
    if v < 0 or (v == 0 and not allow_zero):
        row.err(fld, f"must be {'>= 0' if allow_zero else '> 0'}, got {v}")
        return None
    return v


def _blank(v: object) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == ""


def _common(row: _Row, r: dict, ctx: ValidationContext, seen: set) -> pd.Timestamp | None:
    if _blank(r.get("record_id")):
        row.err("record_id", "missing record_id")
    elif r["record_id"] in seen:
        row.err("record_id", f"duplicate record_id '{r['record_id']}'")
    site = r.get("site_id")
    if _blank(site):
        row.err("site_id", "missing site_id")
    elif str(site).strip() not in ctx.sites:
        row.err("site_id", f"unknown site '{site}'")
    try:
        d = parse_date(r.get("date"))
    except ValueError as e:
        row.err("date", str(e))
        return None
    if not (ctx.period_start <= d <= ctx.period_end):
        row.err("date", f"{d.date()} outside reporting period")
        return None
    return d


def _choice(row: _Row, r: dict, fld: str, allowed) -> str | None:
    v = r.get(fld)
    if _blank(v):
        row.err(fld, f"missing {fld}")
        return None
    v = str(v).strip().lower()
    if v not in allowed:
        row.err(fld, f"unknown {fld} '{r.get(fld)}'")
        return None
    return v


def _run(df: pd.DataFrame, name: str, ctx: ValidationContext, handler) -> tuple[pd.DataFrame, pd.DataFrame]:
    clean, errors, seen = [], [], set()
    for i, r in enumerate(df.to_dict(orient="records"), start=2):  # row 1 = header
        row = _Row(name, i, "" if _blank(r.get("record_id")) else str(r["record_id"]))
        d = _common(row, r, ctx, seen)
        out = handler(row, r, d)
        if not _blank(r.get("record_id")):
            seen.add(r["record_id"])
        if row.errors or out is None or d is None:
            errors.extend(row.errors)
            continue
        out.update({"record_id": str(r["record_id"]), "site_id": str(r["site_id"]).strip(), "date": d,
                    "month": d.strftime("%Y-%m"), "year": d.year})
        clean.append(out)
    return pd.DataFrame(clean), pd.DataFrame(errors, columns=ERROR_COLUMNS)


def _source(row: _Row, r: dict) -> str | None:
    return _choice(row, r, "source", SOURCES)


def validate_fuel(df: pd.DataFrame, ctx: ValidationContext):
    def h(row, r, d):
        ft = _choice(row, r, "fuel_type", FUEL_TYPES)
        use = _choice(row, r, "use", FUEL_USES)
        src = _source(row, r)
        q = _num(row, r.get("quantity"), "quantity")
        if ft is None or q is None:
            return None
        try:
            qb, unit = to_base(q, r.get("unit"), FUEL_UNITS[ft])
        except UnitError as e:
            row.err("unit", str(e))
            return None
        if ft == "natural_gas" and use == "mobile":
            row.err("use", "mobile natural gas not supported in this inventory")
        return {"fuel_type": ft, "use": use, "quantity_raw": q, "unit_raw": r.get("unit"),
                "quantity_base": qb, "base_unit": unit, "source": src}
    return _run(df, "fuel.csv", ctx, h)


def validate_electricity(df: pd.DataFrame, ctx: ValidationContext):
    def h(row, r, d):
        q = _num(row, r.get("quantity"), "quantity")
        src = _source(row, r)
        tariff = _choice(row, r, "tariff", TARIFFS)
        if q is None:
            return None
        try:
            qb, unit = to_base(q, r.get("unit"), "energy")
        except UnitError as e:
            row.err("unit", str(e))
            return None
        supplier = "" if _blank(r.get("supplier")) else str(r["supplier"]).strip()
        return {"quantity_raw": q, "unit_raw": r.get("unit"), "quantity_base": qb, "base_unit": unit,
                "supplier": supplier, "tariff": tariff, "source": src}
    return _run(df, "electricity.csv", ctx, h)


def validate_travel(df: pd.DataFrame, ctx: ValidationContext):
    def h(row, r, d):
        mode = _choice(row, r, "mode", TRAVEL_MODES)
        src = _source(row, r)
        q = _num(row, r.get("quantity"), "quantity")
        if mode is None or q is None:
            return None
        try:
            qb, unit = to_base(q, r.get("unit"), TRAVEL_MODES[mode])
        except UnitError as e:
            row.err("unit", str(e))
            return None
        return {"mode": mode, "quantity_raw": q, "unit_raw": r.get("unit"), "quantity_base": qb,
                "base_unit": unit, "source": src}
    return _run(df, "travel.csv", ctx, h)


def validate_freight(df: pd.DataFrame, ctx: ValidationContext):
    def h(row, r, d):
        mode = _choice(row, r, "mode", FREIGHT_MODES)
        src = _source(row, r)
        mass = _num(row, r.get("mass"), "mass")
        dist = _num(row, r.get("distance"), "distance")
        if mode is None or mass is None or dist is None:
            return None
        try:
            kg, _ = to_base(mass, r.get("mass_unit"), "mass")
            km, _ = to_base(dist, r.get("distance_unit"), "distance")
        except UnitError as e:
            row.err("unit", str(e))
            return None
        return {"mode": mode, "mass_t": kg / 1000.0, "distance_km": km, "quantity_base": kg / 1000.0 * km,
                "base_unit": "tkm", "source": src}
    return _run(df, "freight.csv", ctx, h)


def validate_spend(df: pd.DataFrame, ctx: ValidationContext):
    def h(row, r, d):
        cat = _choice(row, r, "category", SPEND_CATEGORIES)
        src = _source(row, r)
        amt = _num(row, r.get("amount"), "amount")
        if cat is None or amt is None or d is None:
            return None
        try:
            gbp = ctx.fx.to_base(amt, r.get("currency"), d.year)
        except UnitError as e:
            row.err("currency", str(e))
            return None
        qty_kg = None
        if not _blank(r.get("quantity")):
            q = _num(row, r.get("quantity"), "quantity")
            if q is not None:
                try:
                    qty_kg, _ = to_base(q, r.get("quantity_unit"), "mass")
                except UnitError as e:
                    row.err("quantity_unit", str(e))
                    return None
        return {"category": cat, "amount_raw": amt, "currency": str(r.get("currency")).strip().upper(),
                "amount_gbp": gbp, "quantity_kg": qty_kg, "source": src}
    return _run(df, "spend.csv", ctx, h)


def validate_production(df: pd.DataFrame, ctx: ValidationContext):
    clean, errors = [], []
    for i, r in enumerate(df.to_dict(orient="records"), start=2):
        row = _Row("production.csv", i, f"{r.get('site_id')}/{r.get('month')}")
        if str(r.get("site_id")).strip() not in ctx.sites:
            row.err("site_id", f"unknown site '{r.get('site_id')}'")
        try:
            month = pd.Period(str(r.get("month")), freq="M")
        except (ValueError, TypeError):
            row.err("month", f"bad month '{r.get('month')}'")
            month = None
        rev = _num(row, r.get("revenue"), "revenue")
        units = _num(row, r.get("units_produced"), "units_produced")
        gbp = None
        if rev is not None and month is not None:
            try:
                gbp = ctx.fx.to_base(rev, r.get("currency"), month.year)
            except UnitError as e:
                row.err("currency", str(e))
        if row.errors:
            errors.extend(row.errors)
            continue
        clean.append({"site_id": str(r["site_id"]).strip(), "month": str(month), "year": month.year,
                      "revenue_gbp": gbp, "units_produced": units})
    return pd.DataFrame(clean), pd.DataFrame(errors, columns=ERROR_COLUMNS)


VALIDATORS = {
    "fuel": validate_fuel, "electricity": validate_electricity, "travel": validate_travel,
    "freight": validate_freight, "spend": validate_spend, "production": validate_production,
}


def load_and_validate(raw: dict[str, pd.DataFrame], ctx: ValidationContext):
    """Validate every dataset present in ``raw``; return (clean dict, combined error report)."""
    clean, errs = {}, []
    for name, fn in VALIDATORS.items():
        if name not in raw:
            clean[name] = pd.DataFrame()
            continue
        c, e = fn(raw[name], ctx)
        clean[name] = c
        errs.append(e)
    report = pd.concat(errs, ignore_index=True) if errs else pd.DataFrame(columns=ERROR_COLUMNS)
    return clean, report


def read_raw(raw_dir: str | Path) -> dict[str, pd.DataFrame]:
    raw_dir = Path(raw_dir)
    out = {}
    for name in VALIDATORS:
        p = raw_dir / f"{name}.csv"
        if p.exists():
            out[name] = pd.read_csv(p, dtype=str, keep_default_na=False).replace({"": None})
    return out
