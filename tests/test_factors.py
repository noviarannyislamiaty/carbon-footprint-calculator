import pandas as pd
import pytest

from carbonfp import DEFAULT_FACTORS
from carbonfp.factors import REQUIRED_COLUMNS, FactorError, FactorLibrary


def test_factor_file_schema_and_version(lib):
    assert list(pd.read_csv(DEFAULT_FACTORS).columns) == REQUIRED_COLUMNS
    assert lib.version == "v1.0"


def test_every_factor_labelled_illustrative():
    df = pd.read_csv(DEFAULT_FACTORS)
    assert (df["source"] == "ILLUSTRATIVE").all()
    assert df["notes"].str.len().gt(0).all()


def test_lookup_time_dependent_grid_factor(lib):
    assert lib.lookup("electricity_location", "grid", "2024-06-01", "GRID-NORTH").value == 0.210
    assert lib.lookup("electricity_location", "grid", "2025-06-01", "GRID-NORTH").value == 0.195
    assert lib.lookup("electricity_location", "grid", "2025-06-01", "GRID-EAST").value == 0.400


def test_lookup_falls_back_to_all_region(lib):
    f = lib.lookup("stationary_combustion", "diesel", "2024-01-01", "GRID-NORTH")
    assert f.region == "ALL" and f.value == 2.66


def test_lookup_missing_raises(lib):
    with pytest.raises(FactorError):
        lib.lookup("cat6_travel", "rocket", "2024-01-01")
    with pytest.raises(FactorError):
        lib.lookup("cat6_travel", "rail", "2030-01-01")


def test_has(lib):
    assert lib.has("electricity_supplier", "Brightwater Power|green")
    assert not lib.has("electricity_supplier", "Volta Regional|standard")


def _base_df():
    return pd.read_csv(DEFAULT_FACTORS)


def test_rejects_negative_factor():
    df = _base_df()
    df.loc[0, "kgco2e_per_unit"] = -1
    with pytest.raises(FactorError, match="negative"):
        FactorLibrary(df)


def test_rejects_duplicate_id():
    df = _base_df()
    df.loc[1, "factor_id"] = df.loc[0, "factor_id"]
    with pytest.raises(FactorError, match="duplicate"):
        FactorLibrary(df)


def test_rejects_overlapping_validity():
    df = _base_df()
    df.loc[df.factor_id == "F-S2-002", "valid_from"] = "2024-06-01"
    with pytest.raises(FactorError, match="overlapping"):
        FactorLibrary(df)


def test_rejects_missing_columns():
    with pytest.raises(FactorError, match="missing columns"):
        FactorLibrary(_base_df().drop(columns=["source"]))


def test_to_records_serialisable(lib):
    recs = lib.to_records()
    assert len(recs) == len(_base_df())
    assert recs[0]["valid_from"] == "2024-01-01"
