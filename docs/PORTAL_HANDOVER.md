# Client Handover & Authorized Supplier Portal Onboarding Guide

## 1. Current Verification Status Disclosure

- **Demo Mode (`PRICEWATCH_DEMO_MODE=true`)**: Ships enabled by default so procurement stakeholders can evaluate SKU comparability, CSV import, historical charts, circuit breakers, recurring schedules, and Excel/CSV exports offline without external credentials.
- **Target Production Supplier Portal**: Explicitly classified as **`UNVERIFIED`** until the client provides official API credentials, scheduled supplier price-feed exports, or written authorization with sample responses.

## 2. Recommended Onboarding Path for Production Suppliers

### Path A — Official B2B API Integration (`OFFICIAL_API`, Recommended)
1. Request REST/JSON, EDI 832/PRICAT, or PunchOut API credentials from the supplier account representative.
2. Store the issued token exclusively in `.env` or container secrets (e.g., `AUTHORIZED_SUPPLIER_API_TOKEN=...`).
3. Register the supplier with `provider_type = "authorized_json_api"` and `auth_env_var = "AUTHORIZED_SUPPLIER_API_TOKEN"`.
4. Validate 5–10 representative SKUs (including leading-zero codes, pack sizes, volume breaks, and net/gross tax basis) before enabling recurring schedules.

### Path B — Scheduled Supplier CSV / Excel Price Feed (`AUTHORIZED_FEED`)
When a supplier portal uses Cloudflare Turnstile, CAPTCHA challenges, or restrictive Terms of Service:
1. Do **not** attempt browser scraping or bot-protection circumvention.
2. Ask the supplier ERP/account team to enable automated daily/weekly CSV or XLSX price-list exports to a designated trade account download URL or inbox.
3. Import catalog updates directly into PriceWatch with full SKU, variant, and pack-size comparability validation.

## 3. CSV vs Native Excel (.xlsx) Leading-Zero Guidance for Procurement Staff

- **Native `.xlsx` Export (Recommended)**: PriceWatch writes `supplier_sku`, `buyer_sku`, `gtin`, and `account_context` cells with OpenPyXL explicit text formatting (`data_type = "s"`, `number_format = "@"`). Opening the `.xlsx` file directly in Microsoft Excel preserves leading zeros (`00048210`, `04006381333931`) without extra steps.
- **UTF-8 BOM `.csv` Export**: Encoded as `utf-8-sig` so Excel renders international characters (`€`, `×`, `ü`, `ä`) accurately, with RFC-4180 quoting and formula-injection neutralization. However, double-clicking a `.csv` file in Excel triggers Excel's automatic numeric inference on digit strings, which strips leading zeros. When loading `.csv` files into Excel, use **Data → From Text/CSV** and set SKU/GTIN columns to **Text**.
