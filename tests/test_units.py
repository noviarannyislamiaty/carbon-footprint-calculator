import pandas as pd
import pytest

from carbonfp.units import FxTable, UnitError, canonical_unit, dimension_of, to_base


ALIASES_CASES = [
    ("Litres", "L"), (" l ", "L"), ("LITERS", "L"), ("US gal", "us_gal"), ("imp gal", "imp_gal"),
    ("kwh", "kWh"), ("MWh", "MWh"), ("therms", "therm"), ("Miles", "mi"), ("tonnes", "t"),
    ("lbs", "lb"), ("nights", "night"), ("kW.h", "kWh"),
]


def test_canonical_aliases():
    for raw, expected in ALIASES_CASES:
        assert canonical_unit(raw) == expected, raw


def test_ambiguous_units_rejected():
    for raw in ["gal", "Gallons", "ton"]:
        with pytest.raises(UnitError, match="ambiguous"):
            canonical_unit(raw)


def test_unknown_or_missing_unit():
    for raw in ["barrels", "", None, float("nan")]:
        with pytest.raises(UnitError):
            canonical_unit(raw)


CONVERSION_CASES = [
    (1, "us_gal", "volume", 3.785411784),
    (1, "imp gal", "volume", 4.54609),
    (2, "m3", "volume", 2000.0),
    (1.5, "MWh", "energy", 1500.0),
    (1, "GJ", "energy", 277.7777777778),
    (10, "therms", "energy", 293.071),
    (100, "miles", "distance", 160.9344),
    (2, "t", "mass", 2000.0),
    (1000, "lb", "mass", 453.59237),
]


def test_to_base_conversions():
    for value, unit, dim, expected in CONVERSION_CASES:
        assert to_base(value, unit, dim)[0] == pytest.approx(expected), unit


def test_wrong_dimension_rejected():
    with pytest.raises(UnitError, match="expected distance"):
        to_base(5, "kWh", "distance")


def test_dimension_of():
    assert dimension_of("km") == "distance"
    with pytest.raises(UnitError):
        dimension_of("furlong")


@pytest.fixture
def fx():
    return FxTable(pd.DataFrame({"currency": ["GBP", "EUR", "EUR", "USD"], "year": [2024, 2024, 2025, 2024],
                                 "rate_to_gbp": [1.0, 0.85, 0.84, 0.78]}))


def test_fx_conversion_by_year(fx):
    assert fx.to_base(100, "EUR", 2024) == pytest.approx(85.0)
    assert fx.to_base(100, "eur", 2025) == pytest.approx(84.0)


def test_fx_symbols(fx):
    assert fx.to_base(10, "€", 2024) == pytest.approx(8.5)
    assert fx.to_base(10, "$", 2024) == pytest.approx(7.8)
    assert fx.to_base(10, "£", 2024) == pytest.approx(10.0)


def test_fx_missing_rate(fx):
    with pytest.raises(UnitError, match="no FX rate"):
        fx.to_base(10, "JPY", 2024)
    with pytest.raises(UnitError, match="missing currency"):
        fx.to_base(10, None, 2024)
