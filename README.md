# PriceWatch — B2B Supplier Price Monitoring & Procurement Integrity Ledger

PriceWatch is a self-hosted, desktop-first B2B supplier price monitoring and comparability validation system designed for procurement teams that value **price accuracy over reckless scraping speed**.

It prevents common B2B pricing corruption — such as `"Call for Quote (POA)"` becoming `0.00`, pack-size shrinkflation (`Box of 50` silently replaced by `Box of 40`), mismatched product variants (`12V` vs `24V`), leading-zero SKU truncation (`00048210` becoming `48210`), and failed supplier requests overwriting verified historical baselines.

> **Demo Mode & Portal Verification Disclosure:** PriceWatch boots into **Demo Mode** (`PRICEWATCH_DEMO_MODE=true`) out of the box using deterministic simulated B2B supplier responses so every workflow works offline without external API keys or paid services. Any unconfigured client production supplier portal remains explicitly marked **`UNVERIFIED`** until official API credentials, scheduled supplier CSV/EDI feeds, or written authorization with sample payloads are provided. PriceWatch strictly prohibits CAPTCHA solving, Cloudflare/Turnstile circumvention, stealth fingerprinting, or unauthorized session reuse.

---

## Upwork Proposal — Top 3 Representative Application Screenshots

All screenshots below are captured automatically at `1440×900` from the running application via [capture_screenshots.py](scripts/capture_screenshots.py).

### 1. Procurement Price Integrity Overview (`01-overview-dashboard.png`)
![Overview Dashboard](docs/screenshots/01-overview-dashboard.png)

### 2. Tracked Supplier Catalog — Leading-Zero SKUs, Variants & Quarantines (`02-product-management.png`)
![Tracked Supplier Catalog](docs/screenshots/02-product-management.png)

### 3. Access Diagnostics, Circuit Breakers & Technical Feasibility Report (`08-access-diagnostics.png`)
![Access Diagnostics & Feasibility Report](docs/screenshots/08-access-diagnostics.png)

<details>
<summary><strong>View All 9 Workflow Screenshots (CSV Import, Price History, Active &amp; Completed Runs, Scheduler, Exports)</strong></summary>

#### CSV Import & Pre-Commit Validation Preview
![CSV Import Preview](docs/screenshots/03-csv-import-preview.png)

#### Comparable Historical Price Chart & Raw Evidence Audit Trail
![Product Price History](docs/screenshots/04-product-price-history.png)

#### Active Monitoring Run (Live Progress & Cooperative Cancel)
![Active Monitoring Run](docs/screenshots/05-active-monitoring-run.png)

#### Completed Monitoring Run (Item-by-Item Verified, Quarantined & Halted Outcomes)
![Completed Monitoring Run](docs/screenshots/06-completed-monitoring-run.png)

#### SQLite-Persisted Recurring Schedules
![Recurring Schedules](docs/screenshots/07-scheduler.png)

#### Spreadsheet & CSV Export Center
![Export Management](docs/screenshots/09-export-management.png)

</details>

---

## Core B2B Capabilities

- **Strict Product & Pack Comparability**: Validates exact string `supplier_sku` (preserving leading zeros), canonical variant attributes (`voltage=24V;material=SS316`), pack size & normalized physical UoM (`1 KG == 1000 G`), volume-break tiers resolved at the buyer's `reference_quantity`, `EX_TAX` vs `INC_TAX`, currency, and contract/account context.
- **Exact Monetary Precision**: Uses `decimal.Decimal` end-to-end (`ExactDecimal` string storage in SQLite, string transport in JSON, numeric `Decimal` cells in `.xlsx`) with locale-aware parsing (`1.234,56 €`, `$1,234.56`, `1 234,56 EUR`, `CHF 1'234.50`).
- **Missing vs Zero Semantics & History Preservation**: Maps `"POA"`, `"Call for quote"`, and blank prices to `PRICE_UNAVAILABLE` (`None`), while preserving genuine `0.00 EUR` promotional/calibration items. Failed or mismatched checks **never** overwrite `last_verified_price` and **never** emit false price alerts.
- **Authorized Access & Circuit Breakers**: Per-supplier token-bucket rate limiting, bounded concurrency semaphores, `Retry-After` compliance, private-IP SSRF blocking, secret redaction, and immediate circuit-breaker trip on `401 AUTH_FAILED` or `403 BOT_PROTECTION_BLOCKED`.
- **Operational Reliability**: SQLite `WAL` mode, duplicate/overlapping run prevention, cooperative live run cancellation, startup recovery of interrupted runs, soft-archival preserving historical observations, and atomic (`*.tmp` -> `os.replace`) file exports.

