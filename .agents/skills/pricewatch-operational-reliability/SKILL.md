---
name: pricewatch-operational-reliability
description: >-
  Ensures operational reliability across PriceWatch: SQLite WAL consistency, run
  idempotency, duplicate-run prevention, bounded retries, partial failure recovery,
  append-only history, stale-price detection, atomic file exports, structured logging,
  and scheduler restart recovery.
---

# PriceWatch — Operational Reliability

## Reliability & Persistence Standards

1. **SQLite Consistency & Pragmatic Configuration**:
   - Enable `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA foreign_keys=ON`, and `PRAGMA busy_timeout=5000` on every SQLite connection.
2. **Run Idempotency & Overlap Prevention**:
   - Prevent overlapping full/provider runs and duplicate item checks within the same run or schedule window via atomic DB state checks and unique constraints.
   - Support clean cooperative **run cancellation** (`CANCELLED`) that preserves completed item observations from earlier in the run.
3. **Append-Only History & Partial Failure Recovery**:
   - Persist `price_observations` and `retrieval_attempts` append-only.
   - Isolate per-product failures so one broken SKU or blocked supplier never aborts healthy items or overwrites `last_verified_price`.
   - Flag a product as `is_stale = True` whenever `now_utc - last_verified_at > freshness_sla_hours` (or when never verified).
4. **Safe Bounded Retries**:
   - Retry only transient transport errors (`UPSTREAM_TIMEOUT`, `UPSTREAM_5XX`) with bounded attempts and `Retry-After` compliance; never retry auth, validation, or bot-protection blocks.
5. **Atomic Exports**:
   - Write CSV and XLSX files to a temporary path (`*.tmp`) in the persistent export directory, flush/close cleanly, verify non-zero integrity, and atomically rename (`os.replace`) before recording the `COMPLETED` export record.
6. **Startup & Restart Recovery**:
   - On application startup, reconcile any orphaned `RUNNING` monitoring runs left by an unclean process exit to `INTERRUPTED` with diagnostic timestamps, and reload persisted enabled schedules from SQLite automatically.
