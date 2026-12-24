"""SME carbon footprint calculator (GHG Protocol-style, Scope 1-3).

Emission factors shipped with this package are ILLUSTRATIVE ONLY.
Replace them with your jurisdiction's official factors before reporting.
"""
from pathlib import Path

__version__ = "1.0.0"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_FACTORS = DATA_DIR / "emission_factors_v1.csv"
