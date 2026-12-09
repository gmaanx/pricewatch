# Canonical Retrieval Status Taxonomy

Every monitoring run MUST persist one of the following deterministic statuses. Never collapse business mismatches, missing prices, and transport outages into a generic `"ERROR"`.

| Status Code | Category | Overwrites Last Valid Price? | Triggers Price Alert? | Retryable (Same Run)? | Circuit-Breaker Effect | Meaning & Required Handling |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `SUCCEEDED` | Valid Observation | Yes (appends new valid observation) | Yes (if comparable delta meets rule) | N/A | Resets failure counter; closes `HALF_OPEN` | Exact SKU, variant, pack, currency, and numeric `Decimal` price verified. |
| `PRICE_UNAVAILABLE` | Missing Price | **No** (Invariant 2 & 3) | **No** (Invariant 9) | No | Neutral (catalog state, not transport fault) | Product matched, but price is `"Call for quote"`, `"POA"`, `"Out of stock"` without price, or blank. Record `price = None`. |
| `AUTH_REQUIRED` | Access Control | **No** | **No** | No | Trips `OPEN` if account credentials expected | Supplier hides price behind `"Login to view price"` and request lacked authenticated session. |
| `AUTH_FAILED` | Access Control | **No** | **No** | **Never** | **Immediate `OPEN`** (prevents account lockout) | `401 Unauthorized`, expired API key/OAuth token, or rejected credentials. Notify operator to rotate/re-auth. |
| `ACCESS_DENIED` | Access Control | **No** | **No** | **Never** | **Immediate `OPEN`** on provider scope | `403 Forbidden`, IP allowlist rejection, or insufficient contract entitlement. |
| `BOT_PROTECTION_BLOCKED` | Access Control | **No** | **No** | **Never** (Invariant 11) | **Immediate `OPEN`** | Cloudflare/Turnstile, reCAPTCHA/hCaptcha, WAF challenge, or anti-bot interstitial detected. Halt automated requests immediately. |
| `RATE_LIMITED` | Throttling | **No** | **No** | Deferred (`Retry-After`) | Pauses token bucket; trips `OPEN` if sustained | `429 Too Many Requests` or quota header exhausted. Respect `Retry-After` before next attempt. |
| `NOT_FOUND` | Catalog Drift | **No** | **No** | No | Neutral | `404` or SKU discontinued/removed from feed. Flag target for catalog review after configurable consecutive occurrences. |
| `AMBIGUOUS_MATCH` | Identity Safety | **No** (Invariant 8) | **No** | No | Neutral | Multiple candidate SKUs or variants matched without deterministic disambiguation. Require operator pinning. |
| `VARIANT_MISMATCH` | Identity Safety | **No** (Invariant 4) | **No** | No | Neutral | Retrieved SKU/page attributes conflict with tracked variant specification. |
| `PACK_MISMATCH` | Identity Safety | **No** (Invariant 5) | **No** | No | Neutral | Retrieved pack count or UoM conflicts with tracked baseline and has no deterministic conversion factor. |
| `CURRENCY_MISMATCH` | Monetary Safety | **No** (Invariant 6) | **No** | No | Neutral | Retrieved currency differs from baseline currency and no explicit FX conversion policy is configured. |
| `PARSE_ERROR` | Schema / Locale | **No** | **No** | No | Trips `OPEN` if widespread across provider | Malformed upstream payload, schema drift, or ambiguous localized number string (`"1,250"` without locale). |
| `UPSTREAM_TIMEOUT` | Transient Fault | **No** | **No** | Yes (bounded backoff) | Increments rolling failure window | Connect/read timeout exceeding provider budget. |
| `UPSTREAM_5XX` | Transient Fault | **No** | **No** | Yes (bounded backoff) | Increments rolling failure window | `500/502/503/504` server failure from upstream API or feed host. |
| `CIRCUIT_OPEN` | Fast-Fail Guard | **No** | **No** | No | Already `OPEN` | Skipped upstream network call because provider circuit breaker is open. |
