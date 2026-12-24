"""Regenerate the seeded synthetic activity data in data/raw/.

Usage: python3 data/generate_data.py [--seed 42]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from carbonfp.synthetic import generate  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(ROOT / "data" / "raw"))
    a = ap.parse_args()
    frames = generate(a.out, a.seed)
    for k, v in frames.items():
        print(f"{k:12s} {len(v):5d} rows")