---

## Quickstart (Local Development — No External Keys Required)

### Prerequisites
- Python `3.12+` (tested on `3.13.2` with [`uv`](https://docs.astral.sh/uv/))
- Node.js `22+` and `npm`

### 1. Install Dependencies & Build Frontend
```bash
uv sync --python 3.13
cd frontend
npm install
npm run build
cd ..
```

### 2. Start PriceWatch (`127.0.0.1:8000`)
```bash
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser. FastAPI serves both `/api/*` and the compiled Vite React interface on `127.0.0.1:8000` with Demo Mode seeded automatically.

*(For hot-reload frontend development, run `cd frontend && npm run dev` on `http://127.0.0.1:5173`, which proxies `/api` to `127.0.0.1:8000`.)*

---

## Docker Deployment (Localhost-Bound Persistent Volumes)

PriceWatch includes a hardened multi-stage [Dockerfile](Dockerfile) (non-root UID `1001`, built-in `/api/health` `HEALTHCHECK`) and [docker-compose.yml](docker-compose.yml) bound strictly to `127.0.0.1:8000` by default:

```bash
cp .env.example .env
docker compose up --build -d
```

- **Persistent SQLite WAL Database**: `./data/db:/app/data/db`
- **Persistent Atomic Exports**: `./data/exports:/app/data/exports`
- **Health Endpoint**: `http://127.0.0.1:8000/api/health`

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for online SQLite `.backup` and restore instructions.

---

## Excel (.xlsx) vs CSV Leading-Zero & Formula Safety

| Feature | Native OpenPyXL `.xlsx` Export | UTF-8 BOM `.csv` Export |
| :--- | :--- | :--- |
| **Leading-Zero SKUs & GTINs (`00048210`)** | **Preserved automatically** (`data_type="s"`, Excel `@` Text format) | Preserved in raw text, **but double-clicking in Excel strips leading zeros** via auto-numeric inference unless imported via *Data → From Text/CSV* |
| **International Characters (`€`, `×`, `ü`)** | Native Unicode XML | UTF-8 with BOM (`utf-8-sig`) for Excel recognition |
| **Missing vs Zero Price** | Blank cell (`None`) vs numeric `0.0000` | Empty field `""` vs `"0.000000"` |
| **Formula Injection Defense** | Prefixes untrusted text starting with `=`, `+`, `-`, `@` while keeping numeric `-4.25` signed numbers intact | Same text neutralization with RFC-4180 quoting |

### Included Sample Files
- Procurement CSV Import Template: [samples/sample_procurement_import.csv](samples/sample_procurement_import.csv)
- Generated Snapshot Excel Workbook: [samples/exports/sample_pricewatch_snapshot.xlsx](samples/exports/sample_pricewatch_snapshot.xlsx)
- Generated Snapshot CSV Export: [samples/exports/sample_pricewatch_snapshot.csv](samples/exports/sample_pricewatch_snapshot.csv)
- Generated Full History Excel Workbook: [samples/exports/sample_pricewatch_history.xlsx](samples/exports/sample_pricewatch_history.xlsx)

---

## Verification, Benchmarks & Documentation

```bash
# Backend unit, comparability, resilience, export & FastAPI integration tests
uv run pytest --ignore=tests/e2e -v

# Frontend TypeScript check & Vitest unit tests
cd frontend && npm run typecheck && npm test && cd ..

# Browser end-to-end 12-step Playwright workflow test (1440x900 + 960x768 responsive check)
uv run pytest tests/e2e/test_playwright_workflow.py -v

# 100-product & 1,000-product / 10,000-observation performance benchmark
uv run python scripts/benchmark_pricewatch.py

# Regenerate all 9 portfolio screenshots (1440x900)
uv run python scripts/capture_screenshots.py
```

- **Architecture, Schema & Backup Guide**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Measured Performance Audit (100 & 1,000 SKUs / 10k Observations)**: [docs/PERFORMANCE_AUDIT.md](docs/PERFORMANCE_AUDIT.md)
- **Client Portal Onboarding & Handover Guide**: [docs/PORTAL_HANDOVER.md](docs/PORTAL_HANDOVER.md)
- **Agent Skills Supply-Chain & Usage Audit**: [docs/AGENT_SKILLS.md](docs/AGENT_SKILLS.md)
