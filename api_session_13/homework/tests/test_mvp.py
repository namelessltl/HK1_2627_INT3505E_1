"""Pytest suite for UetShop Orders MVP (10 test cases)."""

import sys
from pathlib import Path
import pytest

HW_DIR = Path(__file__).resolve().parent.parent
if str(HW_DIR) not in sys.path:
    sys.path.insert(0, str(HW_DIR))

from app import create_app

DEMO_HEADERS = {"X-API-Key": "sk_test_uetshop_001"}
PRO_HEADERS = {"X-API-Key": "sk_live_uetshop_pro"}


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_mvp.db"
    flask_app = create_app(db_url=f"sqlite:///{db_file}", rate_limit="50 per minute")
    flask_app.config["TESTING"] = True
    return flask_app.test_client()


@pytest.fixture()
def limited_client(tmp_path):
    db_file = tmp_path / "test_limit.db"
    flask_app = create_app(db_url=f"sqlite:///{db_file}", rate_limit="3 per minute")
    flask_app.config["TESTING"] = True
    return flask_app.test_client()


def test_auth_missing_key_401(client):
    res = client.get("/api/v1/orders")
    assert res.status_code == 401
    assert res.get_json()["error"]["code"] == "unauthorized"


def test_auth_invalid_key_401(client):
    res = client.get("/api/v1/orders", headers={"X-API-Key": "sk_fake_999"})
    assert res.status_code == 401
    assert res.get_json()["error"]["code"] == "unauthorized"


def test_create_order_success_201(client):
    payload = {
        "customer_name": "Nguyen Van A",
        "currency": "USD",
        "items": [
            {"sku": "KB-01", "qty": 2, "unit_price": 45.5},
            {"sku": "MS-02", "qty": 1, "unit_price": 20.0},
        ],
    }
    res = client.post("/api/v1/orders", json=payload, headers=DEMO_HEADERS)
    assert res.status_code == 201
    assert "X-RateLimit-Remaining" in res.headers
    data = res.get_json()
    assert data["id"].startswith("ord_")
    assert data["total_amount"] == 111.0
    assert data["status"] == "confirmed"


def test_create_order_validation_error_400(client):
    res = client.post(
        "/api/v1/orders",
        json={"customer_name": "B", "items": [{"sku": "X", "qty": 0, "unit_price": 10}]},
        headers=DEMO_HEADERS,
    )
    assert res.status_code == 400
    assert res.get_json()["error"]["code"] == "invalid_item"


def test_list_orders_success_200(client):
    for name in ("Alice", "Bob"):
        client.post(
            "/api/v1/orders",
            json={"customer_name": name, "items": [{"sku": "A1", "qty": 1, "unit_price": 10}]},
            headers=DEMO_HEADERS,
        )
    res = client.get("/api/v1/orders", headers=DEMO_HEADERS)
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 2
    assert len(data["items"]) == 2


def test_get_order_by_id_success_200(client):
    created = client.post(
        "/api/v1/orders",
        json={"customer_name": "Cuong", "items": [{"sku": "S1", "qty": 3, "unit_price": 5}]},
        headers=DEMO_HEADERS,
    ).get_json()
    res = client.get(f"/api/v1/orders/{created['id']}", headers=DEMO_HEADERS)
    assert res.status_code == 200
    assert res.get_json()["customer_name"] == "Cuong"
    assert res.get_json()["total_amount"] == 15.0


def test_get_order_not_found_404(client):
    res = client.get("/api/v1/orders/ord_not_exist", headers=DEMO_HEADERS)
    assert res.status_code == 404
    assert res.get_json()["error"]["code"] == "order_not_found"


def test_tenant_isolation_404(client):
    created = client.post(
        "/api/v1/orders",
        json={"customer_name": "Demo", "items": [{"sku": "S1", "qty": 1, "unit_price": 9}]},
        headers=DEMO_HEADERS,
    ).get_json()
    res = client.get(f"/api/v1/orders/{created['id']}", headers=PRO_HEADERS)
    assert res.status_code == 404


def test_rate_limit_hit_429(limited_client):
    for expected_remaining in ("2", "1", "0"):
        res = limited_client.get("/api/v1/orders", headers=DEMO_HEADERS)
        assert res.status_code == 200
        assert res.headers["X-RateLimit-Remaining"] == expected_remaining

    blocked = limited_client.get("/api/v1/orders", headers=DEMO_HEADERS)
    assert blocked.status_code == 429
    assert blocked.get_json()["error"]["code"] == "rate_limit_exceeded"


def test_admin_metrics_records_analytics(client):
    client.get("/api/v1/orders", headers=DEMO_HEADERS)
    client.get("/api/v1/orders", headers=PRO_HEADERS)
    client.get("/api/v1/orders/ord_missing", headers=DEMO_HEADERS)

    metrics = client.get("/api/v1/admin/metrics", headers=DEMO_HEADERS)
    assert metrics.status_code == 200
    data = metrics.get_json()
    assert data["today_calls"] == 3
    assert data["api_mau_30d"] == 2
    assert data["avg_latency_ms"] >= 0.0
    assert data["error_rate_pct"] > 0.0
