"""Breakdowns, intensity metrics, YoY, data quality and hotspot analysis."""
from __future__ import annotations

import pandas as pd

from .engine import view

SCOPES = ["Scope 1", "Scope 2", "Scope 3"]


def by_scope(lines: pd.DataFrame, basis: str = "market", year: int | None = None) -> pd.Series:
    v = view(lines, basis)
    if year is not None:
        v = v[v.year == year]
    return v.groupby("scope")["tco2e"].sum().reindex(SCOPES, fill_value=0.0)


def by_category(lines: pd.DataFrame, basis: str = "market", year: int | None = None) -> pd.Series:
    v = view(lines, basis)
    if year is not None:
        v = v[v.year == year]
    return v.groupby("category_label")["tco2e"].sum().sort_values(ascending=False)


def by_site(lines: pd.DataFrame, basis: str = "market", year: int | None = None) -> pd.DataFrame:
    v = view(lines, basis)
    if year is not None:
        v = v[v.year == year]
    t = v.pivot_table(index="site_id", columns="scope", values="tco2e", aggfunc="sum", fill_value=0.0)
    t = t.reindex(columns=SCOPES, fill_value=0.0)
    t["Total"] = t.sum(axis=1)
    return t


def by_month(lines: pd.DataFrame, basis: str = "market") -> pd.DataFrame:
    v = view(lines, basis)
    t = v.pivot_table(index="month", columns="scope", values="tco2e", aggfunc="sum", fill_value=0.0)
    t = t.reindex(columns=SCOPES, fill_value=0.0).sort_index()
    t["Total"] = t.sum(axis=1)
    return t


def intensity(lines: pd.DataFrame, production: pd.DataFrame, basis: str = "market") -> pd.DataFrame:
    """Per year: tCO2e per GBP 1m revenue and kgCO2e per 1,000 units produced."""
    v = view(lines, basis)
    em = v.groupby("year")["tco2e"].sum()
    p = production.groupby("year")[["revenue_gbp", "units_produced"]].sum()
    out = pd.DataFrame({"tco2e": em}).join(p, how="inner")
    out["tco2e_per_gbp_m_revenue"] = out["tco2e"] / (out["revenue_gbp"] / 1e6)
    out["kgco2e_per_1000_units"] = out["tco2e"] * 1000 / (out["units_produced"] / 1000)
    return out


def yoy(lines: pd.DataFrame, basis: str = "market", base_year: int = 2024, comp_year: int = 2025) -> pd.DataFrame:
    a = by_scope(lines, basis, base_year)
    b = by_scope(lines, basis, comp_year)
    df = pd.DataFrame({base_year: a, comp_year: b})
    df.loc["Total"] = df.sum()
    df["change_t"] = df[comp_year] - df[base_year]
    df["change_pct"] = df["change_t"] / df[base_year].where(df[base_year] != 0) * 100
    return df


def data_quality(lines: pd.DataFrame, basis: str = "market", year: int | None = None) -> dict:
    """Emission-weighted data-quality score (0-100) overall and per category."""
    v = view(lines, basis)
    if year is not None:
        v = v[v.year == year]

    def wavg(g):
        w = g["kgco2e"].sum()
        return float((g["dq_score"] * g["kgco2e"]).sum() / w) if w > 0 else float("nan")

    per_cat = {k: round(wavg(g), 2) for k, g in v.groupby("category_label")}
    spend_share = float(v.loc[v.method == "spend", "kgco2e"].sum() / v["kgco2e"].sum()) if len(v) else 0.0
    return {"overall": round(wavg(v), 2), "by_category": per_cat,
            "spend_based_share_pct": round(spend_share * 100, 2), "n_lines": int(len(v))}


def hotspots(lines: pd.DataFrame, basis: str = "market", year: int | None = None, threshold: float = 0.8) -> pd.DataFrame:
    """Pareto table of (site, category, activity) sources; ``in_hotspot`` marks the top ``threshold`` share."""
    v = view(lines, basis)
    if year is not None:
        v = v[v.year == year]
    g = (v.groupby(["site_id", "category_label", "activity"])["tco2e"].sum()
         .sort_values(ascending=False).reset_index())
    total = g["tco2e"].sum()
    g["share_pct"] = g["tco2e"] / total * 100
    g["cum_share_pct"] = g["share_pct"].cumsum()
    prev = g["cum_share_pct"].shift(1, fill_value=0.0)
    g["in_hotspot"] = prev < threshold * 100
    return g
