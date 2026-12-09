---
name: pricewatch-b2b-price-integrity
description: >-
  Enforces strict B2B price accuracy over collection speed in PriceWatch: exact SKU
  matching, variant and pack-size validation, Decimal monetary precision, currency and
  tier comparability, missing-vs-zero price semantics, and raw price evidence
  preservation. Activate when writing pricing parsers, comparators, alerts, or DB models.
---

# PriceWatch — B2B Price Integrity

**Governing Rule:** Price accuracy is strictly more important than collection speed. Reject or quarantine uncertain observations rather than polluting procurement history.

## Mandatory Integrity Controls

1. **Exact SKU & Leading-Zero Preservation**:
   - Compare normalized supplier SKUs as exact text strings (`"00048210" != "48210"`).
   - Never coerce SKU, MPN, Buyer SKU, or GTIN identifiers to integer/float types in SQL, Python, JSON, CSV, or XLSX.
2. **Strict Variant & Ambiguity Validation**:
   - Validate canonical key-value variant attributes (e.g., `voltage`, `material`, `size`, `finish`).
   - Fail closed with `VARIANT_MISMATCH` when attributes conflict and `AMBIGUOUS_MATCH` when a lookup returns multiple candidate variants without deterministic SKU match.
3. **Pack-Size & Unit-of-Measure (UoM) Validation**:
   - Store `pack_quantity`, `base_uom`, and `pack_price` alongside `normalized_unit_price`.
   - Reject pack changes (`Box of 50` vs `Box of 40`) as `PACK_MISMATCH` unless explicit deterministic base-unit conversion is configured and labeled.
4. **Decimal-Only Monetary Arithmetic**:
   - Represent all prices, volume breaks, and percentage deltas with `decimal.Decimal` (`str`-backed, quantized strictly at display/export boundaries). Never pass money through `float`.
5. **Currency & Quantity-Tier Comparability**:
   - Partition comparable observations by `(product_id, supplier_sku, variant_signature, pack_quantity, base_uom, reference_qty_tier, tax_basis, currency_code, account_context)`.
   - Resolve volume-break schedules against the product's configured `reference_quantity`; never compare `min_qty=1` list pricing against `min_qty=100` bulk pricing, and never compare mismatched currencies without explicit FX configuration.
6. **Missing-Price vs Zero-Price Semantics**:
   - Map `"POA"`, `"Call for quote"`, `"Login required"`, blank values, and unpriced out-of-stock states to `price = None` (`PRICE_UNAVAILABLE` / `AUTH_REQUIRED`).
   - Reserve `Decimal("0.00")` exclusively for verified zero-cost items backed by explicit numeric source evidence.
7. **Raw Evidence Preservation**:
   - Every persisted observation and retrieval attempt must store a sanitized `raw_price_text`, `evidence_snippet` (or payload digest), and UTC `observed_at` timestamp for procurement auditability.
