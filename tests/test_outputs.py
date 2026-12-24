import json
import zipfile

import pandas as pd
import pytest

from carbonfp import DATA_DIR
from carbonfp.cli import main
from carbonfp.pipeline import run
from carbonfp.report import _clean
from carbonfp.synthetic import generate


@pytest.fixture(scope="module")
def run_out(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    return run(DATA_DIR, out), out


def test_pngs_written(run_out):
    _, out = run_out
    for name in ("scope_breakdown.png", "monthly_trend.png", "macc.png"):
        p = out / name
        assert p.exists() and p.stat().st_size > 10_000
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_excel_sheets(run_out):
    _, out = run_out
    xl = pd.ExcelFile(out / "carbon_inventory_report.xlsx")
    for s in ("Summary", "YoY_market", "Intensity", "MACC", "ValidationErrors", "LineItems", "EmissionFactors"):
        assert s in xl.sheet_names
    assert len(pd.read_excel(xl, "ValidationErrors")) == 12


def test_json_payload(run_out):
    _, out = run_out
    d = json.loads((out / "carbon_inventory.json").read_text())
    assert d["records_rejected"] == 12
    assert "Illustrative" in d["disclaimer"]
    t = d["totals_tco2e"]["2025 market"]
    assert t["Total"] == pytest.approx(t["Scope 1"] + t["Scope 2"] + t["Scope 3"], rel=1e-6)
    assert len(d["macc"]) == 6


def test_validation_csv(run_out):
    _, out = run_out
    e = pd.read_csv(out / "validation_errors.csv")
    assert list(e.columns) == ["file", "row", "record_id", "field", "error"]


def test_clean_json_nan():
    assert _clean({"a": float("nan"), 1: [pd.Timestamp("2024-01-02")]}) == {"a": None, "1": ["2024-01-02"]}


def test_generator_is_deterministic(tmp_path):
    a = generate(tmp_path / "a", seed=7)
    b = generate(tmp_path / "b", seed=7)
    c = generate(tmp_path / "c", seed=8)
    pd.testing.assert_frame_equal(a["fuel"], b["fuel"])
    assert not a["travel"].equals(c["travel"])


def test_committed_data_matches_seed_42(tmp_path):
    generate(tmp_path, seed=42)
    for name in ("fuel", "electricity", "spend"):
        assert (tmp_path / f"{name}.csv").read_text() == (DATA_DIR / "raw" / f"{name}.csv").read_text()


def test_cli_validate(capsys):
    assert main(["validate"]) == 0
    assert "12 validation errors" in capsys.readouterr().out


def test_cli_run(tmp_path, capsys):
    assert main(["run", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "2025 market" in out and "Combined scenario" in out
    assert (tmp_path / "macc.png").exists()
