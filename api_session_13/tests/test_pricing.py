"""Lab 1 tests: /api/v1/pricing and /api/v1/usage/<cid>."""


def test_pricing_200(client):
    res = client.get("/api/v1/pricing")
    assert res.status_code == 200
    data = res.get_json()
    assert data["v"] == "2026-08-31"
    assert set(data["tiers"].keys()) == {"free", "pro", "ent"}


def test_version_match(client):
    res = client.get("/api/v1/pricing")
    assert res.headers["X-Pricing-Version"] == "2026-08-31"
    assert res.headers["Cache-Control"] == "public, max-age=60"


def test_free_zero(client):
    res = client.get("/api/v1/usage/c1?tier=free")
    assert res.status_code == 200
    assert res.get_json()["cost_usd"] == 0.0
    assert res.headers["Cache-Control"] == "no-store"


def test_invalid_tier_400(client):
    res = client.get("/api/v1/usage/c1?tier=enterprise_plus")
    assert res.status_code == 400
    assert res.get_json()["error"]["code"] == "invalid_tier"
