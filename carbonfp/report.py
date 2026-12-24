"""Excel / JSON / PNG outputs."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# Validated default categorical slots (blue, orange, aqua) on a white surface
SCOPE_COLORS = {"Scope 1": "#257de0", "Scope 2": "#f47230", "Scope 3": "#00b894"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
DISCLAIMER = "Illustrative emission factors - not official, not assured. Synthetic data for a fictional client."


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def chart_scope_breakdown(scope_by_year: pd.DataFrame, path: Path) -> Path:
    """Stacked horizontal bars: one bar per (year, Scope 2 basis)."""
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    labels = list(scope_by_year.index)
    left = np.zeros(len(labels))
    for scope in ["Scope 1", "Scope 2", "Scope 3"]:
        vals = scope_by_year[scope].to_numpy()
        ax.barh(labels, vals, left=left, color=SCOPE_COLORS[scope], label=scope, height=0.55,
                edgecolor="white", linewidth=2)
        for i, (lft, v) in enumerate(zip(left, vals)):
            if v / scope_by_year.sum(axis=1).max() > 0.07:
                ax.text(lft + v / 2, i, f"{v:,.0f}", ha="center", va="center", color="white", fontsize=8)
        left += vals
    for i, tot in enumerate(left):
        ax.text(tot * 1.01, i, f"{tot:,.0f} t", va="center", color=INK, fontsize=9)
    _style(ax)
    ax.yaxis.grid(False)
    ax.xaxis.grid(True, color=GRID)
    ax.invert_yaxis()
    ax.set_xlabel("tCO2e", color=INK2)
    ax.set_xlim(0, left.max() * 1.15)
    ax.set_title("Fernhollow Packaging - GHG inventory by scope", loc="left", color=INK, fontsize=12)
    ax.legend(ncol=3, frameon=False, loc="lower right", bbox_to_anchor=(1, 1.0), fontsize=9)
    fig.text(0.01, 0.01, DISCLAIMER, fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_monthly_trend(monthly: pd.DataFrame, path: Path, basis: str) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=150)
    x = np.arange(len(monthly))
    for scope in ["Scope 1", "Scope 2", "Scope 3"]:
        ax.plot(x, monthly[scope], color=SCOPE_COLORS[scope], linewidth=2, label=scope)
        ax.text(x[-1] + 0.4, monthly[scope].iloc[-1], scope, color=INK2, fontsize=8, va="center")
    ax.set_xticks(x[::3])
    ax.set_xticklabels(monthly.index[::3], rotation=0, fontsize=8)
    ax.set_xlim(-0.5, len(x) + 2)
    ax.set_ylim(0, None)
    _style(ax)
    ax.set_ylabel("tCO2e per month", color=INK2)
    ax.set_title(f"Monthly emissions by scope ({basis}-based Scope 2)", loc="left", color=INK, fontsize=12)
    ax.legend(ncol=3, frameon=False, loc="lower right", bbox_to_anchor=(1, 1.0), fontsize=9)
    fig.text(0.01, 0.01, DISCLAIMER, fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_macc(m: pd.DataFrame, path: Path) -> Path:
    """Variable-width bars: width = abatement (t), height = GBP per tCO2e."""
    m = m.dropna(subset=["cost_per_tco2e"])
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    x0 = 0.0
    for i, r in enumerate(m.itertuples()):
        color = "#00b894" if r.cost_per_tco2e < 0 else "#257de0"
        ax.bar(x0, r.cost_per_tco2e, width=r.abatement_tco2e, align="edge", color=color,
               edgecolor="white", linewidth=2)
        y = r.cost_per_tco2e
        ax.annotate(f"{i + 1}", (x0 + r.abatement_tco2e / 2, y), xytext=(0, 4 if y >= 0 else -12),
                    textcoords="offset points", ha="center", fontsize=9, color=INK)
        x0 += r.abatement_tco2e
    ax.axhline(0, color=INK2, linewidth=0.8)
    _style(ax)
    ax.set_xlabel("Cumulative abatement potential (tCO2e / year, levers evaluated individually)", color=INK2)
    ax.set_ylabel("Annualised cost (GBP per tCO2e)", color=INK2)
    ax.set_title("Marginal abatement cost curve - illustrative cost assumptions", loc="left", color=INK, fontsize=12)
    legend = "\n".join(f"{i + 1}. {r.lever}  ({r.cost_per_tco2e:,.0f} GBP/t, {r.abatement_tco2e:,.0f} t)"
                       for i, r in enumerate(m.itertuples()))
    ax.text(0.01, 0.98, legend, transform=ax.transAxes, va="top", fontsize=7.5, color=INK,
            bbox=dict(facecolor="white", edgecolor=GRID))
    fig.text(0.01, 0.01, "Green = net saving, blue = net cost. " + DISCLAIMER, fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)
    return path


def write_excel(path: Path, sheets: dict[str, pd.DataFrame]) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets.items():
            out = df.copy()
            for c in out.columns:
                if pd.api.types.is_datetime64_any_dtype(out[c]):
                    out[c] = out[c].dt.strftime("%Y-%m-%d")
            out.to_excel(xw, sheet_name=name[:31], index=not isinstance(out.index, pd.RangeIndex))
        for ws in xw.book.worksheets:
            for col in ws.columns:
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
            ws.freeze_panes = "B2"
    return path


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if np.isnan(o) else round(float(o), 4)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, pd.Timestamp):
        return o.strftime("%Y-%m-%d")
    return o


def write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(_clean(payload), indent=2))
    return path
