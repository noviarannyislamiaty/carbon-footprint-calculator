"""Reduction scenario modeller and marginal abatement cost curve (MACC).

Baseline "drivers" are extracted from one year's market-based inventory. Each
lever changes drivers (e.g. moves diesel litres to electricity kWh). Levers are
evaluated individually against the baseline (for the MACC) and sequentially,
cheapest first, for a combined scenario that avoids double counting
(e.g. renewable electricity applied after fleet electrification also covers the
new EV load). Costs and technical parameters are illustrative assumptions.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field

import pandas as pd

from .engine import view


def crf(rate: float, years: int) -> float:
    """Capital recovery factor: converts an upfront capex into an equal annual cost."""
    if years <= 0:
        raise ValueError("years must be > 0")
    if rate == 0:
        return 1.0 / years
    return rate * (1 + rate) ** years / ((1 + rate) ** years - 1)


@dataclass
class Drivers:
    elec_grid_kwh: float      # electricity carrying a non-zero market factor
    elec_green_kwh: float     # electricity on zero-carbon contractual instruments
    f_elec: float             # kgCO2e/kWh weighted market factor of grid kWh
    mobile_litres: float
    f_mobile: float           # kgCO2e/L weighted
    gas_kwh: float
    f_gas: float
    road_tkm: float
    f_road: float
    rail_tkm_added: float
    f_rail: float
    cat1_kg: float
    other_kg: float

    def total_kg(self) -> float:
        return (self.elec_grid_kwh * self.f_elec + self.mobile_litres * self.f_mobile
                + self.gas_kwh * self.f_gas + self.road_tkm * self.f_road
                + self.rail_tkm_added * self.f_rail + self.cat1_kg + self.other_kg)


def drivers_from_lines(lines: pd.DataFrame, year: int, rail_factor: float = 0.028) -> Drivers:
    v = view(lines, "market")
    v = v[v.year == year]
    total = v["kgco2e"].sum()
    el = v[v.category == "electricity"]
    grid = el[el.factor_value > 0]
    green = el[el.factor_value == 0]
    mob = v[v.category == "mobile_combustion"]
    gas = v[(v.category == "stationary_combustion") & (v.activity == "natural_gas")]
    road = v[(v.category == "cat4") & (v.activity == "road")]
    cat1 = v[v.category == "cat1"]

    def ratio(df):
        q = df["activity_value"].sum()
        return float(df["kgco2e"].sum() / q) if q > 0 else 0.0

    d = Drivers(
        elec_grid_kwh=float(grid.activity_value.sum()), elec_green_kwh=float(green.activity_value.sum()),
        f_elec=ratio(grid), mobile_litres=float(mob.activity_value.sum()), f_mobile=ratio(mob),
        gas_kwh=float(gas.activity_value.sum()), f_gas=ratio(gas), road_tkm=float(road.activity_value.sum()),
        f_road=ratio(road), rail_tkm_added=0.0, f_rail=rail_factor, cat1_kg=float(cat1.kgco2e.sum()), other_kg=0.0,
    )
    d.other_kg = float(total - d.total_kg())
    return d


@dataclass
class Lever:
    name: str
    kind: str
    share: float
    capex_gbp: float = 0.0
    lifetime_years: int = 10
    params: dict = field(default_factory=dict)

    def apply(self, d: Drivers, discount_rate: float) -> tuple[Drivers, float]:
        """Return (new drivers, annualised net cost in GBP; negative = saving)."""
        if not 0 <= self.share <= 1:
            raise ValueError(f"{self.name}: share must be within [0, 1]")
        n = copy.deepcopy(d)
        p = self.params
        annual_capex = self.capex_gbp * crf(discount_rate, self.lifetime_years) if self.capex_gbp else 0.0
        if self.kind == "efficiency":            # cut electricity demand
            saved_grid = n.elec_grid_kwh * self.share
            saved_green = n.elec_green_kwh * self.share
            n.elec_grid_kwh -= saved_grid
            n.elec_green_kwh -= saved_green
            opex = -(saved_grid + saved_green) * p.get("elec_price_per_kwh", 0.22)
        elif self.kind == "renewable_electricity":  # move grid kWh to zero-carbon contracts
            moved = n.elec_grid_kwh * self.share
            n.elec_grid_kwh -= moved
            n.elec_green_kwh += moved
            opex = moved / 1000 * p.get("premium_per_mwh", 8.0)
        elif self.kind == "fleet_electrification":
            litres = n.mobile_litres * self.share
            kwh = litres * p.get("kwh_per_litre_displaced", 3.2)
            n.mobile_litres -= litres
            n.elec_grid_kwh += kwh
            opex = -litres * p.get("fuel_price_per_litre", 1.45) + kwh * p.get("elec_price_per_kwh", 0.22)
        elif self.kind == "heat_pump":
            gas = n.gas_kwh * self.share
            kwh = gas * p.get("boiler_efficiency", 0.85) / p.get("cop", 3.0)
            n.gas_kwh -= gas
            n.elec_grid_kwh += kwh
            opex = -gas * p.get("gas_price_per_kwh", 0.06) + kwh * p.get("elec_price_per_kwh", 0.22)
        elif self.kind == "modal_shift":
            tkm = n.road_tkm * self.share
            n.road_tkm -= tkm
            n.rail_tkm_added += tkm
            opex = tkm * p.get("cost_delta_per_tkm", -0.004)
        elif self.kind == "supplier_engagement":
            n.cat1_kg *= 1 - self.share
            opex = p.get("programme_cost_per_year", 60_000.0)
        else:
            raise ValueError(f"unknown lever kind '{self.kind}'")
        return n, annual_capex + opex


DEFAULT_LEVERS = [
    Lever("LED lighting & compressed-air fixes (-8% electricity)", "efficiency", 0.08, capex_gbp=180_000, lifetime_years=10),
    Lever("Renewable electricity PPA/tariff (100% of remaining grid)", "renewable_electricity", 1.0),
    Lever("Forklift & van electrification (60% of fleet fuel)", "fleet_electrification", 0.6,
          capex_gbp=650_000, lifetime_years=8),
    Lever("Heat pumps for low-temperature heat (25% of gas)", "heat_pump", 0.25, capex_gbp=2_400_000, lifetime_years=15),
    Lever("Road-to-rail modal shift (30% of road t.km)", "modal_shift", 0.3, capex_gbp=0.0),
    Lever("Supplier engagement on purchased goods (-5% Cat 1)", "supplier_engagement", 0.05),
]


def macc(baseline: Drivers, levers: list[Lever], discount_rate: float = 0.08) -> pd.DataFrame:
    """Each lever evaluated alone against the baseline, sorted by cost per tonne."""
    rows = []
    base = baseline.total_kg()
    for lv in levers:
        new, cost = lv.apply(baseline, discount_rate)
        abate_t = (base - new.total_kg()) / 1000
        rows.append({"lever": lv.name, "kind": lv.kind, "abatement_tco2e": abate_t, "annual_cost_gbp": cost,
                     "cost_per_tco2e": cost / abate_t if abate_t > 0 else float("nan")})
    df = pd.DataFrame(rows).sort_values("cost_per_tco2e", na_position="last").reset_index(drop=True)
    df["cum_abatement_tco2e"] = df["abatement_tco2e"].cumsum()
    return df


def combined(baseline: Drivers, levers: list[Lever], discount_rate: float = 0.08) -> dict:
    """Apply levers sequentially in MACC order; returns stepwise results and the end state."""
    order = macc(baseline, levers, discount_rate)["lever"].tolist()
    by_name = {lv.name: lv for lv in levers}
    d, steps, total_cost = baseline, [], 0.0
    for name in order:
        before = d.total_kg()
        d, cost = by_name[name].apply(d, discount_rate)
        total_cost += cost
        steps.append({"lever": name, "abatement_tco2e": (before - d.total_kg()) / 1000, "annual_cost_gbp": cost})
    base_t = baseline.total_kg() / 1000
    end_t = d.total_kg() / 1000
    return {"baseline_tco2e": base_t, "scenario_tco2e": end_t, "reduction_tco2e": base_t - end_t,
            "reduction_pct": (base_t - end_t) / base_t * 100, "annual_cost_gbp": total_cost,
            "steps": steps, "end_drivers": asdict(d)}


def lever_from_dict(d: dict) -> Lever:
    return Lever(name=d.get("name", d["kind"]), kind=d["kind"], share=float(d["share"]),
                 capex_gbp=float(d.get("capex_gbp", 0.0)), lifetime_years=int(d.get("lifetime_years", 10)),
                 params=dict(d.get("params", {})))
