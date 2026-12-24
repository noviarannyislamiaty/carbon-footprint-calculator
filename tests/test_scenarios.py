import pytest

from carbonfp import scenarios
from carbonfp.scenarios import Drivers, Lever, combined, crf, drivers_from_lines, macc


def base():
    return Drivers(elec_grid_kwh=100_000, elec_green_kwh=0, f_elec=0.3, mobile_litres=10_000, f_mobile=2.5,
                   gas_kwh=200_000, f_gas=0.2, road_tkm=50_000, f_road=0.1, rail_tkm_added=0, f_rail=0.03,
                   cat1_kg=100_000, other_kg=5_000)


def test_total_hand_calc():
    # 30,000 + 25,000 + 40,000 + 5,000 + 0 + 100,000 + 5,000
    assert base().total_kg() == pytest.approx(205_000)


def test_crf_values():
    assert crf(0.08, 10) == pytest.approx(0.149029, rel=1e-5)
    assert crf(0.0, 5) == pytest.approx(0.2)
    with pytest.raises(ValueError):
        crf(0.05, 0)


def test_renewable_lever():
    new, cost = Lever("re", "renewable_electricity", 0.5, params={"premium_per_mwh": 10}).apply(base(), 0.08)
    assert base().total_kg() - new.total_kg() == pytest.approx(15_000)
    assert cost == pytest.approx(500.0)  # 50 MWh x GBP 10


def test_fleet_lever_adds_electricity():
    lv = Lever("ev", "fleet_electrification", 0.5, capex_gbp=0,
               params={"kwh_per_litre_displaced": 3.0, "fuel_price_per_litre": 1.5, "elec_price_per_kwh": 0.2})
    new, cost = lv.apply(base(), 0.08)
    # removes 5,000 L x 2.5 = 12,500 kg; adds 15,000 kWh x 0.3 = 4,500 kg
    assert base().total_kg() - new.total_kg() == pytest.approx(8_000)
    assert cost == pytest.approx(-7_500 + 3_000)


def test_heat_pump_lever():
    lv = Lever("hp", "heat_pump", 0.25, capex_gbp=100_000, lifetime_years=10,
               params={"boiler_efficiency": 0.9, "cop": 3.0, "gas_price_per_kwh": 0.05, "elec_price_per_kwh": 0.2})
    new, cost = lv.apply(base(), 0.08)
    # gas 50,000 kWh -> -10,000 kg; elec 15,000 kWh -> +4,500 kg
    assert base().total_kg() - new.total_kg() == pytest.approx(5_500)
    assert cost == pytest.approx(100_000 * crf(0.08, 10) - 2_500 + 3_000)


def test_modal_shift_lever():
    new, cost = Lever("ms", "modal_shift", 0.4, params={"cost_delta_per_tkm": -0.01}).apply(base(), 0.08)
    # 20,000 tkm: road 2,000 kg -> rail 600 kg
    assert base().total_kg() - new.total_kg() == pytest.approx(1_400)
    assert cost == pytest.approx(-200)


def test_supplier_and_efficiency_levers():
    new, cost = Lever("s", "supplier_engagement", 0.1, params={"programme_cost_per_year": 1000}).apply(base(), 0.08)
    assert base().total_kg() - new.total_kg() == pytest.approx(10_000) and cost == 1000
    new, cost = Lever("e", "efficiency", 0.1, params={"elec_price_per_kwh": 0.2}).apply(base(), 0.08)
    assert base().total_kg() - new.total_kg() == pytest.approx(3_000) and cost == pytest.approx(-2_000)


def test_lever_validation():
    with pytest.raises(ValueError):
        Lever("x", "renewable_electricity", 1.5).apply(base(), 0.08)
    with pytest.raises(ValueError):
        Lever("x", "magic", 0.5).apply(base(), 0.08)


def test_apply_does_not_mutate_input():
    b = base()
    Lever("re", "renewable_electricity", 1.0).apply(b, 0.08)
    assert b.elec_grid_kwh == 100_000


def test_macc_sorted_and_cumulative():
    levers = [Lever("re", "renewable_electricity", 1.0, params={"premium_per_mwh": 10}),
              Lever("e", "efficiency", 0.1, params={"elec_price_per_kwh": 0.2})]
    m = macc(base(), levers)
    assert m["lever"].tolist() == ["e", "re"]
    assert m["cost_per_tco2e"].is_monotonic_increasing
    assert m["cum_abatement_tco2e"].iloc[-1] == pytest.approx(m["abatement_tco2e"].sum())


def test_combined_avoids_double_counting():
    levers = [Lever("re", "renewable_electricity", 1.0, params={"premium_per_mwh": 10}),
              Lever("e", "efficiency", 0.1, params={"elec_price_per_kwh": 0.2})]
    c = combined(base(), levers)
    # efficiency first (-3,000 kg), then all remaining grid to green (-27,000 kg) = 30,000 kg, not 33,000
    assert c["reduction_tco2e"] == pytest.approx(30.0)
    assert sum(m["abatement_tco2e"] for m in macc(base(), levers).to_dict("records")) == pytest.approx(33.0)


def test_drivers_reconcile_with_inventory(demo_lines):
    from carbonfp.analysis import by_scope
    d = drivers_from_lines(demo_lines, 2025)
    assert d.total_kg() / 1000 == pytest.approx(by_scope(demo_lines, "market", 2025).sum())
    assert d.elec_green_kwh > 0 and d.mobile_litres > 0


def test_demo_default_levers(demo_lines):
    d = drivers_from_lines(demo_lines, 2025)
    m = macc(d, scenarios.DEFAULT_LEVERS)
    assert len(m) == len(scenarios.DEFAULT_LEVERS)
    assert (m["abatement_tco2e"] > 0).all()
    c = combined(d, scenarios.DEFAULT_LEVERS)
    assert 0 < c["reduction_pct"] < 100


def test_lever_from_dict():
    lv = scenarios.lever_from_dict({"kind": "heat_pump", "share": "0.3", "capex_gbp": 10})
    assert lv.name == "heat_pump" and lv.share == 0.3 and lv.capex_gbp == 10.0
