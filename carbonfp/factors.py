"""Versioned emission-factor library loaded from CSV.

All factors shipped in data/emission_factors_v1.csv are ILLUSTRATIVE.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = [
    "factor_id", "version", "category", "activity", "unit", "kgco2e_per_unit",
    "region", "valid_from", "valid_to", "source", "notes",
]


class FactorError(LookupError):
    pass


@dataclass(frozen=True)
class Factor:
    factor_id: str
    version: str
    category: str
    activity: str
    unit: str
    value: float
    region: str
    source: str


class FactorLibrary:
    def __init__(self, df: pd.DataFrame):
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise FactorError(f"factor file missing columns: {missing}")
        df = df.copy()
        df["valid_from"] = pd.to_datetime(df["valid_from"])
        df["valid_to"] = pd.to_datetime(df["valid_to"])
        df["region"] = df["region"].fillna("ALL")
        if df["factor_id"].duplicated().any():
            raise FactorError("duplicate factor_id in factor file")
        if (df["kgco2e_per_unit"] < 0).any():
            raise FactorError("negative emission factor")
        if (df["valid_to"] < df["valid_from"]).any():
            raise FactorError("valid_to before valid_from")
        self._check_overlaps(df)
        versions = df["version"].unique()
        self.version = versions[0] if len(versions) == 1 else ",".join(sorted(map(str, versions)))
        self.df = df

    @staticmethod
    def _check_overlaps(df: pd.DataFrame) -> None:
        for key, g in df.groupby(["category", "activity", "region"]):
            g = g.sort_values("valid_from")
            prev_to = None
            for r in g.itertuples():
                if prev_to is not None and r.valid_from <= prev_to:
                    raise FactorError(f"overlapping validity for {key}")
                prev_to = r.valid_to

    @classmethod
    def from_csv(cls, path: str | Path) -> "FactorLibrary":
        return cls(pd.read_csv(path))

    def has(self, category: str, activity: str) -> bool:
        d = self.df
        return bool(((d.category == category) & (d.activity == activity)).any())

    def lookup(self, category: str, activity: str, date, region: str | None = None) -> Factor:
        d = self.df
        ts = pd.Timestamp(date)
        m = (d.category == category) & (d.activity == activity) & (d.valid_from <= ts) & (d.valid_to >= ts)
        cand = d[m]
        if region is not None and (cand.region == region).any():
            cand = cand[cand.region == region]
        else:
            cand = cand[cand.region == "ALL"]
        if len(cand) == 0:
            raise FactorError(f"no factor for {category}/{activity} region={region} on {ts.date()}")
        r = cand.iloc[0]
        return Factor(r.factor_id, str(r.version), r.category, r.activity, r.unit,
                      float(r.kgco2e_per_unit), r.region, r.source)

    def to_records(self) -> list[dict]:
        out = self.df.copy()
        out["valid_from"] = out["valid_from"].dt.strftime("%Y-%m-%d")
        out["valid_to"] = out["valid_to"].dt.strftime("%Y-%m-%d")
        return out.to_dict(orient="records")
