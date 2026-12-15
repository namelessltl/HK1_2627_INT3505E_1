"""Flask API for Lab 1 (/pricing + /usage) integrated with Lab 3 analytics."""

from flask import Flask, jsonify, request
from analytics import (
    create_session_factory,
    get_customer_call_count,
    install_analytics,
)

VERSION = "2026-08-31"  # bump to invalidate CDN/client cache

# (quota, USD/1k calls over)
T = {
    "free": (10_000, 0.50),
    "pro": (1_000_000, 0.30),
    "ent": (None, 0.10),
}


def create_app(db_url: str = "sqlite:///analytics.db") -> Flask:
    """Create and configure the Flask application."""
    flask_app = Flask(__name__)
    session_factory = create_session_factory(db_url)
    flask_app.config["SESSION_FACTORY"] = session_factory

    def _call_count(cid: str) -> int:
        return get_customer_call_count(session_factory, cid)

    @flask_app.get("/api/v1/pricing")  # CDN cache 60s
    def get_pricing():
        response = jsonify({"v": VERSION, "tiers": T})
        response.headers["X-Pricing-Version"] = VERSION
        response.headers["Cache-Control"] = "public, max-age=60"
        return response

    @flask_app.get("/api/v1/usage/<cid>")  # Do not cache
    def get_usage(cid: str):
        tier = request.args.get("tier", "free")
        info = T.get(tier)
        if info is None:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "invalid_tier",
                            "message": f"Unknown tier: {tier}",
                        }
                    }
                ),
                400,
            )

        q, rate = info
        calls = _call_count(cid)
        billable = 0 if q is None else max(0, calls - q)
        response = jsonify(
            {
                "cid": cid,
                "calls": calls,
                "cost_usd": round(billable / 1000 * rate, 4),
                "v": VERSION,
            }
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    install_analytics(flask_app, session_factory)
    return flask_app


app = create_app()

if __name__ == "__main__":
    app.run(port=5000, debug=True)
