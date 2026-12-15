"""Lab 2 tests: uetshop_sdk UetShopClient & APIError."""

from unittest.mock import MagicMock
import pytest

from uetshop_sdk import APIError, UetShopClient


def _mock_response(status_code: int, payload: dict | None = None, text: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    resp.text = text
    if payload is not None:
        resp.json.return_value = payload
    else:
        resp.json.side_effect = ValueError("No JSON")
    return resp


def test_invalid_api_key():
    with pytest.raises(ValueError, match="sk_test_"):
        UetShopClient(api_key="invalid_key")


def test_pricing_success():
    client = UetShopClient(api_key="sk_test_123")
    client.session.request = MagicMock(
        return_value=_mock_response(200, {"v": "2026-08-31", "tiers": {}})
    )
    data = client.pricing()
    assert data["v"] == "2026-08-31"
    client.session.request.assert_called_once_with(
        "GET", "http://localhost:5000/api/v1/pricing", timeout=10
    )


def test_retry_on_429_and_5xx_then_success(monkeypatch):
    sleeps = []
    monkeypatch.setattr("uetshop_sdk.client.time.sleep", sleeps.append)

    client = UetShopClient(api_key="sk_live_abc", retries=3)
    client.session.request = MagicMock(
        side_effect=[
            _mock_response(429, {"error": {"code": "rate_limit"}}),
            _mock_response(503, {"error": {"code": "unavailable"}}),
            _mock_response(200, {"cid": "c1", "calls": 5, "cost_usd": 0.0}),
        ]
    )

    data = client.usage("c1", tier="free")
    assert data["cid"] == "c1"
    assert client.session.request.call_count == 3
    assert sleeps == [1, 2]


def test_no_retry_on_4xx():
    client = UetShopClient(api_key="sk_test_123", retries=3)
    client.session.request = MagicMock(
        return_value=_mock_response(
            400, {"error": {"code": "invalid_tier", "message": "Unknown tier"}}
        )
    )

    with pytest.raises(APIError) as exc_info:
        client.usage("c1", tier="bad")

    assert exc_info.value.code == "invalid_tier"
    assert exc_info.value.status == 400
    assert client.session.request.call_count == 1


def test_max_retries_exhausted(monkeypatch):
    monkeypatch.setattr("uetshop_sdk.client.time.sleep", lambda _: None)

    client = UetShopClient(api_key="sk_test_123", retries=2)
    client.session.request = MagicMock(return_value=_mock_response(500, text="err"))

    with pytest.raises(APIError) as exc_info:
        client.pricing()

    assert exc_info.value.code == "max_retries"
    assert client.session.request.call_count == 2
