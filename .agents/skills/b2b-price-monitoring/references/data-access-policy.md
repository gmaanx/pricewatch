# Authorized Data Access & Security Policy

## 1. Source Authorization Assessment

Before connecting any external supplier source, classify and record its `access_method` and `authorization_status`:

1. **Tier 1 — Official APIs & Partner Integrations (`OFFICIAL_API`)**:
   - Documented supplier REST/GraphQL/SOAP APIs using issued API keys, OAuth2 client credentials, or mTLS.
2. **Tier 2 — Structured B2B Feeds (`AUTHORIZED_FEED`)**:
   - Customer-provisioned CSV, TSV, XLSX, XML, JSON, or EDI (832/PRICAT) price lists delivered via SFTP, signed HTTPS URLs, object storage, or manual upload.
3. **Tier 3 — Explicitly Authorized Web Portals (`AUTHORIZED_PORTAL`)**:
   - Permitted **only** when the customer holds explicit contractual or written authorization, robots/ToS policies allow automated retrieval, and requests operate strictly within conservative rate limits using standard, transparent client identification.
4. **Prohibited Sources (`PROHIBITED`)**:
   - Any target gated by CAPTCHAs, Cloudflare Turnstile, proof-of-work challenges, anti-bot fingerprinting, or explicit Terms-of-Service prohibitions where authorization is absent.

## 2. Hard Security & Compliance Boundaries (Invariants 11 & 13)

- **Zero Bypass Policy**: Never use headless stealth plugins, residential proxy rotation to evade blocks, CAPTCHA solvers, cookie theft from local user browsers, or header spoofing to circumvent access controls.
- **Fail Safe on Challenge**: Upon detecting any challenge marker (HTTP `403`/`429` with `cf-mitigated`, Turnstile/reCAPTCHA DOM/headers, or unexpected login redirect), immediately return `BOT_PROTECTION_BLOCKED` or `AUTH_REQUIRED` and open the provider circuit breaker.
- **Credential Isolation**:
  - Load supplier secrets exclusively from environment variables or encrypted secret stores at runtime.
  - Never return raw API keys, passwords, bearer tokens, or session cookies in API responses, error traces, exported spreadsheets, or frontend state.
  - Mask secret fields in structured logs (`Authorization: Bearer [REDACTED]`, URL query parameters `?api_key=[REDACTED]`).
- **SSRF Prevention**:
  - Validate user-configured feed/API URLs against strict scheme allowlists (`https://`; allow `http://` only in explicit local test environments).
  - Block private/link-local/loopback/cloud-metadata IP ranges (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`) after DNS resolution unless explicitly running isolated local test fixtures.
- **Confidential Pricing Data**:
  - Account-specific and contract B2B prices are confidential commercial data. Scope queries strictly by authenticated tenant/workspace authorization and omit real customer pricing from committed test fixtures or public screenshots.
