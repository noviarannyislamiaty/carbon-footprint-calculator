import pandas as pd
import pytest

from carbonfp.ingest import (load_and_validate, parse_date, validate_electricity, validate_freight,
                             validate_fuel, validate_production, validate_spend, validate_travel)

FUEL_COLS = ["record_id", "site_id", "date", "fuel_type", "use", "quantity", "unit", "source"]


def fuel(*rows):
    return pd.DataFrame(list(rows), columns=FUEL_COLS)


def ok_row(**kw):
    r = dict(zip(FUEL_COLS, ["X1", "S01", "2024-02-01", "diesel", "mobile", "10", "L", "invoice"]))
    r.update(kw)
    return [r[c] for c in FUEL_COLS]


def test_parse_date_formats():
    assert parse_date("2024-03-15") == pd.Timestamp("2024-03-15")
    assert parse_date("15/03/2024") == pd.Timestamp("2024-03-15")


def test_parse_date_rejects():
    for bad in ["2025-02-30", "03-15-2024", "", None, "yesterday"]:
        with pytest.raises(ValueError):
            parse_date(bad)


def test_valid_fuel_row_normalised(ctx):
    clean, errs = validate_fuel(fuel(ok_row(quantity="2", unit="US gal")), ctx)
    assert errs.empty
    assert clean.loc[0, "quantity_base"] == pytest.approx(7.570823568)
    assert clean.loc[0, "month"] == "2024-02" and clean.loc[0, "year"] == 2024


@pytest.mark.parametrize("override,field,msg", [
    ({"quantity": "-5"}, "quantity", ">= 0"),
    ({"quantity": "abc"}, "quantity", "not a number"),
    ({"site_id": None}, "site_id", "missing site_id"),
    ({"site_id": "S99"}, "site_id", "unknown site"),
    ({"unit": "barrels"}, "unit", "unknown unit"),
    ({"unit": "gal"}, "unit", "ambiguous"),
    ({"unit": "kWh"}, "unit", "expected volume"),
    ({"fuel_type": "coal_tar"}, "fuel_type", "unknown fuel_type"),
    ({"use": "flying"}, "use", "unknown use"),
    ({"source": "guess"}, "source", "unknown source"),
    ({"date": "2023-12-31"}, "date", "outside reporting period"),
    ({"date": "31-31-2024"}, "date", "unparseable"),
    ({"record_id": None}, "record_id", "missing record_id"),
])
def test_fuel_errors(ctx, override, field, msg):
    clean, errs = validate_fuel(fuel(ok_row(**override)), ctx)
    assert clean.empty
    assert field in errs["field"].tolist()
    assert errs["error"].str.contains(msg).any()
    assert errs.loc[0, "row"] == 2  # first data row after header


def test_duplicate_record_id_flags_second(ctx):
    clean, errs = validate_fuel(fuel(ok_row(), ok_row()), ctx)
    assert len(clean) == 1 and len(errs) == 1
    assert errs.loc[0, "row"] == 3 and "duplicate" in errs.loc[0, "error"]


def test_mobile_gas_rejected(ctx):
    _, errs = validate_fuel(fuel(ok_row(fuel_type="natural_gas", unit="kWh")), ctx)
    assert "mobile natural gas" in errs.loc[0, "error"]


def test_zero_quantity_allowed(ctx):
    clean, errs = validate_fuel(fuel(ok_row(quantity="0")), ctx)
    assert errs.empty and clean.loc[0, "quantity_base"] == 0


def test_electricity_mwh(ctx):
    df = pd.DataFrame([["E", "S03", "2025-01-01", "2.5", "MWh", "Volta", "standard", "meter"]],
                      columns=["record_id", "site_id", "date", "quantity", "unit", "supplier", "tariff", "source"])
    clean, errs = validate_electricity(df, ctx)
    assert errs.empty and clean.loc[0, "quantity_base"] == 2500


def test_electricity_bad_tariff(ctx):
    df = pd.DataFrame([["E", "S03", "2025-01-01", "1", "kWh", "Volta", "purple", "meter"]],
                      columns=["record_id", "site_id", "date", "quantity", "unit", "supplier", "tariff", "source"])
    _, errs = validate_electricity(df, ctx)
    assert "unknown tariff" in errs.loc[0, "error"]


def test_travel_wrong_dimension(ctx):
    df = pd.DataFrame([["T", "S01", "2024-01-05", "rail", "10", "kWh", "invoice"]],
                      columns=["record_id", "site_id", "date", "mode", "quantity", "unit", "source"])
    clean, errs = validate_travel(df, ctx)
    assert clean.empty and "expected distance" in errs.loc[0, "error"]


def test_freight_tonne_km(ctx):
    df = pd.DataFrame([["R", "S01", "2024-01-05", "road", "2000", "kg", "10", "miles", "invoice"]],
                      columns=["record_id", "site_id", "date", "mode", "mass", "mass_unit", "distance", "distance_unit", "source"])
    clean, errs = validate_freight(df, ctx)
    assert errs.empty
    assert clean.loc[0, "quantity_base"] == pytest.approx(2 * 16.09344)


def test_spend_currency_conversion_and_quantity(ctx):
    df = pd.DataFrame([["P", "S03", "2025-01-05", "plastics", "1000", "EUR", "500", "kg", "invoice"]],
                      columns=["record_id", "site_id", "date", "category", "amount", "currency", "quantity", "quantity_unit", "source"])
    clean, errs = validate_spend(df, ctx)
    assert errs.empty
    assert clean.loc[0, "amount_gbp"] == pytest.approx(840.0)
    assert clean.loc[0, "quantity_kg"] == 500


def test_spend_unknown_currency(ctx):
    df = pd.DataFrame([["P", "S03", "2025-01-05", "plastics", "1000", "JPY", None, None, "invoice"]],
                      columns=["record_id", "site_id", "date", "category", "amount", "currency", "quantity", "quantity_unit", "source"])
    _, errs = validate_spend(df, ctx)
    assert errs.loc[0, "field"] == "currency"


def test_production_validation(ctx):
    df = pd.DataFrame([["S03", "2024-01", "1000", "EUR", "50"], ["S01", "2024-13", "1", "GBP", "1"]],
                      columns=["site_id", "month", "revenue", "currency", "units_produced"])
    clean, errs = validate_production(df, ctx)
    assert len(clean) == 1 and clean.loc[0, "revenue_gbp"] == pytest.approx(850)
    assert errs.loc[0, "field"] == "month"


def test_demo_data_error_report(demo_result):
    errs = demo_result["errors"]
    # 12 deliberately broken rows are injected by the generator; each must be caught exactly once
    assert len(errs) == 12
    assert errs["record_id"].nunique() == 12
    assert set(errs["file"]) == {"fuel.csv", "electricity.csv", "travel.csv", "spend.csv"}


def test_demo_valid_counts(demo_result):
    n = {k: len(v) for k, v in demo_result["clean"].items()}
    assert n["production"] == 72  # 3 sites x 24 months
    assert n["electricity"] == 72
    assert n["fuel"] == 177


def test_load_and_validate_missing_dataset(ctx, raw_small):
    clean, errs = load_and_validate({"fuel": raw_small["fuel"]}, ctx)
    assert len(clean["fuel"]) == 4 and clean["spend"].empty and errs.empty
