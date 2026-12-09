"""Strict Pydantic V2 schemas preserving exact Decimal string serialization."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProductCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: int
    supplier_sku: str = Field(min_length=1, max_length=96)
    buyer_sku: str | None = Field(default=None, max_length=96)
    gtin: str | None = Field(default=None, max_length=32)
    mpn: str | None = Field(default=None, max_length=96)
    name: str = Field(min_length=1, max_length=240)
    category: str | None = Field(default=None, max_length=96)
    target_url: str | None = Field(default=None, max_length=512)
    variants: dict[str, str] = Field(default_factory=dict)
    pack_quantity: Decimal = Field(default=Decimal("1"), gt=Decimal("0"))
    base_uom: str = Field(default="EA", min_length=1, max_length=24)
    reference_quantity: Decimal = Field(default=Decimal("1"), gt=Decimal("0"))
    expected_currency: str = Field(default="EUR", min_length=3, max_length=3)
    expected_tax_basis: str = Field(default="EX_TAX")
    account_context: str = Field(default="PUBLIC", min_length=1, max_length=64)
    pricing_scope: str = Field(default="PUBLIC_LIST")
    freshness_sla_hours: int = Field(default=24, ge=1, le=720)
    alert_threshold_pct: Decimal = Field(default=Decimal("2.0"), ge=Decimal("0"))

    @field_validator("supplier_sku", "name")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Field cannot be blank.")
        return s

    @field_validator("expected_currency")
    @classmethod
    def normalize_currency(cls, v: str) -> str:
        c = v.strip().upper()
        if len(c) != 3 or not c.isalpha():
            raise ValueError("Currency must be a 3-letter ISO-4217 code.")
        return c


class ProductUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_sku: str | None = Field(default=None, min_length=1, max_length=96)
    buyer_sku: str | None = Field(default=None, max_length=96)
    gtin: str | None = Field(default=None, max_length=32)
    mpn: str | None = Field(default=None, max_length=96)
    name: str | None = Field(default=None, min_length=1, max_length=240)
    category: str | None = Field(default=None, max_length=96)
    target_url: str | None = Field(default=None, max_length=512)
    variants: dict[str, str] | None = None
    pack_quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    base_uom: str | None = Field(default=None, min_length=1, max_length=24)
    reference_quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    expected_currency: str | None = Field(default=None, min_length=3, max_length=3)
    expected_tax_basis: str | None = None
    account_context: str | None = Field(default=None, min_length=1, max_length=64)
    pricing_scope: str | None = None
    freshness_sla_hours: int | None = Field(default=None, ge=1, le=720)
    alert_threshold_pct: Decimal | None = Field(default=None, ge=Decimal("0"))
    is_archived: bool | None = None


class CsvImportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv_text: str = Field(min_length=1, max_length=2_000_000)


class StartRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trigger_source: str = Field(default="manual", max_length=48)
    supplier_filter_id: int | None = None
    item_delay_ms: int = Field(default=0, ge=0, le=1000)


class ScheduleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=140)
    interval_minutes: int = Field(default=360, ge=5, le=10080)
    supplier_filter_id: int | None = None
    is_enabled: bool = True


class ScheduleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=140)
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    supplier_filter_id: int | None = None
    is_enabled: bool | None = None


class FeasibilityReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_portal_name: str = Field(default="Client Target B2B Supplier Portal", min_length=1, max_length=180)
    target_portal_url: str = Field(default="https://portal.client-supplier.example", min_length=1, max_length=512)


class ExportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: str = Field(default="snapshot", pattern="^(snapshot|history)$")
    file_format: str = Field(default="xlsx", pattern="^(xlsx|csv)$")
    include_archived: bool = False


def serialize_decimal(val: Decimal | None, scale: int | None = None) -> str | None:
    if val is None:
        return None
    if scale is not None:
        q = Decimal(10) ** -scale
        return format(val.quantize(q), "f")
    # Strip superfluous trailing zeros past 2 decimal places for crisp UI display while keeping full exactness
    s = format(val, "f")
    if "." in s:
        whole, frac = s.split(".", 1)
        trimmed = frac.rstrip("0")
        if len(trimmed) < 2:
            trimmed = (trimmed + "00")[:2]
        return f"{whole}.{trimmed}"
    return f"{s}.00"


def serialize_dt(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def serialize_product(prod: Any, now_utc: datetime) -> dict[str, Any]:
    import json

    try:
        variants = json.loads(prod.variants_json or "{}")
    except json.JSONDecodeError:
        variants = {}

    is_stale = (
        True
        if prod.last_verified_at is None
        else (now_utc - prod.last_verified_at).total_seconds() > (prod.freshness_sla_hours * 3600)
    )
    return {
        "id": prod.id,
        "supplier_id": prod.supplier_id,
        "supplier_name": prod.supplier.name if getattr(prod, "supplier", None) else None,
        "supplier_key": prod.supplier.key if getattr(prod, "supplier", None) else None,
        "supplier_sku": prod.supplier_sku,
        "buyer_sku": prod.buyer_sku,
        "gtin": prod.gtin,
        "mpn": prod.mpn,
        "name": prod.name,
        "category": prod.category,
        "target_url": prod.target_url,
        "variants": variants,
        "pack_quantity": serialize_decimal(prod.pack_quantity),
        "base_uom": prod.base_uom,
        "reference_quantity": serialize_decimal(prod.reference_quantity),
        "expected_currency": prod.expected_currency,
        "expected_tax_basis": prod.expected_tax_basis,
        "account_context": prod.account_context,
        "pricing_scope": prod.pricing_scope,
        "freshness_sla_hours": prod.freshness_sla_hours,
        "alert_threshold_pct": serialize_decimal(prod.alert_threshold_pct),
        "is_archived": prod.is_archived,
        "is_stale": is_stale,
        "last_verified_price": serialize_decimal(prod.last_verified_price),
        "last_normalized_unit_price": serialize_decimal(prod.last_normalized_unit_price),
        "previous_verified_price": serialize_decimal(prod.previous_verified_price),
        "last_delta_abs": serialize_decimal(prod.last_delta_abs),
        "last_delta_pct": serialize_decimal(prod.last_delta_pct, scale=2),
        "last_verified_at": serialize_dt(prod.last_verified_at),
        "last_attempt_at": serialize_dt(prod.last_attempt_at),
        "last_attempt_status": prod.last_attempt_status,
        "last_diagnostic": prod.last_diagnostic,
    }
