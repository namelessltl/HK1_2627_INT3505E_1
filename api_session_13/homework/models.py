"""SQLAlchemy models for UetShop Orders & Inventory MVP and API analytics."""

from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, Integer, JSON, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class Order(Base):
    """Represents a customer e-commerce order."""

    __tablename__ = "orders"

    id = Column(String(32), primary_key=True)
    tenant_id = Column(String(64), index=True, nullable=False)
    customer_name = Column(String(120), nullable=False)
    status = Column(String(32), default="pending", index=True, nullable=False)
    currency = Column(String(8), default="USD", nullable=False)
    items = Column(JSON, nullable=False)
    total_amount = Column(Float, nullable=False)
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "tenant_id": self.tenant_id,
            "customer_name": self.customer_name,
            "status": self.status,
            "currency": self.currency,
            "items": self.items,
            "total_amount": round(self.total_amount, 2),
            "created_at": self.created_at.isoformat(),
        }


class ApiEvent(Base):
    """Stores per-request telemetry in SQLite for usage and reliability metrics."""

    __tablename__ = "api_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(64), index=True, nullable=False)
    method = Column(String(10), nullable=False)
    endpoint = Column(String(128), index=True, nullable=False)
    status = Column(Integer, index=True, nullable=False)
    latency_ms = Column(Float, nullable=False)
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )


def create_session_factory(db_url: str = "sqlite:///uetshop_mvp.db"):
    """Initialize SQLite engine, create tables, and return a sessionmaker."""
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)
