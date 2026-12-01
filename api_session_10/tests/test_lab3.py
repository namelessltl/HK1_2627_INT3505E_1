import pytest
from prometheus_client.parser import text_string_to_metric_families

from lab3.app import create_app


def metric_samples(client, name):
    response = client.get("/metrics")
    assert response.status_code == 200
    return [
        sample
        for family in text_string_to_metric_families(response.get_data(as_text=True))
        for sample in family.samples
        if sample.name == name
    ]


@pytest.fixture
def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_orders_returns_201_and_records_red_metrics(client):
    response = client.post("/orders", json={"item": "book"})

    assert response.status_code == 201
    assert response.get_json() == {"id": 42}
    counters = metric_samples(client, "flask_http_request_total")
    assert any(
        sample.labels["method"] == "POST"
        and sample.labels["status"] == "201"
        and sample.value == 1
        for sample in counters
    )
    buckets = metric_samples(client, "flask_http_request_duration_seconds_bucket")
    assert buckets
    assert all("endpoint" in sample.labels for sample in buckets)
    assert all(not sample.labels["endpoint"].startswith("/") for sample in buckets)
    assert any(sample.labels["le"] == "+Inf" and sample.value == 1 for sample in buckets)


def test_health_is_excluded_from_red_metrics(client):
    before = {
        name: sum(sample.value for sample in metric_samples(client, name))
        for name in ("flask_http_request_total", "flask_http_request_duration_seconds_count")
    }

    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_data(as_text=True).strip() == "ok"
    for name, count in before.items():
        assert sum(sample.value for sample in metric_samples(client, name)) == count


def test_error_demo_records_503(client):
    response = client.get("/demo/error")

    assert response.status_code == 503
    assert response.get_json() == {"err": "simulated failure"}
    assert any(
        sample.labels["status"] == "503" and sample.value == 1
        for sample in metric_samples(client, "flask_http_request_total")
    )


def test_slow_demo_uses_expected_delay(client, monkeypatch):
    delays = []
    monkeypatch.setattr("lab3.app.time.sleep", delays.append)

    response = client.get("/demo/slow")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    assert delays == [1.2]


def test_app_instances_have_independent_metric_registries(client):
    client.post("/orders")
    second_client = create_app().test_client()

    assert sum(
        sample.value for sample in metric_samples(client, "flask_http_request_total")
    ) == 1
    assert sum(
        sample.value for sample in metric_samples(second_client, "flask_http_request_total")
    ) == 0
