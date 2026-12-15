"""Analytics middleware recording API events into SQLite."""

from datetime import datetime, timedelta, timezone
import time
from flask import g, jsonify, request
from sqlalchemy import func

from models import ApiEvent


def install_analytics(app, session_factory) -> None:
    """Attach request timing/logging hooks and /api/v1/admin/metrics endpoint."""

    @app.before_request
    def _start_timer():
        g.t0 = time.perf_counter()

    @app.after_request
    def _record_event(response):
        if request.path.startswith(("/api/v1/admin", "/health")):
            return response

        t0 = getattr(g, "t0", None)
        latency_ms = (time.perf_counter() - t0) * 1000.0 if t0 is not None else 0.0
        tenant_id = getattr(g, "tenant_id", "anon")
        endpoint = request.endpoint or request.path

        with session_factory() as session:
            session.add(
                ApiEvent(
                    tenant_id=tenant_id,
                    method=request.method,
                    endpoint=endpoint,
                    status=response.status_code,
                    latency_ms=round(latency_ms, 3),
                )
            )
            session.commit()

        return response

    @app.get("/api/v1/admin/metrics")
    def admin_metrics():
        now = datetime.now(timezone.utc)
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        thirty_days_ago = now - timedelta(days=30)

        with session_factory() as session:
            today_calls = (
                session.query(func.count(ApiEvent.id))
                .filter(ApiEvent.created_at >= start_of_day)
                .scalar()
                or 0
            )
            mau_30d = (
                session.query(func.count(func.distinct(ApiEvent.tenant_id)))
                .filter(ApiEvent.created_at >= thirty_days_ago)
                .filter(ApiEvent.tenant_id != "anon")
                .scalar()
                or 0
            )
            avg_latency = (
                session.query(func.avg(ApiEvent.latency_ms)).scalar() or 0.0
            )
            error_calls = (
                session.query(func.count(ApiEvent.id))
                .filter(ApiEvent.status >= 400)
                .scalar()
                or 0
            )
            total_calls = session.query(func.count(ApiEvent.id)).scalar() or 0

        error_rate = (error_calls / total_calls * 100.0) if total_calls else 0.0
        return jsonify(
            {
                "today_calls": int(today_calls),
                "api_mau_30d": int(mau_30d),
                "avg_latency_ms": round(float(avg_latency), 2),
                "error_rate_pct": round(error_rate, 2),
            }
        )
