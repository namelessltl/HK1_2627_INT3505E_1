import jwt
import pytest

from app_secure import create_app


TEST_SECRET = "test-secret-" * 4
FUTURE_EXP = 4102444800
HTTPS_URL = "https://localhost"


def make_token(claims=None, *, secret=TEST_SECRET, algorithm="HS256"):
    if claims is None:
        claims = {"sub": "alice", "exp": FUTURE_EXP}
    return jwt.encode(claims, secret, algorithm=algorithm)


def post_item(client, token, **kwargs):
    kwargs.setdefault("json", {"name": "book"})
    return client.post(
        "/items",
        base_url=HTTPS_URL,
        headers={"Authorization": f"Bearer {token}"},
        **kwargs,
    )


@pytest.fixture
def app_config():
    return {
        "TESTING": True,
        "JWT_SECRET": TEST_SECRET,
        "DATABASE_URL": "sqlite:///lab2.db",
        "RATELIMIT_STORAGE_URI": "memory://",
    }


@pytest.fixture
def client(app_config):
    return create_app(app_config).test_client()


@pytest.mark.parametrize("key", ["JWT_SECRET", "DATABASE_URL"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_required_configuration_fails_closed(app_config, monkeypatch, key, value):
    monkeypatch.delenv(key, raising=False)
    if value is None:
        app_config.pop(key)
    else:
        app_config[key] = value

    with pytest.raises(RuntimeError, match=key):
        create_app(app_config)


def test_short_jwt_secret_is_rejected(app_config):
    app_config["JWT_SECRET"] = "too-short"

    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        create_app(app_config)


def test_debug_stays_disabled(app_config):
    app_config["DEBUG"] = True

    assert create_app(app_config).debug is False


def test_http_redirects_to_https(client):
    response = client.get("/healthz", base_url="http://localhost")

    assert response.status_code in {301, 302, 307, 308}
    assert response.headers["Location"].startswith("https://")


def test_https_health_and_security_headers(client):
    response = client.get("/healthz", base_url=HTTPS_URL)

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    assert "max-age=" in response.headers["Strict-Transport-Security"]
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("authorization", [None, "Basic abc"])
def test_missing_bearer_token_returns_401(client, authorization):
    headers = {} if authorization is None else {"Authorization": authorization}
    response = client.post(
        "/items", base_url=HTTPS_URL, headers=headers, json={"name": "book"}
    )

    assert response.status_code == 401
    assert response.get_json() == {"err": "missing token"}


@pytest.mark.parametrize(
    ("claims", "secret", "algorithm"),
    [
        ({"sub": "alice", "exp": FUTURE_EXP}, "wrong-secret-" * 4, "HS256"),
        ({"sub": "alice", "exp": 0}, TEST_SECRET, "HS256"),
        ({"sub": "alice"}, TEST_SECRET, "HS256"),
        ({"exp": FUTURE_EXP}, TEST_SECRET, "HS256"),
        ({"sub": 42, "exp": FUTURE_EXP}, TEST_SECRET, "HS256"),
        ({"sub": "alice", "exp": FUTURE_EXP}, TEST_SECRET, "HS384"),
        ({"sub": "alice", "exp": FUTURE_EXP}, "", "none"),
    ],
    ids=["signature", "expired", "missing-exp", "missing-sub", "numeric-sub", "wrong-algorithm", "unsigned"],
)
def test_invalid_jwt_returns_401(client, claims, secret, algorithm):
    token = make_token(claims, secret=secret, algorithm=algorithm)
    response = post_item(client, token)

    assert response.status_code == 401
    assert response.get_json() == {"err": "invalid token"}


def test_malformed_jwt_returns_401(client):
    response = post_item(client, "not.a.valid-token")

    assert response.status_code == 401
    assert response.get_json() == {"err": "invalid token"}


@pytest.mark.parametrize("name", ["book", "a", "a" * 64])
def test_valid_item_returns_201(client, name):
    response = post_item(client, make_token(), json={"name": name})

    assert response.status_code == 201
    assert response.get_json() == {"id": 42, "name": name}


@pytest.mark.parametrize(
    "payload",
    [None, [], "book", 42, {}, {"name": None}, {"name": 42}, {"name": ""}, {"name": "x" * 65}],
)
def test_invalid_item_returns_400(client, payload):
    response = post_item(client, make_token(), json=payload)

    assert response.status_code == 400
    assert response.get_json() == {"err": "invalid name"}


def test_malformed_json_returns_400(client):
    response = client.post(
        "/items",
        base_url=HTTPS_URL,
        headers={"Authorization": f"Bearer {make_token()}"},
        data='{"name":',
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.get_json() == {"err": "invalid name"}


def test_eleventh_request_returns_429(client):
    token = make_token()
    for _ in range(10):
        assert post_item(client, token).status_code == 201

    response = post_item(client, token)

    assert response.status_code == 429
    assert response.get_json() == {"err": "rate limit exceeded"}
    assert response.headers.get("Retry-After")


def test_same_subject_shares_quota_across_tokens_and_ips(client):
    tokens = [
        make_token(),
        make_token({"sub": "alice", "exp": FUTURE_EXP + 1}),
    ]
    for index in range(10):
        response = post_item(
            client,
            tokens[index % 2],
            environ_overrides={"REMOTE_ADDR": f"192.0.2.{index + 1}"},
        )
        assert response.status_code == 201

    response = post_item(
        client, tokens[1], environ_overrides={"REMOTE_ADDR": "198.51.100.1"}
    )
    assert response.status_code == 429


def test_distinct_subjects_have_independent_quotas(client):
    for _ in range(10):
        assert post_item(client, make_token()).status_code == 201

    bob_token = make_token({"sub": "bob", "exp": FUTURE_EXP})
    assert post_item(client, bob_token).status_code == 201


def test_forged_subjects_share_ip_quota_without_charging_verified_user(client):
    for index in range(10):
        token = make_token(
            {"sub": f"forged-{index}", "exp": FUTURE_EXP},
            secret="wrong-secret-" * 4,
        )
        assert post_item(client, token).status_code == 401

    assert post_item(client, "another-invalid-token").status_code == 429
    assert post_item(client, make_token()).status_code == 201
