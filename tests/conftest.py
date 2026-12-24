import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from carbonfp import DATA_DIR, DEFAULT_FACTORS  # noqa: E402
from carbonfp.factors import FactorLibrary  # noqa: E402
from carbonfp.ingest import ValidationContext, load_and_validate, read_raw  # noqa: E402
from carbonfp.pipeline import compute, load_context  # noqa: E402
from carbonfp.units import FxTable  # noqa: E402


@pytest.fixture(scope="session")
def lib():
    return FactorLibrary.from_csv(DEFAULT_FACTORS)


@pytest.fixture(scope="session")
def ctx():
    return load_context(DATA_DIR)[0]


@pytest.fixture(scope="session")
def regions():
    return load_context(DATA_DIR)[1]


def small_raw():
    """Hand-calculable dataset (expected values worked out in tests/test_engine.py)."""
    return {
        "fuel": pd.DataFrame([
            ["F1", "S01", "2024-03-10", "diesel", "stationary", "100", "L", "invoice"],
            ["F2", "S01", "2024-03-11", "natural_gas", "stationary", "1", "MWh", "meter"],
            ["F3", "S02", "2024-03-12", "petrol", "mobile", "50", "litres", "invoice"],
            ["F4", "S02", "12/03/2024", "diesel", "mobile", "10", "imp gal", "estimate"],
        ], columns=["record_id", "site_id", "date", "fuel_type", "use", "quantity", "unit", "source"]),
        "electricity": pd.DataFrame([
            ["E1", "S01", "2024-06-01", "1", "MWh", "Brightwater Power", "standard", "meter"],
            ["E2", "S03", "2025-06-01", "500", "kWh", "Volta Regional", "standard", "meter"],
            ["E3", "S01", "2025-06-01", "1000", "kWh", "Brightwater Power", "green", "meter"],
        ], columns=["record_id", "site_id", "date", "quantity", "unit", "supplier", "tariff", "source"]),
        "travel": pd.DataFrame([
            ["T1", "S02", "2024-05-05", "car", "100", "miles", "invoice"],
            ["T2", "S01", "2024-05-06", "hotel", "2", "nights", "invoice"],
        ], columns=["record_id", "site_id", "date", "mode", "quantity", "unit", "source"]),
        "freight": pd.DataFrame([
            ["R1", "S01", "2024-07-01", "road", "10", "t", "100", "km", "invoice"],
            ["R2", "S03", "2024-07-02", "sea", "5000", "lb", "200", "km", "estimate"],
        ], columns=["record_id", "site_id", "date", "mode", "mass", "mass_unit", "distance", "distance_unit", "source"]),
        "spend": pd.DataFrame([
            ["P1", "S02", "2024-08-01", "paper_pulp", "1000", "GBP", None, None, "invoice"],
            ["P2", "S03", "2024-08-02", "plastics", "1000", "EUR", None, None, "invoice"],
            ["P3", "S01", "2024-08-03", "paper_pulp", "5000", "GBP", "2", "t", "invoice"],
        ], columns=["record_id", "site_id", "date", "category", "amount", "currency", "quantity", "quantity_unit", "source"]),
    }


@pytest.fixture
def raw_small():
    return small_raw()


@pytest.fixture(scope="session")
def small_result():
    return compute(small_raw())


@pytest.fixture(scope="session")
def demo_result():
    return compute(read_raw(DATA_DIR / "raw"))


@pytest.fixture(scope="session")
def demo_lines(demo_result):
    return demo_result["lines"]
