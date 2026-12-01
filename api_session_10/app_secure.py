"""Lab 2: environment secrets, HTTPS headers, rate limiting and JWT."""

import os
from functools import wraps

import jwt
from flask import Flask, current_app, g, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman


def decode_token(token):
    return jwt.decode(
        token,
        current_app.config["JWT_SECRET"],
        algorithms=["HS256"],
        options={"require": ["sub", "exp"]},
    )


def client_key():
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        try:
            claims = decode_token(authorization[7:])
            return "u:" + claims["sub"]
        except jwt.PyJWTError:
            pass
    return "ip:" + get_remote_address()


def jwt_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            return jsonify(err="missing token"), 401
        try:
            g.user = decode_token(authorization[7:])
        except jwt.PyJWTError:
            return jsonify(err="invalid token"), 401
        return view(*args, **kwargs)

    return wrapped


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        JWT_SECRET=os.environ.get("JWT_SECRET"),
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        RATELIMIT_STORAGE_URI=os.environ.get(
            "RATELIMIT_STORAGE_URI", "redis://localhost:6379/0"
        ),
        RATELIMIT_HEADERS_ENABLED=True,
    )
    if test_config is not None:
        app.config.update(test_config)

    for name in ("JWT_SECRET", "DATABASE_URL"):
        value = app.config.get(name)
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError(f"Set the {name} environment variable before starting.")
    if len(app.config["JWT_SECRET"].encode("utf-8")) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 bytes.")

    app.config["DEBUG"] = False
    Talisman(
        app,
        force_https=True,
        strict_transport_security=True,
        content_security_policy={"default-src": "'none'"},
    )
    limiter = Limiter(client_key, app=app)

    @app.get("/healthz")
    @limiter.exempt
    def healthz():
        return jsonify(status="ok"), 200

    @app.post("/items")
    @limiter.limit("10/minute")
    @jwt_required
    def create_item():
        body = request.get_json(silent=True)
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or not 1 <= len(name) <= 64:
            return jsonify(err="invalid name"), 400
        # The lecture's sample endpoint uses a simulated ID.
        return jsonify(id=42, name=name), 201

    @app.errorhandler(429)
    def rate_limit_exceeded(error):
        return jsonify(err="rate limit exceeded"), 429

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5001, ssl_context="adhoc", debug=False)
