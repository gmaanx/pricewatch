# Acceptance Criteria & TDD Verification Checklist

Write failing automated tests **before** implementing or modifying pricing, monitoring, alert, or export logic. Every release must pass all checks below.

## 1. Pricing Accuracy & Comparability Suite

- [ ] **Missing Price vs Genuine Zero**:
  - `"POA"`, `"Call for quote"`, `""`, `null`, and out-of-stock blank price -> `status = PRICE_UNAVAILABLE`, `price = None` (never `0`).
  - Explicit `"0.00 EUR"` promotional/free sample item -> `status = SUCCEEDED`, `price = Decimal("0.00")`.
- [ ] **Decimal Exactness**:
  - `Decimal("0.10") + Decimal("0.20") == Decimal("0.30")`; unit normalization `Decimal("100.00") / Decimal("3")` retains full configured storage precision (`33.333333`) without IEEE-754 binary float drift.
- [ ] **Localized Number Formats**:
  - `de_DE`: `"1.234,56 €"` -> `Decimal("1234.56")`, `EUR`.
  - `en_US`: `"$1,234.56"` -> `Decimal("1234.56")`, `USD`.
  - `fr_FR`: `"1 234,56 €"` (including `\u00a0` / `\u202f`) -> `Decimal("1234.56")`, `EUR`.
  - `de_CH`: `"CHF 1'234.50"` -> `Decimal("1234.50")`, `CHF`.
  - Unconfigured locale with `"1,250"` -> fails closed with `PARSE_ERROR` (ambiguous separator).
- [ ] **Variant & Ambiguity Guard**:
  - Mismatched attribute (`24V` vs `12V`) -> `VARIANT_MISMATCH`, no price overwrite, no price alert.
  - Multi-variant response without exact SKU match -> `AMBIGUOUS_MATCH`, candidate count recorded.
- [ ] **Pack Size & UoM Guard**:
  - `Box of 50` vs `Box of 40` -> `PACK_MISMATCH` (or normalized per-each comparison only when both observations carry verified `EA` conversion and UI/alert explicitly states normalized unit basis).
  - `1 KG` vs `1000 G` -> normalizes deterministically; `1 KG` vs `1 L` -> rejected as incompatible dimensions.
- [ ] **Quantity Tiers, Tax Basis & Currency**:
  - `min_qty=1` (`$12.00`) is never compared against `min_qty=100` (`$9.50`).
  - `EX_TAX` is never compared against `INC_TAX`.
  - `EUR` is never compared against `USD` unless explicit FX rate & policy are configured.

## 2. Resilience, History & Idempotency Suite

- [ ] **Historical Preservation on Failure**:
  - Target has `SUCCEEDED` observation at `t0` (`$50.00`). Run at `t1` returns `UPSTREAM_5XX` or `PRICE_UNAVAILABLE`. Latest valid price remains `$50.00` (`observed_at = t0`), `last_attempt_status` shows failure at `t1`, and zero price-drop alerts fire.
- [ ] **Soft Archival**:
  - Archiving a tracked product hides it from active monitoring schedules while keeping all historical observations queryable and exportable.
- [ ] **Idempotent Scheduling**:
  - Concurrent duplicate triggers for the same `(target_id, schedule_slot)` produce at most one upstream fetch, one observation, and one alert.
- [ ] **Circuit Breaker & Access Control**:
  - `AUTH_FAILED` (`401`) or `BOT_PROTECTION_BLOCKED` (`403` Cloudflare/CAPTCHA) trips circuit breaker immediately on first occurrence; subsequent targets for that provider fast-fail with `CIRCUIT_OPEN`.

## 3. CSV & XLSX Export Verification Suite

- [ ] **Leading-Zero Identifiers**:
  - SKU `"00045120"` and GTIN `"04006381333931"` round-trip through `.xlsx` (`openpyxl` read-back check) as string `"00045120"` and `"04006381333931"` with explicit `@` text cell type.
- [ ] **CSV Encoding & Quoting**:
  - CSV starts with UTF-8 BOM (`\xef\xbb\xbf`), quotes fields containing commas, quotes, or newlines per RFC 4180, and renders non-ASCII product names (`"M12×1,5 Edelstahl — Prüfgerät"`) intact.
- [ ] **Formula Injection Protection**:
  - Malicious product/supplier strings (`"=CMD|' /C calc'!A0"`, `"+1+1"`, `"-2+3"`, `"@SUM(A1:A2)"`, `"\t=1+1"`) are safely neutralized in exported text cells while genuine negative numeric delta cells (e.g., `-4.25`) remain numeric where appropriate.
- [ ] **Missing Values & Currency Separation**:
  - Missing prices export as empty cells (`""` / `None`), never `0` or `"0.00"`, alongside explicit `status` and separate `currency` columns.
