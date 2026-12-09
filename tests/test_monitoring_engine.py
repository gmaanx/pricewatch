"""RED-first TDD suite for monitoring orchestration, history preservation, overlap lock, cancellation, and recovery."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import pytest

from backend.database import create_db_engine, create_session_factory, init_db
from backend.domain.statuses import PricingScope, RetrievalStatus, RunStatus, TaxBasis
from backend.models import MonitoringRun, PriceAlert, PriceObservation, Product, RetrievalAttempt, Supplier
from backend.providers.base import ProviderRegistry, ProviderResponse
from backend.domain.matching import OfferCandidate
from backend.services.monitor import DuplicateRunError, MonitoringOrchestrator


class StubProvider:
    def __init__(self, provider_key: str = "stub_api", delay_s: float = 0.0) -> None:
        self.provider_key = provider_key
        self.delay_s = delay_s
        self.responses: dict[str, ProviderResponse] = {}
        self.calls: list[str] = []

    async def fetch_product(self, product: Product) -> ProviderResponse:
        self.calls.append(product.supplier_sku)
        if self.delay_s > 0:
            await asyncio.sleep(self.delay_s)
        return self.responses[product.supplier_sku]


@pytest.fixture
async def db_env(tmp_path: Path):
    db_file = tmp_path / "test_pricewatch.db"
    engine = create_db_engine(db_file)
    await init_db(engine)
    session_factory = create_session_factory(engine)
    yield session_factory
    await engine.dispose()


class TestMonitoringReliability:
    async def test_failed_retrievals_never_overwrite_last_verified_price_or_emit_alerts(self, db_env) -> None:
        stub = StubProvider()
        registry = ProviderRegistry()
        registry.register(stub)

        async with db_env() as session:
            sup = Supplier(
                key="stub_api",
                name="EuroValve Industrial API",
                provider_type="stub_api",
                access_classification="OFFICIAL_API",
                validation_state="VALIDATED",
                requests_per_minute=600,
                max_concurrency=4,
            )
            session.add(sup)
            await session.flush()

            prod = Product(
                supplier_id=sup.id,
                supplier_sku="00048210",
                buyer_sku="BV-0048",
                name="DN25 Ball Valve 24V SS316",
                gtin="04006381333931",
                category="Valves",
                pack_quantity=Decimal("10"),
                base_uom="EA",
                reference_quantity=Decimal("10"),
                expected_currency="EUR",
                expected_tax_basis=TaxBasis.EX_TAX.value,
                account_context="PUBLIC",
                pricing_scope=PricingScope.PUBLIC_LIST.value,
                variants_json='{"material":"SS316","voltage":"24V"}',
                freshness_sla_hours=24,
            )
            session.add(prod)
            await session.commit()
            product_id = prod.id

        orchestrator = MonitoringOrchestrator(db_env, registry)

        # Run 1: Verified initial observation (150.00 EUR)
        stub.responses["00048210"] = ProviderResponse(
            status=RetrievalStatus.SUCCEEDED,
            candidates=[
                OfferCandidate(
                    supplier_sku="00048210",
                    unit_or_pack_price=Decimal("150.00"),
                    currency="EUR",
                    tax_basis=TaxBasis.EX_TAX,
                    pack_quantity=Decimal("10"),
                    base_uom="EA",
                    variants={"voltage": "24V", "material": "SS316"},
                    raw_price_text="150,00 €",
                    evidence_snippet='{"sku":"00048210","price":"150.00"}',
                )
            ],
            latency_ms=12,
        )
        run1 = await orchestrator.execute_run(trigger_source="manual")
        assert run1.status == RunStatus.COMPLETED.value
        assert run1.succeeded_count == 1

        # Run 2: Upstream 503 failure -> MUST NOT overwrite 150.00 EUR or trigger price alert!
        stub.responses["00048210"] = ProviderResponse(
            status=RetrievalStatus.UPSTREAM_5XX,
            candidates=[],
            latency_ms=45,
            diagnostic="HTTP 503 Service Unavailable",
        )
        run2 = await orchestrator.execute_run(trigger_source="manual")
        assert run2.status == RunStatus.COMPLETED_WITH_ISSUES.value
        assert run2.failed_count == 1

        # Run 3: Missing POA price -> MUST NOT overwrite 150.00 EUR with 0.00!
        stub.responses["00048210"] = ProviderResponse(
            status=RetrievalStatus.PRICE_UNAVAILABLE,
            candidates=[],
            latency_ms=18,
            diagnostic="Call for quote (POA)",
        )
        run3 = await orchestrator.execute_run(trigger_source="manual")
        assert run3.missing_or_mismatch_count == 1

        async with db_env() as session:
            refreshed = await session.get(Product, product_id)
            assert refreshed is not None
            assert refreshed.last_verified_price == Decimal("150.000000")
            assert refreshed.last_attempt_status == RetrievalStatus.PRICE_UNAVAILABLE.value

            from sqlalchemy import select, func
            obs_count = await session.scalar(select(func.count(PriceObservation.id)))
            att_count = await session.scalar(select(func.count(RetrievalAttempt.id)))
            alert_count = await session.scalar(select(func.count(PriceAlert.id)))
            assert obs_count == 1  # Append-only valid observation
            assert att_count == 3  # All 3 retrieval attempts audited
            assert alert_count == 0  # Zero false alerts from failed/missing retrievals!

    async def test_circuit_breaker_halts_provider_immediately_on_cloudflare_block(self, db_env) -> None:
        stub = StubProvider()
        registry = ProviderRegistry()
        registry.register(stub)

        async with db_env() as session:
            sup = Supplier(
                key="stub_api",
                name="Protected Portal",
                provider_type="stub_api",
                access_classification="UNVERIFIED_PORTAL",
                validation_state="UNVALIDATED",
                requests_per_minute=600,
                max_concurrency=1,  # deterministic sequential check
            )
            session.add(sup)
            await session.flush()
            for idx in range(3):
                session.add(
                    Product(
                        supplier_id=sup.id,
                        supplier_sku=f"00{idx}",
                        name=f"Item {idx}",
                        pack_quantity=Decimal("1"),
                        base_uom="EA",
                        reference_quantity=Decimal("1"),
                        expected_currency="EUR",
                        expected_tax_basis=TaxBasis.EX_TAX.value,
                    )
                )
            await session.commit()

        stub.responses["000"] = ProviderResponse(
            status=RetrievalStatus.BOT_PROTECTION_BLOCKED,
            candidates=[],
            latency_ms=20,
            diagnostic="HTTP 403 cf-mitigated challenge detected — safe shutdown.",
        )
        stub.responses["001"] = ProviderResponse(status=RetrievalStatus.SUCCEEDED, candidates=[], latency_ms=5)
        stub.responses["002"] = ProviderResponse(status=RetrievalStatus.SUCCEEDED, candidates=[], latency_ms=5)

        orchestrator = MonitoringOrchestrator(db_env, registry)
        run = await orchestrator.execute_run(trigger_source="manual")
        assert run.failed_count == 3
        # Only the first SKU hit the network; remaining 2 fast-failed via CIRCUIT_OPEN!
        assert stub.calls == ["000"]

    async def test_prevents_overlapping_runs_and_supports_cooperative_cancellation(self, db_env) -> None:
        stub = StubProvider(delay_s=0.08)
        registry = ProviderRegistry()
        registry.register(stub)

        async with db_env() as session:
            sup = Supplier(
                key="stub_api",
                name="Slow Feed",
                provider_type="stub_api",
                access_classification="OFFICIAL_API",
                validation_state="VALIDATED",
                requests_per_minute=600,
                max_concurrency=1,
            )
            session.add(sup)
            await session.flush()
            for idx in range(6):
                sku = f"SKU-{idx:03d}"
                stub.responses[sku] = ProviderResponse(
                    status=RetrievalStatus.SUCCEEDED,
                    candidates=[
                        OfferCandidate(
                            supplier_sku=sku,
                            unit_or_pack_price=Decimal("20.00"),
                            currency="EUR",
                            tax_basis=TaxBasis.EX_TAX,
                            pack_quantity=Decimal("1"),
                            base_uom="EA",
                        )
                    ],
                    latency_ms=80,
                )
                session.add(
                    Product(
                        supplier_id=sup.id,
                        supplier_sku=sku,
                        name=f"Slow Item {idx}",
                        pack_quantity=Decimal("1"),
                        base_uom="EA",
                        reference_quantity=Decimal("1"),
                        expected_currency="EUR",
                        expected_tax_basis=TaxBasis.EX_TAX.value,
                    )
                )
            await session.commit()

        orchestrator = MonitoringOrchestrator(db_env, registry)
        run_id = await orchestrator.start_background_run(trigger_source="manual")

        # Overlapping run must be blocked!
        with pytest.raises(DuplicateRunError):
            await orchestrator.start_background_run(trigger_source="manual")

        await asyncio.sleep(0.12)
        cancelled = await orchestrator.cancel_run(run_id)
        assert cancelled is True
        finished = await orchestrator.wait_for_run(run_id, timeout=3.0)
        assert finished.status == RunStatus.CANCELLED.value
        assert 1 <= finished.processed_count < 6

    async def test_soft_archive_preserves_historical_observations_and_startup_recovery_cleans_orphans(self, db_env) -> None:
        stub = StubProvider()
        registry = ProviderRegistry()
        registry.register(stub)

        async with db_env() as session:
            sup = Supplier(
                key="stub_api",
                name="Archive Test Supplier",
                provider_type="stub_api",
                access_classification="OFFICIAL_API",
                validation_state="VALIDATED",
            )
            session.add(sup)
            await session.flush()
            prod = Product(
                supplier_id=sup.id,
                supplier_sku="00991",
                name="Archived Bearing",
                pack_quantity=Decimal("1"),
                base_uom="EA",
                reference_quantity=Decimal("1"),
                expected_currency="EUR",
                expected_tax_basis=TaxBasis.EX_TAX.value,
            )
            orphan_run = MonitoringRun(
                trigger_source="scheduler",
                status=RunStatus.RUNNING.value,
                total_products=5,
                processed_count=2,
                started_at=datetime.now(timezone.utc) - timedelta(minutes=30),
            )
            session.add_all([prod, orphan_run])
            await session.commit()
            prod_id = prod.id
            orphan_id = orphan_run.id

        stub.responses["00991"] = ProviderResponse(
            status=RetrievalStatus.SUCCEEDED,
            candidates=[
                OfferCandidate(
                    supplier_sku="00991",
                    unit_or_pack_price=Decimal("44.90"),
                    currency="EUR",
                    tax_basis=TaxBasis.EX_TAX,
                    pack_quantity=Decimal("1"),
                    base_uom="EA",
                )
            ],
            latency_ms=8,
        )

        orchestrator = MonitoringOrchestrator(db_env, registry)
        recovered_count = await orchestrator.recover_interrupted_runs()
        assert recovered_count == 1

        await orchestrator.execute_run(trigger_source="manual")

        async with db_env() as session:
            orphan = await session.get(MonitoringRun, orphan_id)
            assert orphan is not None
            assert orphan.status == RunStatus.INTERRUPTED.value

            p = await session.get(Product, prod_id)
            assert p is not None
            p.is_archived = True
            await session.commit()

        # Run after archiving should check 0 active products while preserving existing observation
        run_after_archive = await orchestrator.execute_run(trigger_source="manual")
        assert run_after_archive.total_products == 0

        async with db_env() as session:
            from sqlalchemy import select, func
            obs_count = await session.scalar(
                select(func.count(PriceObservation.id)).where(PriceObservation.product_id == prod_id)
            )
            assert obs_count == 1
