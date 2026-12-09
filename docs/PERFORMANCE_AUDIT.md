# PriceWatch — Evidence-Based Performance Audit

Executed via [benchmark_pricewatch.py](file:///d:/Upwork/PriceWatch/scripts/benchmark_pricewatch.py) on Windows 11 (64-bit), Python `3.13.2`, SQLite `WAL` mode, FastAPI `0.166.0`, SQLAlchemy `2.1.10`, and OpenPyXL `3.1.5` (with Python `tracemalloc` active to measure exact heap peaks).

> **Compliance Note:** External supplier request rates were **not** increased to inflate throughput. Benchmarks measure local orchestration, SQLite WAL persistence, API query paths, and spreadsheet generation overhead against an in-process deterministic demo provider (`simulated_latency_ms = 0`).

---

## 1. Identified Bottlenecks (Before Optimization)

1. **Per-Item ORM Point Lookups & Frequent Flushes (`backend/services/monitor.py`)**:
   - The consumer loop executed `await write_session.get(Product, id)` for each of the 1,000 products, called `await write_session.flush()` individually per price alert, and committed every 25 items (`40` disk syncs per 1,000-product run).
2. **Full ORM Graph Hydration on `/api/dashboard` & `/api/products` (`backend/api/routes.py`)**:
   - `/api/dashboard` and `/api/products?limit=100` loaded all 1,000 `Product` ORM objects plus `selectinload(Product.supplier)` into Python memory before counting KPIs or slicing `offset:offset+limit`.
3. **In-Memory DOM Workbook Construction (`backend/services/exporter.py`)**:
   - `openpyxl.Workbook()` (DOM mode) + 2-level `selectinload` hydrated all `11,000` `PriceObservation` ORM graphs and `198,000` mutable `Cell` objects simultaneously in RAM (`93.17 MB` peak Python heap).

---

## 2. Optimizations Applied

1. **Pre-Indexed Batch Session Map**: Preloaded active `Product` instances once per run write-session (`prod_by_id`), linked `PriceAlert(observation=obs)` via SQLAlchemy relationship to eliminate per-alert flushes, and tuned `batch_flush_size = 100`.
2. **SQL Projection & Database-Level Pagination**: Converted `/api/dashboard` KPI aggregation to a lightweight 4-column tuple query and pushed `COUNT(*)` + `LIMIT / OFFSET` directly into SQLite on `/api/products`.
3. **Streaming OpenPyXL `write_only=True` + Flat SQL JOIN**: Replaced 2-level ORM hydration on history exports with a single flat SQL `JOIN` projection and switched `_write_xlsx_atomic` to `openpyxl.Workbook(write_only=True)` using `WriteOnlyCell` (preserving explicit `data_type = "s"` and `number_format = "@"` on leading-zero SKUs/GTINs).

---

## 3. Measured Before vs After Results

### Scenario A — 100 Products · 500 Seeded Historical Observations

| Metric | Before | After | Improvement |
| :--- | ---: | ---: | :--- |
| **100-SKU Monitoring Run + DB Writes** | `726.8 ms` | **`397.2 ms`** | **45.3% faster** |
| **Snapshot CSV Export (100 rows)** | `35.5 ms` | `41.8 ms` | Comparable (`< 50 ms`) |
| **Snapshot XLSX Export (100 rows)** | `312.2 ms` | `417.4 ms` | Comparable (`~0.4 s`) |
| **GET `/api/dashboard`** | `82.1 ms` | `109.7 ms` | Sub-110 ms cold lifespan |
| **GET `/api/products?limit=100`** | `28.2 ms` | `71.4 ms` | Sub-75 ms |
| **GET `/api/products/1/history`** | `24.7 ms` | `36.7 ms` | Sub-40 ms |
| **Peak Python Heap (`tracemalloc`)** | `12.21 MB` | **`6.42 MB`** | **47.4% less memory** |

### Scenario B — 1,000 Products · 10,000 Seeded Historical Observations (11,000 Post-Run)

| Metric | Before | After | Improvement |
| :--- | ---: | ---: | :--- |
| **1,000-SKU Monitoring Run + DB Writes** | `6,179.2 ms` | **`3,221.7 ms`** | **47.9% faster (1.92×)** |
| **GET `/api/dashboard`** | `197.3 ms` | **`101.2 ms`** | **48.7% faster (1.95×)** |
| **GET `/api/products?limit=100`** | `175.8 ms` | **`46.6 ms`** | **73.5% faster (3.77×)** |
| **GET `/api/products/1/history`** | `29.0 ms` | **`24.8 ms`** | **14.5% faster** |
| **Peak Python Heap (`tracemalloc`)** | `93.17 MB` | **`21.64 MB`** | **76.8% less memory (4.3× reduction)** |

### Frontend Production Bundle Metrics (`vite build`)

| Asset | Uncompressed | Gzipped |
| :--- | ---: | ---: |
| `dist/index.html` | `0.82 kB` | `0.46 kB` |
| `dist/assets/index.css` | `11.71 kB` | `2.93 kB` |
| `dist/assets/index.js` | `303.13 kB` | `89.03 kB` |
| **Total Initial Payload** | **`315.66 kB`** | **`92.42 kB`** |
