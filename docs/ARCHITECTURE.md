# PriceWatch — Architecture, Data Model & Operational Design

## 1. System Architecture Overview

PriceWatch is a desktop-first B2B supplier price monitoring, comparability validation, and spreadsheet reporting application built for non-technical procurement teams. It intentionally avoids unnecessary distributed infrastructure (no Redis/Kafka/microservices) in favor of a reliable single-node architecture backed by SQLite in Write-Ahead Logging (`WAL`) mode.

```mermaid
flowchart LR
    Buyer["Procurement User (Desktop Browser)"] --> SPA["Vite + React 19 + TypeScript UI"]
    SPA -->|"REST JSON (Exact Decimal Strings)"| API["FastAPI Application (127.0.0.1:8000)"]

    subgraph Core["PriceWatch Backend (Python 3.13 Async)"]
        API --> Importer["CSV Importer & Validator"]
        API --> Orchestrator["Monitoring Orchestrator"]
        API --> Scheduler["Persistent SQLite Scheduler"]
        API --> Exporter["Atomic CSV (UTF-8 BOM) & OpenPyXL (.xlsx) Exporter"]
        API --> Diagnostics["Access Diagnostics & Feasibility Engine"]

        Scheduler -->|"Non-overlapping trigger"| Orchestrator
        Orchestrator --> Domain["Domain Integrity Engine\n(Localized Parser + SKU/Variant/Pack/Tier Matcher)"]
        Orchestrator --> Resilience["Per-Supplier Limiter + Retry-After + Circuit Breaker"]
    end

    Resilience --> DemoProv["Demo B2B Providers\n(Offline Simulated Catalog)"]
    Resilience --> JsonProv["Authorized JSON REST Provider\n(Pooled httpx + SSRF Guard)"]

    Orchestrator --> DB[("SQLite WAL Database\ndata/db/pricewatch.db")]
    Importer --> DB
    Exporter --> DB
    Exporter --> Files[("Persistent Export Volume\ndata/exports/*.xlsx | *.csv")]
```

## 2. Database Schema & Append-Only Integrity

All monetary fields use `ExactDecimal` (serialized as exact base-10 strings in SQLite, hydrated as `decimal.Decimal` in Python) so IEEE-754 binary floating-point drift can never occur.

| Table | Mutability | Purpose & Key Constraints |
| :--- | :--- | :--- |
| `suppliers` | Mutable Config | Supplier metadata, `access_classification` (`OFFICIAL_API`, `AUTHORIZED_FEED`, `UNVERIFIED_PORTAL`), `validation_state`, `auth_env_var` name (never raw secrets), RPM & concurrency quotas. |
| `products` | Soft-Archivable | Tracked SKUs (`UNIQUE(supplier_id, supplier_sku, account_context)`), leading-zero string identifiers (`supplier_sku`, `buyer_sku`, `gtin`), JSON variant attributes, `pack_quantity`, `base_uom`, `reference_quantity`, `last_verified_price` snapshot, and `last_attempt_status`. |
| `monitoring_runs` | Lifecycle State | Run execution telemetry (`RUNNING`, `COMPLETED`, `COMPLETED_WITH_ISSUES`, `CANCELLED`, `INTERRUPTED`). Orphaned `RUNNING` records transition to `INTERRUPTED` on startup. |
| `price_observations` | **Append-Only** | Immutable time-series ledger of verified comparable observations (`observed_price`, `normalized_unit_price`, `applied_tier_min_qty`, `comparability_key`, `raw_price_text`, `evidence_snippet`). Indexed on `(product_id, comparability_key, observed_at)`. |
| `retrieval_attempts` | **Append-Only** | Complete operational log of every check (including `PRICE_UNAVAILABLE`, `PACK_MISMATCH`, `VARIANT_MISMATCH`, `AUTH_FAILED`, `BOT_PROTECTION_BLOCKED`, `CIRCUIT_OPEN`). |
| `price_alerts` | **Append-Only** | Comparable verified price movement alerts (`UNIQUE(observation_id)` prevents duplicate alerts). |
| `monitoring_schedules` | Mutable Config | Recurring schedules persisted across restarts (`interval_minutes`, `supplier_filter_id`, `is_enabled`, `next_run_at`). |
| `export_jobs` | Append-Only | Metadata and file pointers for atomically written `.xlsx` and `.csv` exports. |

## 3. Non-Negotiable Business Invariants Enforced

1. **Missing Prices Are Never Zero**: `"POA"`, `"Call for quote"`, blank fields, and unpriced out-of-stock states yield `PRICE_UNAVAILABLE` (`price = None`). `Decimal("0.00")` is accepted only when explicit numeric zero source evidence exists.
2. **Failed Retrievals Never Overwrite Verified Baselines**: Non-`SUCCEEDED` attempts update `last_attempt_status` and `last_diagnostic` while leaving `last_verified_price` and `last_verified_at` untouched.
3. **Strict Comparability Key**: Historical deltas and alerts compare observations strictly within identical `(supplier_sku, canonical_variants, normalized_pack_uom, applied_tier_min_qty, tax_basis, currency, pricing_scope:account_context)`.
4. **Zero-Bypass Security Policy**: HTTP `401` (`AUTH_FAILED`) and `403`/WAF challenges (`BOT_PROTECTION_BLOCKED`) immediately open the per-supplier circuit breaker. No CAPTCHA solving, Cloudflare evasion, stealth fingerprinting, or cookie harvesting is permitted.

## 4. Backup & Restore Procedures (SQLite WAL + Exports)

### Safe Online SQLite Backup
Because SQLite runs in `WAL` mode, use SQLite's `.backup` API (or Python's built-in `sqlite3.Connection.backup`) so active readers/writers remain consistent:

```bash
python -c "import sqlite3; src=sqlite3.connect('data/db/pricewatch.db'); dst=sqlite3.connect('data/db/backup_pricewatch.db'); src.backup(dst); dst.close(); src.close()"
```

Archive `data/db/backup_pricewatch.db` together with `data/exports/` to back up both historical observations and generated reports.

### Restore Procedure
1. Stop the PriceWatch process or container (`docker compose down`).
2. Remove stale WAL/SHM sidecars (`data/db/pricewatch.db-wal`, `data/db/pricewatch.db-shm`) if present.
3. Copy `backup_pricewatch.db` to `data/db/pricewatch.db`.
4. Start PriceWatch (`docker compose up -d`). Startup recovery automatically reconciles schedules and verifies database health via `/api/health`.
