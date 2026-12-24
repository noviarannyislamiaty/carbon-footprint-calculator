"""Seeded synthetic activity data for the fictional client Fernhollow Packaging Ltd.

3 sites x 24 months (Jan 2024 - Dec 2025). Deliberately messy: mixed units,
mixed currencies, two date formats, plus a fixed set of invalid rows so the
validation layer has something to catch.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

MONTHS = pd.period_range("2024-01", "2025-12", freq="M")
SITES = ["S01", "S02", "S03"]


def _season(month: int) -> float:
    """Heating seasonality: ~1.35 in January, ~0.65 in July."""
    return 1.0 + 0.35 * np.cos(2 * np.pi * (month - 1) / 12)


def generate(out_dir: str | Path, seed: int = 42) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fuel, elec, travel, freight, spend, prod = [], [], [], [], [], []
    ids = {"FU": 0, "EL": 0, "TR": 0, "FR": 0, "SP": 0}

    def nid(prefix):
        ids[prefix] += 1
        return f"{prefix}-{ids[prefix]:05d}"

    for p in MONTHS:
        y, m = p.year, p.month
        day = f"{y}-{m:02d}-"
        growth = 1.04 if y == 2025 else 1.0
        eff = 0.97 if y == 2025 else 1.0  # gas efficiency project in 2025
        s = _season(m)
        noise = lambda: rng.normal(1.0, 0.05)  # noqa: E731

        # ---------------- S01 corrugated mill (big gas user) ----------------
        fuel.append([nid("FU"), "S01", day + "28", "natural_gas", "stationary",
                     round(900_000 * s * growth * eff * noise()), "kWh", "meter"])
        if m % 3 == 0:
            fuel.append([nid("FU"), "S01", day + "15", "diesel", "stationary",
                         round(800 * noise()), "Litres", "invoice"])
        fuel.append([nid("FU"), "S01", day + "20", "diesel", "mobile",
                     round(4_000 * growth * noise()), "L", "invoice"])
        tariff = "green" if y == 2025 else "standard"
        elec.append([nid("EL"), "S01", day + "01", round(450_000 * growth * noise()), "kWh",
                     "Brightwater Power", tariff, "meter"])

        # ---------------- S02 converting (UK-style, some miles) ----------------
        fuel.append([nid("FU"), "S02", day + "28", "natural_gas", "stationary",
                     round(150_000 * s * growth * eff * noise()), "kWh", "meter"])
        fuel.append([nid("FU"), "S02", day + "18", "diesel", "mobile",
                     round(1_500 * growth * noise()), "litres", "invoice"])
        fuel.append([nid("FU"), "S02", day + "18", "petrol", "mobile",
                     round(160 * noise(), 1), "imp gal", "invoice"])
        elec.append([nid("EL"), "S02", day + "01", round(180_000 * growth * noise()), "kWh",
                     "Kestrel Energy", "standard", "invoice"])

        # ---------------- S03 flexible film (Eastmark, therms/MWh/EUR) ----------------
        fuel.append([nid("FU"), "S03", day + "27", "natural_gas", "stationary",
                     round(80_000 * s * growth * eff / 29.3071 * noise()), "therms", "invoice"])
        fuel.append([nid("FU"), "S03", day + "22", "lpg", "stationary",
                     round(1_200 * growth * noise()), "L", "estimate" if m % 4 == 0 else "invoice"])
        elec.append([nid("EL"), "S03", day + "01", round(300 * growth * noise(), 1), "MWh",
                     "Volta Regional", "standard", "meter"])

        # ---------------- business travel ----------------
        for site, base_trips in (("S01", 6), ("S02", 3), ("S03", 4)):
            for _ in range(rng.poisson(base_trips)):
                mode = rng.choice(["air_short", "rail", "car", "hotel"], p=[0.3, 0.25, 0.25, 0.2])
                d = int(rng.integers(1, 28))
                date = f"{d:02d}/{m:02d}/{y}" if site == "S02" else f"{day}{d:02d}"
                if mode == "air_short":
                    q, u = round(rng.uniform(400, 1_800) * 2), "km"
                elif mode == "rail":
                    q, u = round(rng.uniform(80, 600) * 2), "km"
                elif mode == "car":
                    q, u = (round(rng.uniform(50, 400)), "miles") if site == "S02" else (round(rng.uniform(80, 650)), "km")
                else:
                    q, u = int(rng.integers(1, 5)), "nights"
                travel.append([nid("TR"), site, date, mode, q, u, "invoice"])
            if m in (3, 9) and site == "S01":
                travel.append([nid("TR"), site, f"{day}10", "air_long", round(rng.uniform(9_000, 13_000) * 2), "km", "invoice"])

        # ---------------- upstream freight (Cat 4) ----------------
        for site, n_ship, tonnes, km in (("S01", 10, 22.0, 180), ("S02", 6, 12.0, 120), ("S03", 5, 15.0, 260)):
            for _ in range(n_ship):
                t = round(tonnes * rng.uniform(0.6, 1.1), 2)
                dist = round(km * rng.uniform(0.5, 1.6))
                if site == "S02":
                    freight.append([nid("FR"), site, f"{day}{int(rng.integers(1, 28)):02d}", "road", t, "t",
                                    round(dist / 1.609344), "miles", "invoice"])
                else:
                    freight.append([nid("FR"), site, f"{day}{int(rng.integers(1, 28)):02d}", "road", t, "t",
                                    dist, "km", "invoice"])
            if site == "S01" and m % 2 == 0:
                freight.append([nid("FR"), site, f"{day}12", "rail", round(rng.uniform(40, 60), 1), "t",
                                round(rng.uniform(300, 400)), "km", "invoice"])
            if site == "S03" and m % 6 == 0:
                freight.append([nid("FR"), site, f"{day}05", "sea", round(rng.uniform(20, 30) * 2204.62), "lb",
                                round(rng.uniform(8_000, 11_000)), "km", "estimate"])

        # ---------------- purchased goods & services (Cat 1) ----------------
        # paper: S01 has supplier weights for most months -> activity-based
        paper_t = 1_100 * growth * noise()
        has_qty = m % 5 != 0
        spend.append([nid("SP"), "S01", f"{day}25", "paper_pulp", round(paper_t * 520), "GBP",
                      round(paper_t, 1) if has_qty else None, "t" if has_qty else None, "invoice"])
        spend.append([nid("SP"), "S02", f"{day}25", "paper_pulp", round(260 * growth * noise() * 610), "GBP",
                      None, None, "invoice"])
        film_t = 95 * growth * noise()
        spend.append([nid("SP"), "S03", f"{day}24", "plastics", round(film_t * 1_650), "EUR",
                      round(film_t * 1000) if m % 2 == 0 else None, "kg" if m % 2 == 0 else None, "invoice"])
        for site, amt in (("S01", 38_000), ("S02", 22_000), ("S03", 30_000)):
            cur = "EUR" if site == "S03" else "GBP"
            spend.append([nid("SP"), site, f"{day}26", "inks_chemicals", round(amt * growth * noise()), cur, None, None, "invoice"])
            spend.append([nid("SP"), site, f"{day}27", "services", round(amt * 0.8 * noise()), cur, None, None, "estimate"])

        # ---------------- production & revenue ----------------
        prod.append(["S01", str(p), round(1_450_000 * growth * noise()), "GBP", round(2_000_000 * growth * noise())])
        prod.append(["S02", str(p), round(820_000 * growth * noise()), "GBP", round(1_100_000 * growth * noise())])
        prod.append(["S03", str(p), round(900_000 * growth * noise()), "EUR", round(1_300_000 * growth * noise())])

    # -------- deliberately invalid / messy rows (validation showcase) --------
    fuel += [
        ["FU-90001", "S01", "2024-05-14", "diesel", "mobile", -250, "L", "invoice"],          # negative
        ["FU-90002", "", "2024-06-02", "diesel", "mobile", 300, "L", "invoice"],              # missing site
        ["FU-90003", "S02", "2024-07-09", "diesel", "stationary", 12, "barrels", "invoice"],  # unknown unit
        ["FU-90004", "S03", "2025-02-30", "lpg", "stationary", 400, "L", "invoice"],          # impossible date
        ["FU-90005", "S01", "2025-03-03", "coal_tar", "stationary", 50, "kg", "invoice"],     # unknown fuel
        ["FU-90006", "S02", "2025-04-11", "diesel", "mobile", 90, "gal", "invoice"],          # ambiguous gallon
        ["FU-00003", "S01", "2024-01-20", "diesel", "mobile", 4_000, "L", "invoice"],         # duplicate id
    ]
    fuel.append(["FU-90007", "S02", "2025-08-19", "diesel", "mobile", 75, "US gal", "invoice"])  # valid, US gallons
    elec += [
        ["EL-90001", "S09", "2024-03-01", 1_000, "kWh", "Brightwater Power", "standard", "meter"],  # unknown site
        ["EL-90002", "S01", "2024-03-01", "n/a", "kWh", "Brightwater Power", "standard", "meter"],  # non-numeric
    ]
    travel += [["TR-90001", "S01", "2024-04-04", "teleport", 100, "km", "invoice"],
               ["TR-90002", "S03", "2024-04-05", "rail", 300, "kWh", "invoice"]]               # wrong dimension
    spend += [["SP-90001", "S03", "2025-01-15", "plastics", 12_000, "JPY", None, None, "invoice"]]  # no FX rate

    cols = {
        "fuel": ["record_id", "site_id", "date", "fuel_type", "use", "quantity", "unit", "source"],
        "electricity": ["record_id", "site_id", "date", "quantity", "unit", "supplier", "tariff", "source"],
        "travel": ["record_id", "site_id", "date", "mode", "quantity", "unit", "source"],
        "freight": ["record_id", "site_id", "date", "mode", "mass", "mass_unit", "distance", "distance_unit", "source"],
        "spend": ["record_id", "site_id", "date", "category", "amount", "currency", "quantity", "quantity_unit", "source"],
        "production": ["site_id", "month", "revenue", "currency", "units_produced"],
    }
    rows = {"fuel": fuel, "electricity": elec, "travel": travel, "freight": freight, "spend": spend, "production": prod}
    frames = {}
    for name, data in rows.items():
        df = pd.DataFrame(data, columns=cols[name])
        df.to_csv(out / f"{name}.csv", index=False)
        frames[name] = df
    return frames
