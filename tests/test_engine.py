"""Hand-calculated expected values (illustrative factors from data/emission_factors_v1.csv)."""
import pytest

from carbonfp.engine import calculate, dq_score, view


def kg(lines, rid, basis=None):
    s = lines[lines.record_id == rid]
    if basis:
        s = s[s.basis == basis]
    return s["kgco2e"].sum()


def test_no_rows_rejected(small_result):
    assert small_result["errors"].empty


def test_stationary_diesel(small_result):
    assert kg(small_result["lines"], "F1") == pytest.approx(100 * 2.66)          # 266.0


def test_natural_gas_mwh(small_result):
    assert kg(small_result["lines"], "F2") == pytest.approx(1000 * 0.183)         # 183.0


def test_mobile_petrol(small_result):
    assert kg(small_result["lines"], "F3") == pytest.approx(50 * 2.10)            # 105.0


def test_mobile_diesel_imperial_gallons_dayfirst_date(small_result):
    assert kg(small_result["lines"], "F4") == pytest.approx(10 * 4.54609 * 2.51)  # 114.106859


def test_scope2_location_vs_supplier_specific(small_result):
    L = small_result["lines"]
    assert kg(L, "E1", "location") == pytest.approx(1000 * 0.210)
    assert kg(L, "E1", "market") == pytest.approx(1000 * 0.250)


def test_scope2_residual_mix_when_no_supplier_factor(small_result):
    L = small_result["lines"]
    assert kg(L, "E2", "location") == pytest.approx(500 * 0.400)
    assert kg(L, "E2", "market") == pytest.approx(500 * 0.480)
    assert L[(L.record_id == "E2") & (L.basis == "market")].activity.iloc[0] == "residual_mix"


def test_green_tariff_zero_market(small_result):
    L = small_result["lines"]
    assert kg(L, "E3", "market") == 0
    assert kg(L, "E3", "location") == pytest.approx(1000 * 0.195)


def test_car_miles(small_result):
    assert kg(small_result["lines"], "T1") == pytest.approx(160.9344 * 0.17)      # 27.358848


def test_hotel_nights(small_result):
    assert kg(small_result["lines"], "T2") == pytest.approx(28.0)


def test_freight_road(small_result):
    assert kg(small_result["lines"], "R1") == pytest.approx(10 * 100 * 0.107)     # 107.0


def test_freight_sea_pounds(small_result):
    assert kg(small_result["lines"], "R2") == pytest.approx(5000 * 0.45359237 / 1000 * 200 * 0.016)


def test_spend_based_gbp(small_result):
    assert kg(small_result["lines"], "P1") == pytest.approx(1000 * 0.85)


def test_spend_based_eur_converted(small_result):
    assert kg(small_result["lines"], "P2") == pytest.approx(1000 * 0.85 * 1.10)   # 935.0


def test_activity_based_preferred_when_mass_given(small_result):
    L = small_result["lines"]
    row = L[L.record_id == "P3"].iloc[0]
    assert row.method == "activity" and row.kgco2e == pytest.approx(2000 * 0.95)


def test_totals_hand_calc(small_result):
    L = small_result["lines"]
    s1 = 266 + 183 + 105 + 10 * 4.54609 * 2.51
    s3 = 160.9344 * 0.17 + 28 + 107 + 5000 * 0.45359237 / 1000 * 200 * 0.016 + 850 + 935 + 1900
    s2_loc, s2_mkt = 210 + 200 + 195, 250 + 240 + 0
    assert view(L, "location").kgco2e.sum() == pytest.approx(s1 + s2_loc + s3)
    assert view(L, "market").kgco2e.sum() == pytest.approx(s1 + s2_mkt + s3)


def test_scope2_rows_doubled_only_in_raw_lines(small_result):
    L = small_result["lines"]
    assert len(L[L.scope == "Scope 2"]) == 6
    assert len(view(L, "market")[lambda d: d.scope == "Scope 2"]) == 3


def test_view_rejects_bad_basis(small_result):
    with pytest.raises(ValueError):
        view(small_result["lines"], "hybrid")


def test_dq_scores(small_result):
    assert dq_score("meter", "activity") == 100
    assert dq_score("invoice", "spend") == 45
    L = small_result["lines"]
    assert L[L.record_id == "F4"].dq_score.iloc[0] == 60
    assert L[L.record_id == "P1"].dq_score.iloc[0] == 45


def test_tco2e_column(small_result):
    L = small_result["lines"]
    assert (L.tco2e * 1000 - L.kgco2e).abs().max() < 1e-9


def test_factor_traceability(small_result):
    L = small_result["lines"]
    assert L.factor_id.notna().all()
    assert L[L.record_id == "F1"].factor_id.iloc[0] == "F-S1-002"


def test_empty_input(lib, regions):
    out = calculate({}, lib, regions)
    assert out.empty and "kgco2e" in out.columns


def test_demo_scope2_market_below_location_in_2025(demo_lines):
    v25 = demo_lines[(demo_lines.year == 2025) & (demo_lines.scope == "Scope 2")]
    assert v25[v25.basis == "market"].kgco2e.sum() < v25[v25.basis == "location"].kgco2e.sum()


def test_demo_categories_present(demo_lines):
    assert set(demo_lines.category) == {"stationary_combustion", "mobile_combustion", "electricity",
                                        "cat1", "cat4", "cat6"}
    assert set(demo_lines.method) >= {"activity", "spend", "location", "market"}
