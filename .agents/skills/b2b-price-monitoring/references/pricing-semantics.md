# B2B Pricing Semantics & Comparability Rules

## 1. Exact Product, Variant, and Pack Matching

### Identity Hierarchy
1. **Exact Supplier SKU / Item Code**: Primary match key within a supplier catalog. Normalize whitespace and case only according to supplier rules; preserve leading zeros (`"00194"` != `"194"`).
2. **Manufacturer Part Number (MPN) & GTIN/EAN/UPC**: Secondary cross-supplier verification keys. Validate check digits on GTIN-8/12/13/14 when present.
3. **Variant Attributes**: Canonical sorted key-value map (e.g., `{"color": "ral-7035", "length_mm": "1200", "voltage": "24v"}`).
   - If the retrieved payload omits or contradicts a required variant attribute, classify as `VARIANT_MISMATCH`.
   - If a search or product family page returns multiple variants and no single candidate matches the target SKU + variant signature deterministically, classify as `AMBIGUOUS_MATCH` (Invariant 8).

### Pack Size & Unit of Measure (UoM) Normalization
- Separate **Orderable Pack** from **Base UoM**:
  - `pack_price`: Price for the orderable unit (e.g., Box of 50 = `125.00 EUR`).
  - `pack_quantity`: Quantity of base units per orderable pack (`Decimal("50")`).
  - `base_uom`: Canonical unit (`EA`, `KG`, `G`, `L`, `ML`, `M`, `MM`, `SQM`).
  - `normalized_unit_price`: `pack_price / normalized_base_quantity`, computed with `Decimal` at >= 6 fractional digits before display rounding.
- **Allowed UoM Conversions**: Only deterministic physical dimensions within the same dimension class (`1 KG = 1000 G`, `1 L = 1000 ML`, `1 M = 1000 MM`).
- **Forbidden Implicit Conversions**: Never convert across dimension classes (e.g., `KG` to `L` or `BOX` to `EA`) unless the product record explicitly defines a verified conversion factor (`units_per_pack` or density). When pack count changes (e.g., supplier shrinks Box of 50 to Box of 40), flag `PACK_CHANGED` / `PACK_MISMATCH` rather than comparing raw pack prices directly.

## 2. MOQ, Quantity Tiers, Tax Basis, and Account Context

### Minimum Order Quantity (MOQ) & Order Multiples
- Capture `moq` (minimum orderable units/packs) and `order_multiple` (lot step).
- Effective minimum cash outlay is `ceil_to_multiple(moq, order_multiple) * unit_price`. Track `moq` changes independently because an unchanged unit price with a 10x MOQ jump alters procurement cost.

### Quantity-Based Pricing Tiers (Volume Breaks)
- Store full tier schedules as ordered rows `(min_qty, max_qty, unit_price)` per observation.
- Each tracked target defines a `reference_quantity` (default `Decimal("1")` or buyer's standard order volume, e.g., `Decimal("100")`).
- Resolve the applicable tier at `reference_quantity` for headline comparisons, and never compare a `min_qty=1` list price against a `min_qty=500` bulk tier price (Invariant 7).

### Tax-Inclusive vs Tax-Exclusive Pricing
- Every price observation MUST carry an explicit `tax_basis`:
  - `EX_TAX` (standard B2B net price excluding VAT/GST/sales tax)
  - `INC_TAX` (gross price including VAT/GST, with optional `tax_rate_pct`)
  - `UNKNOWN` (blocks automated delta alerts against `EX_TAX`/`INC_TAX` baselines until provider tax basis is configured)

### Account-Specific & Contract Pricing
- Tag observations with `pricing_scope`: `PUBLIC_LIST`, `ACCOUNT_TIER`, or `CONTRACT_FIXED` plus an opaque `account_context_id` (never raw credentials) and optional `contract_ref`.
- Only compare observations with identical `(pricing_scope, account_context_id)` unless running an explicit "Contract vs Public List Savings" report.

## 3. Currency & Decimal Arithmetic

- Use Python `decimal.Decimal` with explicit context (`prec >= 28`, `ROUND_HALF_UP` for display rounding, full precision `NUMERIC(18, 6)` in storage).
- Construct `Decimal` strictly from `str`, `int`, or `Decimal` — never `Decimal(float_val)`.
- Store `currency_code` as uppercase ISO-4217 (`USD`, `EUR`, `GBP`, `JPY`, `VND`).
- Cross-currency comparison requires:
  1. Explicit workspace FX policy enabled.
  2. Verified FX rate record `(base_currency, quote_currency, rate_decimal, rate_timestamp, rate_source)`.
  3. Preserving both original `(raw_amount, raw_currency)` and converted `(converted_amount, target_currency, fx_rate_used)`.

## 4. Localized Number Parsing

Never parse price strings with `float(s.replace(",", ""))`. Use locale-aware deterministic parsing:

1. Strip currency symbols/codes (`EUR`, `USD`, `€`, `$`, `£`, `₫`, `CHF`) after recording detected currency token; reject if detected currency conflicts with expected currency unless provider supports multi-currency responses.
2. Normalize Unicode spaces (`\u00a0`, `\u202f`) and Swiss/numeric apostrophes (`'`).
3. Apply explicit provider `number_locale` (`en_US`, `de_DE`, `fr_FR`, `de_CH`):
   - If both `.` and `,` appear, the **rightmost** separator determines the decimal mark (`1.234,56` -> `1234.56`; `1,234.56` -> `1234.56`), provided grouping intervals are valid (`3` digits).
   - If only one separator appears with **exactly 3 trailing digits** (e.g., `"1,250"` or `"1.250"`) and `number_locale` is NOT explicitly configured, treat as **ambiguous** (`PARSE_ERROR` with ambiguity reason) rather than guessing `1.25` vs `1250`!
4. Reject negative prices (`< Decimal("0")`). Accept `Decimal("0")` only when the source explicitly displays a numeric zero (`0.00`, `0,00`) and product status is valid; never map empty strings, `"-"`, `"N/A"`, `"POA"`, `"Call"`, or `"Login"` to zero (Invariant 2).

## 5. Append-Only Observations & Staleness

- **Observations Table (`price_observations`)**: Append-only immutable rows for validated retrieval outcomes with comparable pricing data. Never `UPDATE` or `DELETE` historical prices.
- **Retrieval Attempts Table (`retrieval_attempts` / `monitoring_runs`)**: Append-only log of every check (succeeded, missing price, mismatched variant, rate-limited, auth failure) with HTTP/provider status, latency, error code, and diagnostic summary.
- **Read Model / Latest State**:
  - `last_valid_observation`: Most recent `SUCCEEDED` observation matching the target's Comparability Key.
  - `last_attempt`: Most recent retrieval attempt (may be `FAILED` or `PRICE_UNAVAILABLE`).
  - `is_stale`: `True` when `now_utc - last_valid_observation.observed_at > target.freshness_sla_seconds` (or when `last_valid_observation` is `None`).
  - UI and exports must clearly distinguish **"Current ($42.50, checked 5m ago)"** from **"Stale ($42.50 last seen 3d ago; latest check failed: AUTH_REQUIRED)"** (Invariant 3).
