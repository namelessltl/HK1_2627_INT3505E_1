"""Analytics middleware and SQLAlchemy event store (Lab 3)."""

from datetime import datetime, timedelta, timezone
import time
from flask import g, jsonify, request
from sqlalchemy import Column, DateTime, Float, Integer, String, create_engine, func
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class ApiEvent(Base):
    """Stores per-request API telemetry for usage, latency, and MAU."""

    __tablename__ = "api_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(String(64), index=True, nullable=False)
    endpoint = Column(String(128), index=True, nullable=False)
    status = Column(Integer, index=True, nullable=False)
    latency_ms = Column(Float, nullable=False)
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )


def create_session_factory(db_url: str = "sqlite:///analytics.db"):
    """Create SQLAlchemy engine, initialize tables, and return a sessionmaker."""
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def get_customer_call_count(session_factory, customer_id: str) -> int:
    """Return total recorded API calls for a given customer_id."""
    with session_factory() as session:
        count = (
            session.query(func.count(ApiEvent.id))
            .filter(ApiEvent.customer_id == customer_id)
            .scalar()
        )
        return int(count or 0)


def install_analytics(app, session_factory) -> None:
    """Attach before/after request hooks and /api/v1/admin/metrics to Flask app."""

    @app.before_request
    def _t0():
        g.t0 = time.perf_counter()

    @app.after_request
    def _log(response):
        if request.path.startswith(("/admin", "/api/v1/admin", "/health")):
            return response

        t0 = getattr(g, "t0", None)
        latency_ms = (time.perf_counter() - t0) * 1000.0 if t0 is not None else 0.0
        customer_id = request.headers.get("X-Customer-Id", "anon")
        endpoint = request.endpoint or request.path

        with session_factory() as session:
            session.add(
                ApiEvent(
                    customer_id=customer_id,
                    endpoint=endpoint,
                    status=response.status_code,
                    latency_ms=round(latency_ms, 3),
                )
            )
            session.commit()

        return response

    @app.get("/api/v1/admin/metrics")
    def _metrics():
        now = datetime.now(timezone.utc)
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        thirty_days_ago = now - timedelta(days=30)

        with session_factory() as session:
            today = (
                session.query(func.count(ApiEvent.id))
                .filter(ApiEvent.created_at >= start_of_day)
                .scalar()
            )
            mau = (
                session.query(func.count(func.distinct(ApiEvent.customer_id)))
                .filter(ApiEvent.created_at >= thirty_days_ago)
                .scalar()
            )

        return jsonify({"today_calls": int(today or 0), "api_mau_30d": int(mau or 0)})
