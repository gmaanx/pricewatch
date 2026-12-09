# Provider Contract, Resilience & Scheduling Idempotency

## 1. Provider Abstraction Contract

All upstream data sources (REST APIs, CSV/EDI/XML/JSON data feeds, authorized partner endpoints, and local test fixtures) implement a uniform async interface so monitoring orchestration remains transport-agnostic.

```python
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True, slots=True)
class PriceTierQuote:
    min_qty: Decimal
    unit_price: Decimal
    max_qty: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ExtractedOffer:
    supplier_sku: str
    raw_price: Decimal | None
    currency_code: str | None
    tax_basis: str  # "EX_TAX" | "INC_TAX" | "UNKNOWN"
    pack_quantity: Decimal
    base_uom: str
    moq: Decimal = Decimal("1")
    order_multiple: Decimal = Decimal("1")
    in_stock: bool | None = None
    variant_attributes: Mapping[str, str] = field(default_factory=dict)
    tiers: Sequence[PriceTierQuote] = field(default_factory=tuple)
    evidence_ref: str | None = None  # Content hash or redacted snapshot pointer


@dataclass(frozen=True, slots=True)
class RetrievalOutcome:
    status: str  # Canonical RetrievalStatus enum value
    observed_at: datetime  # timezone-aware UTC
    latency_ms: int
    offer: ExtractedOffer | None = None
    candidate_count: int = 0
    error_code: str | None = None
    diagnostic_message: str | None = None  # Redacted, safe for UI/logs
    retry_after_seconds: int | None = None


class PriceProvider(Protocol):
    provider_key: str
    validation_state: str  # "UNVALIDATED" | "VALIDATED"

    async def fetch_offer(self, target: "MonitoringTarget", ctx: "RunContext") -> RetrievalOutcome:
        ...
```

### Validation Evidence Rule (Invariant 10)
A provider implementation defaults to `validation_state = "UNVALIDATED"`. It may only be marked `"VALIDATED"` when backed by committed, sanitized sample payload fixtures and automated parser tests asserting exact SKU, variant, pack, currency, and `Decimal` extraction.

## 2. Rate Limiting & Concurrency Control

- **Per-Provider Concurrency**: Bound in-flight requests per provider using `asyncio.Semaphore(max_concurrency)` configured per supplier/API quota.
- **Rate Limiter**: Enforce token-bucket or leaky-bucket pacing (`requests_per_minute`) per `(provider_key, credential_id)`.
- **`Retry-After` Respect**: When upstream responds with `429 Too Many Requests` or `503 Service Unavailable` containing `Retry-After` (delta-seconds or HTTP-date), pause the provider bucket until `Retry-After` elapses.
- **Bounded Backoff**: Retry transient errors (`UPSTREAM_TIMEOUT`, `UPSTREAM_5XX`, `NETWORK_ERROR`) at most `max_retries` (e.g., 2–3) using exponential backoff + full jitter (`random.uniform(0, min(cap, base * 2**attempt))`). Never retry non-retryable statuses (`AUTH_FAILED`, `ACCESS_DENIED`, `BOT_PROTECTION_BLOCKED`, `VARIANT_MISMATCH`, `AMBIGUOUS_MATCH`).

## 3. Provider Circuit Breaker

Maintain circuit breaker state per `(provider_key, account_context_id)`:

- **States**: `CLOSED` (normal) -> `OPEN` (fast-fail with `CIRCUIT_OPEN`) -> `HALF_OPEN` (single probe request after cooldown).
- **Immediate Trip Conditions** (1 occurrence trips to `OPEN` and notifies operator):
  - `AUTH_FAILED` (prevents credential lockout from repeated bad-password/expired-token attempts)
  - `BOT_PROTECTION_BLOCKED` (Invariant 11: immediately stop requests when WAF/CAPTCHA/Cloudflare challenge appears)
  - `ACCESS_DENIED` on provider-wide auth endpoint
- **Rolling Threshold Trip Conditions**:
  - `>= N` consecutive transient failures (default `N = 5`) or `>= 50%` failure rate over a minimum window of `10` requests within `5` minutes.
- **Recovery**: After `cooldown_seconds` (or manual credential refresh for `AUTH_FAILED`), allow exactly one `HALF_OPEN` probe. Transition to `CLOSED` only on probe success; return to `OPEN` on failure.

## 4. Scheduling & Execution Idempotency

- **Idempotency Key**: Derive `idempotency_key = f"{target_id}:{window_start_utc.isoformat()}"` for scheduled runs, or a client-supplied/generated `run_request_id` for manual triggers.
- **Unique Constraint & Lease Lock**:
  - Enforce a database unique constraint on `(target_id, schedule_slot)` for scheduled task dispatches.
  - Acquire a time-bounded lease (`locked_until_utc`, `worker_id`) using atomic conditional `UPDATE ... WHERE locked_until_utc IS NULL OR locked_until_utc < :now` before invoking `provider.fetch_offer`.
- **Alert Deduplication**: Key price alerts by `(alert_rule_id, triggering_observation_id)` with a unique constraint so retries or out-of-order workers never send duplicate notifications.
