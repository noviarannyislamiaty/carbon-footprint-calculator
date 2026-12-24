import pytest
from fastapi.testclient import TestClient

from carbonfp.api import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_factors_endpoint():
    d = client.get("/factors").json()
    assert d["illustrative"] is True and d["version"] == "v1.0" and len(d["factors"]) > 20


def test_calculate_hand_calc():
    body = {"fuel": [{"record_id": "a", "site_id": "S01", "date": "2024-02-01", "fuel_type": "diesel",
                      "use": "stationary", "quantity": 1000, "unit": "L", "source": "invoice"}],
            "electricity": [{"record_id": "b", "site_id": "S03", "date": "2024-02-01", "quantity": 10,
                             "unit": "MWh", "supplier": "", "tariff": "standard", "source": "meter"}]}
    m = client.post("/calculate", json=body).json()
    assert m["by_scope"]["Scope 1"] == pytest.approx(2.66)
    assert m["by_scope"]["Scope 2"] == pytest.approx(4.8)   # residual mix 0.48
    loc = client.post("/calculate", json={**body, "basis": "location"}).json()
    assert loc["by_scope"]["Scope 2"] == pytest.approx(4.2)
    assert loc["total_tco2e"] == pytest.approx(6.86)


def test_calculate_reports_errors():
    body = {"fuel": [{"record_id": "a", "site_id": "S01", "date": "2024-02-01", "fuel_type": "diesel",
                      "use": "stationary", "quantity": -1, "unit": "L", "source": "invoice"}]}
    d = client.post("/calculate", json=body).json()
    assert d["total_tco2e"] == 0 and d["errors"][0]["field"] == "quantity"


def test_calculate_empty_422():
    assert client.post("/calculate", json={}).status_code == 422


def test_calculate_bad_basis_422():
    assert client.post("/calculate", json={"fuel": [{}], "basis": "hybrid"}).status_code == 422


def test_scenarios_default():
    d = client.post("/scenarios", json={}).json()
    assert len(d["macc"]) == 6 and d["combined"]["reduction_tco2e"] > 0


def test_scenarios_custom_lever():
    d = client.post("/scenarios", json={"year": 2024, "levers": [
        {"kind": "renewable_electricity", "share": 0.5, "params": {"premium_per_mwh": 0}}]}).json()
    assert d["macc"][0]["annual_cost_gbp"] == 0
    assert d["combined"]["reduction_tco2e"] == pytest.approx(d["macc"][0]["abatement_tco2e"])


def test_scenarios_validation():
    assert client.post("/scenarios", json={"levers": [{"kind": "renewable_electricity", "share": 2}]}).status_code == 422
    assert client.post("/scenarios", json={"year": 2019}).status_code == 422
