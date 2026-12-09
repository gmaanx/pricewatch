---
name: b2b-price-monitoring
description: >-
  Enforces B2B price monitoring domain rules, exact SKU/variant/pack comparability,
  Decimal monetary precision, append-only observation storage, authorized provider
  integrations, failure classification, circuit breakers, and Excel/CSV export
  integrity. Activate whenever designing schemas, implementing monitoring providers,
  parsing or comparing prices, generating alerts, exporting CSV/XLSX reports, or
  writing backend/export tests for PriceWatch.
---

# B2B Price Monitoring Domain Skill

Apply these rules, procedures, and invariants across every schema, provider, parser, scheduler, alert rule, API endpoint, and export in PriceWatch.

## Non-Negotiable Business Invariants

1. **Never invent a price.** Only persist prices extracted with verifiable source evidence from an actual retrieval payload or authorized fixture.
2. **Never treat a missing price as zero.** Represent "Call for price", "Login required", blank fields, or out-of-stock listings without prices as `price = None` with a specific retrieval status; reserve `Decimal("0.00")` strictly for explicitly stated zero-price offers.
3. **Never overwrite the last successful observation with a failed retrieval.** Record failed runs as append-only retrieval attempts/events while keeping the last known valid observation intact (and surfaced with its true observation timestamp and staleness state).
4. **Never compare incompatible product variants.** Require matching normalized SKU/MPN/GTIN and variant attributes (size, grade, finish, voltage, configuration) before computing price deltas.
5. **Never compare incompatible pack sizes.** Validate pack count, inner/outer packaging, and normalized unit of measure (UoM); reject or explicitly convert only when deterministic UoM/pack conversion metadata exists.
6. **Never compare incompatible currencies without explicitly configured conversion.** Store raw currency ISO-4217 codes alongside raw `Decimal` amounts; block cross-currency comparisons unless an explicit FX rate table, timestamp, and policy are configured.
7. **Never compare incompatible account contexts or pricing tiers.** Partition comparability by `(account_context, contract_id, tax_basis, tier_min_qty)`.
8. **Never silently select an ambiguous product variant.** When a lookup yields multiple candidate variants or SKUs without a deterministic exact match, fail closed with `AMBIGUOUS_MATCH` and record candidate diagnostics for operator review.
9. **Never generate a price alert from a failed retrieval.** Price-change alerts trigger strictly on two comparable `SUCCEEDED` price observations; surface retrieval outages via operational health/staleness notifications instead.
10. **Never mark a portal integration as validated without actual sample evidence.** Require recorded payload fixtures, parsed output verification, and field-level assertions before marking any provider `VALIDATED`.
11. **Never attempt to defeat access-control or bot-protection mechanisms.** Immediately classify `401/403`, login walls, Cloudflare/Turnstile, or CAPTCHA challenges as blocked/unauthorized and trip the provider circuit breaker.
12. **Never discard historical observations when products are archived.** Use soft-archival (`archived_at` / `is_active = False`); preserve immutable observation and audit history permanently.
13. **Never expose credentials or confidential client pricing data in public artifacts.** Redact secrets, tokens, cookies, account IDs, and proprietary contract prices from logs, error payloads, screenshots, and committed fixtures.

## Core Decision Rules & Implementation Workflow

### 1. Monetary & Identity Modeling
- Use `Decimal` (fixed-scale `NUMERIC(18, 6)` in SQL, string-serialized or exact decimal in JSON) for all unit prices, pack prices, tier thresholds, and percentage deltas. Never cast monetary values through `float`.
- Define a deterministic **Comparability Key** for every observation:
  `(tracked_item_id, exact_sku, variant_signature, pack_quantity, normalized_uom, tier_min_qty, tax_basis, currency_code, account_context_id)`
- Compute historical deltas, min/max bands, and alert triggers **only** across observations with an identical Comparability Key (or an explicitly configured, auditable normalization rule).
- Consult [pricing-semantics.md](./references/pricing-semantics.md) for localized number parsing, UoM conversion, MOQ/tier selection, tax basis (`EX_TAX` vs `INC_TAX`), and staleness rules.

### 2. Provider Architecture & Resilience
- Implement every upstream source behind a typed async provider contract returning structured `RetrievalOutcome` records rather than raw dicts or bare exceptions.
- Enforce per-provider rate limiters, bounded concurrency semaphores, `Retry-After` compliance, and state-machine circuit breakers.
- Ensure scheduled and manual runs are idempotent via `(target_id, schedule_slot_key)` or lease locks so overlapping workers cannot emit duplicate observations or alerts.
- Consult [provider-contract.md](./references/provider-contract.md) and [retrieval-statuses.md](./references/retrieval-statuses.md) for interface signatures, taxonomy codes, retryability matrix, and circuit-breaker thresholds.

### 3. Authorized Data Access & Compliance
- Assess every supplier portal or feed before integration: prioritize official REST/GraphQL APIs, EDI/CSV/XML feeds, and explicitly authorized customer endpoints.
- Enforce [data-access-policy.md](./references/data-access-policy.md) on every outbound request and credential store.

### 4. Spreadsheet & CSV Export Integrity
- **XLSX**: Write identifier columns (SKU, MPN, GTIN/EAN, supplier code, account ID) with explicit text format (`@` / `cell.data_type = "s"`) to preserve leading zeros (`"004812"`). Write prices as exact `Decimal` numbers with explicit currency code columns (never concatenate `"$"` + number in numeric cells) and ISO-8601 UTC timestamps or typed Excel datetimes with explicit timezone labeling.
- **CSV**: Encode as UTF-8 with BOM (`utf-8-sig`) when targeting Excel compatibility, quote per RFC 4180, format decimals to fixed scale without locale thousands separators, and document that opening raw CSV directly in Excel still triggers Excel's automatic type inference on unquoted/quoted digit strings unless imported via Power Query / Text Import Wizard or exported as `.xlsx`.
- **Formula Injection Protection**: Neutralize untrusted string fields beginning with `=`, `+`, `-`, `@`, `\t`, or `\r` in both CSV and XLSX text cells without corrupting legitimate signed numeric cells.

## Verification Gate

Before marking any backend, scheduler, parser, UI price view, or export task complete, execute the priority test matrix in [acceptance-criteria.md](./references/acceptance-criteria.md).
