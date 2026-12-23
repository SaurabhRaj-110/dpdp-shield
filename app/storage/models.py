from datetime import UTC, datetime

from sqlalchemy import JSON, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


class Consent(Base):
    __tablename__ = "consents"
    user_id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    purpose: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[int]
    active: Mapped[bool]
    rehydrate: Mapped[bool]
    updated_utc: Mapped[str] = mapped_column(default=now)


class Audit(Base):
    __tablename__ = "audit"
    request_id: Mapped[str] = mapped_column(primary_key=True)
    user_id_hash: Mapped[str | None] = mapped_column(index=True)
    purpose: Mapped[str]
    consent_version: Mapped[int | None]
    decision: Mapped[str]
    pii_types_detected: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    detector_latency_ms: Mapped[float] = mapped_column(default=0.0)
    upstream_latency_ms: Mapped[float] = mapped_column(default=0.0)
    prompt_tokens_before: Mapped[int] = mapped_column(default=0)
    prompt_tokens_after: Mapped[int] = mapped_column(default=0)
    estimated_cost_usd_per_1k: Mapped[float] = mapped_column(default=0.0)
    timestamp_utc: Mapped[str] = mapped_column(default=now)


class Vault(Base):
    """Request leases only. Plaintext lives solely in the active call."""

    __tablename__ = "vault"
    request_id: Mapped[str] = mapped_column(primary_key=True)
    user_id_hash: Mapped[str] = mapped_column(index=True)
    expires_at: Mapped[float]
    token_count: Mapped[int]


class Cache(Base):
    __tablename__ = "session_cache"
    user_id_hash: Mapped[str] = mapped_column(primary_key=True)
    last_seen_utc: Mapped[str] = mapped_column(default=now)
    allowed_calls: Mapped[int]


class Receipt(Base):
    __tablename__ = "receipts"
    erasure_id: Mapped[str] = mapped_column(primary_key=True)
    deleted_counts: Mapped[dict[str, int]] = mapped_column(JSON)
    timestamp_utc: Mapped[str]
