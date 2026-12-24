"""Command-line interface.

    python3 -m carbonfp generate            # regenerate synthetic data
    python3 -m carbonfp validate            # print validation error report
    python3 -m carbonfp run --out outputs   # full inventory + reports + charts
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import DATA_DIR, DEFAULT_FACTORS


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="carbonfp", description="SME carbon footprint calculator (Scope 1-3)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="regenerate seeded synthetic data")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--data", default=str(DATA_DIR))
    v = sub.add_parser("validate", help="validate raw data and print error report")
    v.add_argument("--data", default=str(DATA_DIR))
    r = sub.add_parser("run", help="compute inventory and write reports")
    r.add_argument("--data", default=str(DATA_DIR))
    r.add_argument("--out", default="outputs")
    r.add_argument("--factors", default=str(DEFAULT_FACTORS))
    r.add_argument("--year", type=int, default=2025, help="year for hotspots/scenarios")
    a = ap.parse_args(argv)

    if a.cmd == "generate":
        from .synthetic import generate
        frames = generate(Path(a.data) / "raw", a.seed)
        for k, df in frames.items():
            print(f"{k:12s} {len(df):5d} rows")
        return 0
    if a.cmd == "validate":
        from .ingest import load_and_validate, read_raw
        from .pipeline import load_context
        ctx, _ = load_context(Path(a.data))
        clean, errors = load_and_validate(read_raw(Path(a.data) / "raw"), ctx)
        for k, df in clean.items():
            print(f"valid {k:12s} {len(df):5d}")
        print(f"\n{len(errors)} validation errors")
        if len(errors):
            print(errors.to_string(index=False))
        return 0
    from .pipeline import run
    out = run(Path(a.data), Path(a.out), Path(a.factors), a.year)
    for k, (basis_tot) in out["summary"]["totals"].items():
        print(f"{k:16s} S1 {basis_tot['Scope 1']:9,.1f}  S2 {basis_tot['Scope 2']:9,.1f}  "
              f"S3 {basis_tot['Scope 3']:9,.1f}  Total {basis_tot['Total']:10,.1f} tCO2e")
    c = out["summary"]["combined"]
    print(f"Combined scenario ({a.year}): -{c['reduction_tco2e']:,.1f} t ({c['reduction_pct']:.1f}%), "
          f"net annual cost GBP {c['annual_cost_gbp']:,.0f}")
    for k, p in out["files"].items():
        print(f"wrote {p}")
    return 0
