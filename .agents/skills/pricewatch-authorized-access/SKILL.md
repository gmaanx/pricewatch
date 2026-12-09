---
name: pricewatch-authorized-access
description: >-
  Governs supplier data-source assessment, approved authentication, conservative rate
  limiting, access-denied classification, circuit-breaker safe shutdown, and technical
  feasibility reporting in PriceWatch. Activate when building providers, HTTP clients,
  Access Diagnostics, or portal handover documentation.
---

# PriceWatch — Authorized Access & Feasibility Governance

**Governing Rule:** The client's production supplier portal remains `UNVERIFIED` until real authorized credentials, documentation, or sample feeds are provided. Never attempt to circumvent access controls.

## Mandatory Access Controls

1. **Integration Hierarchy (Assess in Order)**:
   - **Tier 1 (`OFFICIAL_API`)**: Documented REST/GraphQL/EDI endpoints with supplier-issued API keys or OAuth tokens.
   - **Tier 2 (`AUTHORIZED_FEED`)**: Customer-authorized CSV, XLSX, XML, or JSON price exports/feeds.
   - **Tier 3 (`AUTHORIZED_PORTAL`)**: Explicitly permitted portal endpoints operating under conservative rate limits and transparent client headers.
2. **Prohibited Techniques (Zero Exceptions)**:
   - Never implement CAPTCHA solving, Cloudflare/Turnstile bypasses, browser stealth/fingerprint spoofing, unauthorized local cookie/session harvesting, or residential proxy rotation to evade blocks.
3. **Approved Authentication & Secret Hygiene**:
   - Reference credentials strictly through server-side environment variable names (e.g., `SUPPLIER_API_TOKEN_ENV`); redact secret values in API responses, logs, diagnostics, and exports.
4. **Access-Denied Classification & Safe Shutdown**:
   - Classify `401` as `AUTH_FAILED`, `403` / login walls as `ACCESS_DENIED` or `AUTH_REQUIRED`, and WAF/Cloudflare/CAPTCHA markers as `BOT_PROTECTION_BLOCKED`.
   - Trip the provider circuit breaker immediately on `AUTH_FAILED` or `BOT_PROTECTION_BLOCKED` to prevent credential lockouts or abusive traffic.
5. **Feasibility Reporting**:
   - Provide structured **Access Diagnostics** and generate clear **Feasibility Reports** detailing detected source type, authentication prerequisites, rate-limit posture, blocking findings, and concrete onboarding steps required from the client/supplier.
