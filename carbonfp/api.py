"""FastAPI service.

    uvicorn carbonfp.api:app --reload
"""
from __future__ import annotations

from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import DATA_DIR, DEFAULT_FACTORS, __version__, analysis, scenarios
from .factors import FactorLibrary
from .ingest import read_raw
from .pipeline import compute

app = FastAPI(title="SME Carbon Footprint Calculator", version=__version__,
              description="GHG Protocol-style Scope 1-3 inventory. Emission factors are ILLUSTRATIVE.")


class ActivityPayload(BaseModel):
    fuel: list[dict] = Field(default_factory=list)
    electricity: list[dict] = Field(default_factory=list)
    travel: list[dict] = Field(default_factory=list)
    freight: list[dict] = Field(default_factory=list)
    spend: list[dict] = Field(default_factory=list)
    basis: Literal["location", "market"] = "market"


class LeverIn(BaseModel):
    name: str | None = None
    kind: Literal["efficiency", "renewable_electricity", "fleet_electrification", "heat_pump",
                  "modal_shift", "supplier_engagement"]
    share: float = Field(ge=0, le=1)
    capex_gbp: float = Field(default=0.0, ge=0)
    lifetime_years: int = Field(default=10, gt=0)
    params: dict = Field(default_factory=dict)


class ScenarioPayload(BaseModel):
    year: int = 2025
    discount_rate: float = Field(default=0.08, ge=0, le=0.5)
    levers: list[LeverIn] | None = None


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@app.get("/factors")
def factors():
    lib = FactorLibrary.from_csv(DEFAULT_FACTORS)
    return {"version": lib.version, "illustrative": True, "factors": lib.to_records()}


@app.post("/calculate")
def calculate(payload: ActivityPayload):
    raw = {k: pd.DataFrame(getattr(payload, k)) for k in ("fuel", "electricity", "travel", "freight", "spend")
           if getattr(payload, k)}
    if not raw:
        raise HTTPException(status_code=422, detail="no activity records supplied")
    res = compute(raw)
    lines = res["lines"]
    if len(lines) == 0:
        return {"total_tco2e": 0.0, "by_scope": {s: 0.0 for s in analysis.SCOPES},
                "errors": res["errors"].to_dict(orient="records"), "lines": 0}
    s = analysis.by_scope(lines, payload.basis)
    return {"basis": payload.basis, "total_tco2e": round(float(s.sum()), 6),
            "by_scope": {k: round(float(v), 6) for k, v in s.items()},
            "by_category": {k: round(float(v), 6) for k, v in analysis.by_category(lines, payload.basis).items()},
            "errors": res["errors"].to_dict(orient="records"), "lines": int(len(analysis.view(lines, payload.basis)))}


_demo_cache: dict = {}


def _demo_lines():
    if "lines" not in _demo_cache:
        _demo_cache["lines"] = compute(read_raw(DATA_DIR / "raw"))["lines"]
    return _demo_cache["lines"]


@app.post("/scenarios")
def scenario(payload: ScenarioPayload):
    lines = _demo_lines()
    if payload.year not in set(lines["year"]):
        raise HTTPException(status_code=422, detail=f"no data for year {payload.year}")
    base = scenarios.drivers_from_lines(lines, payload.year)
    levers = ([scenarios.lever_from_dict(l.model_dump()) for l in payload.levers]
              if payload.levers else scenarios.DEFAULT_LEVERS)
    m = scenarios.macc(base, levers, payload.discount_rate)
    c = scenarios.combined(base, levers, payload.discount_rate)
    return {"baseline_tco2e": c["baseline_tco2e"], "macc": m.fillna(0).to_dict(orient="records"),
            "combined": {k: v for k, v in c.items() if k != "end_drivers"}}
