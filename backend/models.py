"""SQLAlchemy 2.0 ORM models with exact Decimal serialization and append-only history tables."""

from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ExactDecimal(TypeDecorator[Decimal]):
    """Stores Decimal values as exact strings in SQLite to prevent binary float drift."""

    impl = String(48)
    cache_ok = True

    def process_bind_param(self, value: Decimal | str | int | None, dialect) -> str | None:
        if value is None:
            return None
        if isinstance(value, Decimal):
            return format(value, "f")
        return format(Decimal(str(value)), "f")

    def process_result_value(self, value: str | None, dialect) -> Decimal | None:
        if value is None or value == "":
            return None
        return Decimal(value)


class UTCDateTime(TypeDecorator[datetime]):
    """Ensures timezone-aware UTC datetimes round-trip deterministically through SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    access_classification: Mapped[str] = mapped_column(String(48), nullable=False, default="UNVERIFIED_PORTAL")
    validation_state: Mapped[str] = mapped_column(String(32), nullable=False, default="UNVALIDATED")
    auth_env_var: Mapped[str | None] = mapped_column(String(96), nullable=True)
    number_locale: Mapped[str] = mapped_column(String(16), nullable=False, default="en_US")
    requests_per_minute: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

    products: Mapped[list["Product"]] = relationship(back_populates="supplier")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("supplier_id", "supplier_sku", "account_context", name="uq_supplier_sku_account"),
        Index("ix_products_active_supplier", "is_archived", "supplier_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    supplier_sku: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    buyer_sku: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    gtin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mpn: Mapped[str | None] = mapped_column(String(96), nullable=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str | None] = mapped_column(String(96), nullable=True)
    target_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    variants_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    pack_quantity: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False, default=Decimal("1"))
    base_uom: Mapped[str] = mapped_column(String(24), nullable=False, default="EA")
    reference_quantity: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False, default=Decimal("1"))
    expected_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="EUR")
    expected_tax_basis: Mapped[str] = mapped_column(String(16), nullable=False, default="EX_TAX")
    account_context: Mapped[str] = mapped_column(String(64), nullable=False, default="PUBLIC")
    pricing_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="PUBLIC_LIST")
    freshness_sla_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    alert_threshold_pct: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False, default=Decimal("2.0"))
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Read-model snapshot of last VERIFIED comparable observation (never overwritten by failures!)
    last_verified_price: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    last_normalized_unit_price: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    last_comparability_key: Mapped[str | None] = mapped_column(String(320), nullable=True)
    previous_verified_price: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    last_delta_abs: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    last_delta_pct: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # Latest retrieval attempt telemetry (updated on every run, success or failure)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_attempt_status: Mapped[str | None] = mapped_column(String(48), nullable=True)
    last_diagnostic: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow)

    supplier: Mapped["Supplier"] = relationship(back_populates="products")
    observations: Mapped[list["PriceObservation"]] = relationship(back_populates="product")
    attempts: Mapped[list["RetrievalAttempt"]] = relationship(back_populates="product")


class MonitoringRun(Base):
    __tablename__ = "monitoring_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trigger_source: Mapped[str] = mapped_column(String(48), nullable=False, default="manual")
    supplier_filter_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("monitoring_schedules.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="RUNNING", index=True)
    total_products: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    succeeded_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_or_mismatch_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alerts_created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    summary_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class PriceObservation(Base):
    """Immutable append-only ledger of verified comparable B2B price observations."""

    __tablename__ = "price_observations"
    __table_args__ = (
        Index("ix_obs_product_time", "product_id", "observed_at"),
        Index("ix_obs_product_comp_time", "product_id", "comparability_key", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("monitoring_runs.id"), nullable=True, index=True)
    supplier_sku: Mapped[str] = mapped_column(String(96), nullable=False)
    comparability_key: Mapped[str] = mapped_column(String(320), nullable=False)
    observed_price: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    normalized_unit_price: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    tax_basis: Mapped[str] = mapped_column(String(16), nullable=False)
    pack_quantity: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    base_uom: Mapped[str] = mapped_column(String(24), nullable=False)
    applied_tier_min_qty: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False, default=Decimal("1"))
    moq: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False, default=Decimal("1"))
    in_stock: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    delta_abs: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    delta_pct: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    raw_price_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    evidence_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

    product: Mapped["Product"] = relationship(back_populates="observations")


class RetrievalAttempt(Base):
    """Immutable append-only operational audit trail of every product check."""

    __tablename__ = "retrieval_attempts"
    __table_args__ = (
        Index("ix_attempts_run_id", "run_id"),
        Index("ix_attempts_product_time", "product_id", "attempted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("monitoring_runs.id"), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    observed_price: Mapped[Decimal | None] = mapped_column(ExactDecimal(), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    raw_price_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    diagnostic_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

    product: Mapped["Product"] = relationship(back_populates="attempts")


class PriceAlert(Base):
    __tablename__ = "price_alerts"
    __table_args__ = (
        UniqueConstraint("observation_id", name="uq_alert_per_observation"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    observation_id: Mapped[int] = mapped_column(ForeignKey("price_observations.id"), nullable=False)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("monitoring_runs.id"), nullable=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # "INCREASE" | "DECREASE"
    previous_price: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    new_price: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    delta_abs: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    delta_pct: Mapped[Decimal] = mapped_column(ExactDecimal(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)

    observation: Mapped["PriceObservation"] = relationship()


class MonitoringSchedule(Base):
    __tablename__ = "monitoring_schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=360)
    supplier_filter_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    next_run_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    last_run_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ExportJob(Base):
    __tablename__ = "export_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset: Mapped[str] = mapped_column(String(32), nullable=False)  # "snapshot" | "history"
    file_format: Mapped[str] = mapped_column(String(16), nullable=False)  # "xlsx" | "csv"
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
