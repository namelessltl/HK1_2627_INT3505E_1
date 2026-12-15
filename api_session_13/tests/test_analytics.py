"""Lab 3 tests: Flask analytics middleware & /api/v1/admin/metrics."""

from analytics import ApiEvent


def test_analytics_records_calls_and_mau(client):
    assert client.get("/api/v1/pricing", headers={"X-Customer-Id": "cust_a"}).status_code == 200
    assert client.get("/api/v1/pricing", headers={"X-Customer-Id": "cust_a"}).status_code == 200
    assert client.get("/api/v1/pricing", headers={"X-Customer-Id": "cust_b"}).status_code == 200

    metrics_res = client.get("/api/v1/admin/metrics")
    assert metrics_res.status_code == 200
    assert metrics_res.get_json() == {"today_calls": 3, "api_mau_30d": 2}


def test_analytics_skips_admin_and_records_latency(app_instance):
    client = app_instance.test_client()
    client.get("/api/v1/pricing", headers={"X-Customer-Id": "cust_x"})
    client.get("/api/v1/admin/metrics")
    client.get("/api/v1/admin/metrics")

    session_factory = app_instance.config["SESSION_FACTORY"]
    with session_factory() as session:
        events = session.query(ApiEvent).all()

    assert len(events) == 1
    assert events[0].customer_id == "cust_x"
    assert events[0].status == 200
    assert events[0].latency_ms >= 0.0
