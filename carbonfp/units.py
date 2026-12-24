"""Unit normalisation: every quantity is converted to one base unit per dimension."""
from __future__ import annotations

import re

import pandas as pd


class UnitError(ValueError):
    """Raised when a unit is unknown, ambiguous or of the wrong dimension."""


# dimension -> (base unit, {canonical unit: multiplier to base})
DIMENSIONS: dict[str, tuple[str, dict[str, float]]] = {
    "volume": ("L", {"L": 1.0, "m3": 1000.0, "us_gal": 3.785411784, "imp_gal": 4.54609}),
    "energy": ("kWh", {"kWh": 1.0, "MWh": 1000.0, "GJ": 277.7777777778, "therm": 29.3071}),
    "distance": ("km", {"km": 1.0, "mi": 1.609344, "m": 0.001}),
    "mass": ("kg", {"kg": 1.0, "t": 1000.0, "lb": 0.45359237}),
    "count": ("night", {"night": 1.0}),
}

ALIASES: dict[str, str] = {
    "l": "L", "litre": "L", "litres": "L", "liter": "L", "liters": "L", "ltr": "L", "ltrs": "L",
    "m3": "m3", "m^3": "m3", "cubic metre": "m3", "cubic meter": "m3",
    "us_gal": "us_gal", "usgal": "us_gal", "us gal": "us_gal", "us gallon": "us_gal", "us gallons": "us_gal",
    "imp_gal": "imp_gal", "impgal": "imp_gal", "imp gal": "imp_gal", "uk gal": "imp_gal",
    "imperial gallon": "imp_gal", "imperial gallons": "imp_gal",
    "kwh": "kWh", "kw h": "kWh", "kilowatt hour": "kWh", "kilowatt hours": "kWh",
    "mwh": "MWh", "megawatt hour": "MWh", "megawatt hours": "MWh",
    "gj": "GJ", "therm": "therm", "therms": "therm",
    "km": "km", "kms": "km", "kilometre": "km", "kilometres": "km", "kilometer": "km", "kilometers": "km",
    "mi": "mi", "mile": "mi", "miles": "mi", "m": "m",
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "t": "t", "tonne": "t", "tonnes": "t", "metric ton": "t", "metric tons": "t",
    "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb",
    "night": "night", "nights": "night", "room night": "night", "room nights": "night",
}

AMBIGUOUS = {
    "gal": "ambiguous gallon: specify 'US gal' or 'imp gal'",
    "gallon": "ambiguous gallon: specify 'US gal' or 'imp gal'",
    "gallons": "ambiguous gallon: specify 'US gal' or 'imp gal'",
    "ton": "ambiguous ton (short/long/metric): use 'tonne' or 'lb'",
    "tons": "ambiguous ton (short/long/metric): use 'tonne' or 'lb'",
}


def canonical_unit(raw: object) -> str:
    """Return the canonical spelling of a unit string (case/whitespace tolerant)."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        raise UnitError("missing unit")
    key = re.sub(r"\s+", " ", str(raw).strip().lower().replace(".", ""))
    if key == "":
        raise UnitError("missing unit")
    if key in AMBIGUOUS:
        raise UnitError(AMBIGUOUS[key])
    if key not in ALIASES:
        raise UnitError(f"unknown unit '{raw}'")
    return ALIASES[key]


def dimension_of(unit: str) -> str:
    for dim, (_, table) in DIMENSIONS.items():
        if unit in table:
            return dim
    raise UnitError(f"unit '{unit}' has no dimension")


def to_base(value: float, raw_unit: object, expected_dimension: str) -> tuple[float, str]:
    """Convert ``value`` in ``raw_unit`` into the base unit of ``expected_dimension``."""
    unit = canonical_unit(raw_unit)
    dim = dimension_of(unit)
    if dim != expected_dimension:
        raise UnitError(f"unit '{raw_unit}' is {dim}, expected {expected_dimension}")
    base, table = DIMENSIONS[dim]
    return float(value) * table[unit], base


class FxTable:
    """Annual-average currency conversion to the reporting currency (GBP)."""

    def __init__(self, df: pd.DataFrame, base: str = "GBP"):
        self.base = base
        self.rates = {(r.currency.upper(), int(r.year)): float(r.rate_to_gbp) for r in df.itertuples()}

    @classmethod
    def from_csv(cls, path) -> "FxTable":
        return cls(pd.read_csv(path))

    def to_base(self, amount: float, currency: object, year: int) -> float:
        if currency is None or (isinstance(currency, float) and pd.isna(currency)):
            raise UnitError("missing currency")
        cur = str(currency).strip().upper()
        if cur in {"£", "GBP£"}:
            cur = "GBP"
        if cur in {"€"}:
            cur = "EUR"
        if cur in {"$", "US$"}:
            cur = "USD"
        key = (cur, int(year))
        if key not in self.rates:
            raise UnitError(f"no FX rate for {cur} in {year}")
        return float(amount) * self.rates[key]
