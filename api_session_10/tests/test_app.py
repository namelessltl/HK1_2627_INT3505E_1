import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_healthz_returns_ok(client):
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == {"status": "ok"}


def test_index_describes_service(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.get_json() == {
        "service": "api-session-10",
        "healthcheck": "/healthz",
    }


def test_healthz_rejects_post(client):
    response = client.post("/healthz")

    assert response.status_code == 405
