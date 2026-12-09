"""Evidence-based performance benchmark for PriceWatch (100 products, 1,000 products, 10,000 observations)."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import time
import tracemalloc

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database import create_db_engine, create_session_factory, init_db
from backend.domain.statuses import PricingScope, TaxBasis
from backend.main import create_app
from backend.models import PriceObservation, Product, Supplier
from backend.providers.base import ProviderRegistry
from backend.providers.demo_provider import DemoB2BProvider
from backend.services.exporter import ExportService
from backend.services.monitor import MonitoringOrchestrator


async def _seed_scale_dataset(
    session_factory,
    *,
    product_count: int,
    observations_total: int,
) -> float:
    t0 = time.perf_counter()
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        sup = Supplier(
            key="scale_b2b_api",
            name="ScaleBench Authorized B2B API",
            provider_type="demo_b2b_api",
            access_classification="OFFICIAL_API",
            validation_state="VALIDATED",
            requests_per_minute=60_000,  # local in-memory benchmark without external rate sleep
            max_concurrency=16,
            is_demo=True,
        )
        session.add(sup)
        await session.flush()

        products: list[Product] = []
        for i in range(product_count):
            sku = f"{i + 1:08d}"
            base_price = Decimal("25.00") + Decimal(i % 200)
            p = Product(
                supplier_id=sup.id,
                supplier_sku=sku,
                buyer_sku=f"BUY-{i + 1:06d}",
                gtin=f"0400638{i + 1:07d}",
                name=f"Industrial Precision Component #{i + 1:04d} SS316",
                category="Valves & Fittings" if i % 2 == 0 else "Fasteners",
                variants_json='{"grade":"SS316"}',
                pack_quantity=Decimal("10"),
                base_uom="EA",
                reference_quantity=Decimal("50"),
                expected_currency="EUR",
                expected_tax_basis=TaxBasis.EX_TAX.value,
                account_context="CONTRACT-BENCH",
                pricing_scope=PricingScope.CONTRACT_FIXED.value,
                last_verified_price=base_price.quantize(Decimal("0.000001")),
                last_normalized_unit_price=(base_price / Decimal("10")).quantize(Decimal("0.000001")),
                last_comparability_key=(
                    f"{sku}|{{\"grade\":\"ss316\"}}|COUNT:10|tier:50|EX_TAX|EUR|CONTRACT_FIXED:CONTRACT-BENCH"
                ),
                last_verified_at=now - timedelta(hours=2),
                last_attempt_at=now - timedelta(hours=2),
                last_attempt_status="SUCCEEDED",
            )
            products.append(p)
        session.add_all(products)
        await session.flush()

        if observations_total > 0:
            obs_per_prod = max(1, observations_total // product_count)
            obs_batch: list[PriceObservation] = []
            created = 0
            for p in products:
                for step in range(obs_per_prod):
                    if created >= observations_total:
                        break
                    price_val = (Decimal("25.00") + Decimal((p.id + step) % 150)).quantize(Decimal("0.000001"))
                    obs_batch.append(
                        PriceObservation(
                            product_id=p.id,
                            supplier_sku=p.supplier_sku,
                            comparability_key=p.last_comparability_key or "",
                            observed_price=price_val,
                            normalized_unit_price=(price_val / Decimal("10")).quantize(Decimal("0.000001")),
                            currency="EUR",
                            tax_basis="EX_TAX",
                            pack_quantity=Decimal("10"),
                            base_uom="EA",
                            applied_tier_min_qty=Decimal("50"),
                            raw_price_text=f"{price_val} EUR",
                            evidence_snippet='{"bench":true}',
                            observed_at=now - timedelta(days=obs_per_prod - step),
                        )
                    )
                    created += 1
                    if len(obs_batch) >= 2000:
                        session.add_all(obs_batch)
                        await session.flush()
                        obs_batch.clear()
            if obs_batch:
                session.add_all(obs_batch)
        await session.commit()
    return (time.perf_counter() - t0) * 1000.0


async def run_scenario(product_count: int, historical_observations: int) -> dict[str, float | int]:
    tracemalloc.start()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db_path = tmp_dir / f"bench_{product_count}.db"
        export_dir = tmp_dir / "exports"

        engine = create_db_engine(db_path)
        await init_db(engine)
        sf = create_session_factory(engine)

        seed_write_ms = await _seed_scale_dataset(
            sf,
            product_count=product_count,
            observations_total=historical_observations,
        )

        registry = ProviderRegistry()
        registry.register(DemoB2BProvider("demo_b2b_api", simulated_latency_ms=0))
        orchestrator = MonitoringOrchestrator(sf, registry)

        t_mon = time.perf_counter()
        run_res = await orchestrator.execute_run(trigger_source="benchmark")
        monitoring_ms = (time.perf_counter() - t_mon) * 1000.0
        assert run_res.processed_count == product_count

        exporter = ExportService(sf, export_dir)

        t_csv = time.perf_counter()
        await exporter.generate_export(dataset="snapshot", file_format="csv")
        snapshot_csv_ms = (time.perf_counter() - t_csv) * 1000.0

        t_xlsx = time.perf_counter()
        await exporter.generate_export(dataset="snapshot", file_format="xlsx")
        snapshot_xlsx_ms = (time.perf_counter() - t_xlsx) * 1000.0

        history_csv_ms = 0.0
        history_xlsx_ms = 0.0
        if historical_observations > 0:
            t_hcsv = time.perf_counter()
            await exporter.generate_export(dataset="history", file_format="csv")
            history_csv_ms = (time.perf_counter() - t_hcsv) * 1000.0

            t_hxlsx = time.perf_counter()
            await exporter.generate_export(dataset="history", file_format="xlsx")
            history_xlsx_ms = (time.perf_counter() - t_hxlsx) * 1000.0

        await engine.dispose()

        # Measure FastAPI HTTP endpoint latencies against this exact database
        app = create_app(
            db_path=db_path,
            export_dir=export_dir,
            demo_mode=False,
            enable_scheduler_loop=False,
        )
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://bench") as client:
                t_dash = time.perf_counter()
                r_dash = await client.get("/api/dashboard")
                assert r_dash.status_code == 200
                api_dashboard_ms = (time.perf_counter() - t_dash) * 1000.0

                t_prods = time.perf_counter()
                r_prods = await client.get("/api/products?limit=100")
                assert r_prods.status_code == 200
                api_products_ms = (time.perf_counter() - t_prods) * 1000.0

                t_hist = time.perf_counter()
                r_hist = await client.get("/api/products/1/history")
                assert r_hist.status_code == 200
                api_history_ms = (time.perf_counter() - t_hist) * 1000.0

        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        return {
            "products": product_count,
            "seeded_observations": historical_observations,
            "db_seed_write_ms": round(seed_write_ms, 1),
            "monitoring_run_ms": round(monitoring_ms, 1),
            "snapshot_csv_ms": round(snapshot_csv_ms, 1),
            "snapshot_xlsx_ms": round(snapshot_xlsx_ms, 1),
            "history_csv_ms": round(history_csv_ms, 1),
            "history_xlsx_ms": round(history_xlsx_ms, 1),
            "api_dashboard_ms": round(api_dashboard_ms, 1),
            "api_products_100_ms": round(api_products_ms, 1),
            "api_product_history_ms": round(api_history_ms, 1),
            "peak_python_heap_mb": round(peak_bytes / (1024 * 1024), 2),
        }


async def main() -> None:
    results = [
        await run_scenario(100, 500),
        await run_scenario(1000, 10_000),
    ]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
