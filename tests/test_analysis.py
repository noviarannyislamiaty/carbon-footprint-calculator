import pandas as pd
import pytest

from carbonfp import analysis
from carbonfp.engine import view


def test_by_scope_small(small_result):
    s = analysis.by_scope(small_result["lines"], "market")
    assert list(s.index) == ["Scope 1", "Scope 2", "Scope 3"]
    assert s["Scope 2"] == pytest.approx(0.49)


def test_by_scope_year_filter(small_result):
    s = analysis.by_scope(small_result["lines"], "location", 2025)
    assert s["Scope 1"] == 0 and s["Scope 2"] == pytest.approx(0.395)


def test_by_site_totals_match(demo_lines):
    t = analysis.by_site(demo_lines, "market", 2025)
    assert t["Total"].sum() == pytest.approx(analysis.by_scope(demo_lines, "market", 2025).sum())
    assert set(t.index) == {"S01", "S02", "S03"}


def test_by_month_has_24_months(demo_lines):
    m = analysis.by_month(demo_lines, "market")
    assert len(m) == 24 and m.index[0] == "2024-01" and m.index[-1] == "2025-12"
    assert m["Total"].sum() == pytest.approx(view(demo_lines, "market").tco2e.sum())


def test_gas_seasonality_visible(demo_lines):
    v = view(demo_lines, "market")
    gas = v[v.activity == "natural_gas"].groupby("month").tco2e.sum()
    assert gas["2024-01"] > 1.5 * gas["2024-07"]


def test_by_category_sorted(demo_lines):
    c = analysis.by_category(demo_lines, "market", 2025)
    assert c.is_monotonic_decreasing
    assert c.index[0].startswith("Scope 3 Cat 1")


def test_intensity_hand_calc():
    lines = pd.DataFrame({"basis": ["both", "both"], "year": [2024, 2025], "tco2e": [100.0, 90.0],
                          "scope": ["Scope 1"] * 2})
    prod = pd.DataFrame({"year": [2024, 2025], "revenue_gbp": [2e6, 3e6], "units_produced": [50_000, 60_000]})
    i = analysis.intensity(lines, prod, "market")
    assert i.loc[2024, "tco2e_per_gbp_m_revenue"] == pytest.approx(50.0)
    assert i.loc[2025, "tco2e_per_gbp_m_revenue"] == pytest.approx(30.0)
    assert i.loc[2024, "kgco2e_per_1000_units"] == pytest.approx(2000.0)
    assert i.loc[2025, "kgco2e_per_1000_units"] == pytest.approx(1500.0)


def test_yoy_hand_calc():
    lines = pd.DataFrame({"basis": ["both"] * 4, "year": [2024, 2025, 2024, 2025],
                          "scope": ["Scope 1", "Scope 1", "Scope 3", "Scope 3"], "tco2e": [100.0, 80.0, 50.0, 60.0]})
    y = analysis.yoy(lines, "market", 2024, 2025)
    assert y.loc["Scope 1", "change_pct"] == pytest.approx(-20.0)
    assert y.loc["Scope 3", "change_pct"] == pytest.approx(20.0)
    assert y.loc["Total", "change_t"] == pytest.approx(-10.0)
    assert pd.isna(y.loc["Scope 2", "change_pct"])  # zero base -> undefined, not inf


def test_demo_yoy_scope2_market_drop(demo_lines):
    y = analysis.yoy(demo_lines, "market")
    # S01 moved to a (fictional) certified green tariff in 2025
    assert y.loc["Scope 2", "change_pct"] < -25


def test_data_quality_weighting():
    lines = pd.DataFrame({"basis": ["both", "both"], "year": [2024, 2024], "category_label": ["a", "b"],
                          "kgco2e": [300.0, 100.0], "dq_score": [100.0, 40.0], "method": ["activity", "spend"]})
    dq = analysis.data_quality(lines, "market")
    assert dq["overall"] == pytest.approx(85.0)
    assert dq["spend_based_share_pct"] == pytest.approx(25.0)
    assert dq["by_category"] == {"a": 100.0, "b": 40.0}


def test_demo_dq_range(demo_lines):
    dq = analysis.data_quality(demo_lines, "market", 2025)
    assert 0 < dq["overall"] <= 100


def test_hotspots_pareto():
    lines = pd.DataFrame({"basis": ["both"] * 4, "year": [2025] * 4, "site_id": ["A", "B", "C", "D"],
                          "category_label": ["x"] * 4, "activity": ["y"] * 4, "tco2e": [50.0, 30.0, 15.0, 5.0]})
    h = analysis.hotspots(lines, "market", 2025, threshold=0.8)
    assert h["cum_share_pct"].iloc[-1] == pytest.approx(100.0)
    assert h["in_hotspot"].tolist() == [True, True, False, False]


def test_demo_top_hotspot_is_paper(demo_lines):
    h = analysis.hotspots(demo_lines, "market", 2025)
    assert h.iloc[0]["activity"] == "paper_pulp" and h.iloc[0]["site_id"] == "S01"
