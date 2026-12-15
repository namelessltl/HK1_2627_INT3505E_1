"""UetShop Orders & Inventory Flask MVP (Deliverable 2)."""

import uuid
from flask import Flask, g, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from analytics import install_analytics
from models import Order, create_session_factory

DEFAULT_API_KEYS = {
    "sk_test_uetshop_001": {"tenant_id": "tenant_demo", "tier": "free"},
    "sk_live_uetshop_pro": {"tenant_id": "tenant_pro", "tier": "pro"},
}


def _rate_limit_key() -> str:
    return request.headers.get("X-API-Key") or get_remote_address()


def create_app(
    db_url: str = "sqlite:///uetshop_mvp.db",
    rate_limit: str = "30 per minute",
    api_keys: dict | None = None,
) -> Flask:
    """Create and configure the UetShop Orders MVP Flask application."""
    flask_app = Flask(__name__)
    session_factory = create_session_factory(db_url)
    valid_keys = api_keys if api_keys is not None else DEFAULT_API_KEYS

    flask_app.config["SESSION_FACTORY"] = session_factory
    flask_app.config["RATELIMIT_HEADERS_ENABLED"] = True

    limiter = Limiter(
        key_func=_rate_limit_key,
        app=flask_app,
        default_limits=[rate_limit],
        headers_enabled=True,
        storage_uri="memory://",
    )

    @flask_app.before_request
    def _authenticate():
        if request.path == "/health":
            return None

        api_key = request.headers.get("X-API-Key")
        key_meta = valid_keys.get(api_key) if api_key else None
        if not key_meta:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "unauthorized",
                            "message": "Missing or invalid X-API-Key header.",
                        }
                    }
                ),
                401,
            )

        g.tenant_id = key_meta["tenant_id"]
        g.tier = key_meta["tier"]
        return None

    @flask_app.errorhandler(429)
    def _ratelimit_handler(e):
        return (
            jsonify(
                {
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": f"Rate limit exceeded: {e.description}",
                    }
                }
            ),
            429,
        )

    @flask_app.get("/health")
    @limiter.exempt
    def health():
        return jsonify({"status": "ok"})

    @flask_app.get("/api/v1/orders")
    def list_orders():
        status_filter = request.args.get("status")
        try:
            limit = min(max(int(request.args.get("limit", 20)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "invalid_pagination",
                            "message": "limit and offset must be integers.",
                        }
                    }
                ),
                400,
            )

        with session_factory() as session:
            query = session.query(Order).filter(Order.tenant_id == g.tenant_id)
            if status_filter:
                query = query.filter(Order.status == status_filter)
            total = query.count()
            rows = (
                query.order_by(Order.created_at.desc())
                .offset(offset)
                .limit(limit)
                .all()
            )
            items = [row.to_dict() for row in rows]

        return jsonify(
            {
                "items": items,
                "total": total,
                "limit": limit,
                "offset": offset,
            }
        )

    @flask_app.post("/api/v1/orders")
    def create_order():
        payload = request.get_json(silent=True) or {}
        customer_name = (payload.get("customer_name") or "").strip()
        items = payload.get("items")
        currency = (payload.get("currency") or "USD").upper()

        if not customer_name or not isinstance(items, list) or len(items) == 0:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "invalid_payload",
                            "message": "customer_name and non-empty items list are required.",
                        }
                    }
                ),
                400,
            )

        total_amount = 0.0
        normalized_items = []
        for item in items:
            if not isinstance(item, dict):
                return (
                    jsonify(
                        {
                            "error": {
                                "code": "invalid_item",
                                "message": "Each item must be an object with sku, qty, unit_price.",
                            }
                        }
                    ),
                    400,
                )
            sku = str(item.get("sku", "")).strip()
            qty = item.get("qty")
            unit_price = item.get("unit_price")
            if (
                not sku
                or not isinstance(qty, int)
                or qty <= 0
                or not isinstance(unit_price, (int, float))
                or unit_price < 0
            ):
                return (
                    jsonify(
                        {
                            "error": {
                                "code": "invalid_item",
                                "message": "Each item requires valid sku, positive integer qty, and unit_price >= 0.",
                            }
                        }
                    ),
                    400,
                )
            line_total = round(qty * float(unit_price), 2)
            total_amount += line_total
            normalized_items.append(
                {
                    "sku": sku,
                    "qty": qty,
                    "unit_price": float(unit_price),
                    "line_total": line_total,
                }
            )

        order = Order(
            id=f"ord_{uuid.uuid4().hex[:10]}",
            tenant_id=g.tenant_id,
            customer_name=customer_name,
            status="confirmed",
            currency=currency,
            items=normalized_items,
            total_amount=round(total_amount, 2),
        )
        with session_factory() as session:
            session.add(order)
            session.commit()
            result = order.to_dict()

        return jsonify(result), 201

    @flask_app.get("/api/v1/orders/<order_id>")
    def get_order(order_id: str):
        with session_factory() as session:
            order = (
                session.query(Order)
                .filter(Order.id == order_id, Order.tenant_id == g.tenant_id)
                .first()
            )
            if order is None:
                return (
                    jsonify(
                        {
                            "error": {
                                "code": "order_not_found",
                                "message": f"Order '{order_id}' was not found.",
                            }
                        }
                    ),
                    404,
                )
            return jsonify(order.to_dict())

    install_analytics(flask_app, session_factory)
    return flask_app


app = create_app()

if __name__ == "__main__":
    app.run(port=5000, debug=True)
