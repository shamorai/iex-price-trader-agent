"""Contract tests for the IEX Trader Agent FastAPI service."""

from fastapi.testclient import TestClient
from src.api.main import app


def test_health_and_metrics():
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert r.json()["model_loaded"] is True

        m = client.get("/metrics")
        assert m.status_code == 200
        assert "test_metrics" in m.json()


def test_trade_simulate_enforces_volume_cap():
    with TestClient(app) as client:
        payload = {
            "timestamp": "2026-12-27 19:00",
            "block": 77,
            "p10_inr_mwh": 4200,
            "p50_inr_mwh": 4850,
            "p90_inr_mwh": 6300,
            "reference_price_inr_mwh": 4300,
            "requested_volume_mwh": 65,
        }
        r = client.post("/trade/simulate", json=payload)
        assert r.status_code == 200
        data = r.json()
        assert data["final_action"] == "SELL"
        assert data["approved_volume_mwh"] == 50.0
        assert data["risk_passed"] is False
        assert any("VOLUME_CAPPED" in f for f in data["risk_flags"])