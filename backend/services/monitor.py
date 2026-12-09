"""Async B2B monitoring run orchestrator enforcing history preservation, circuit breakers, and idempotency."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import json
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from backend.domain.matching import (
    ComparabilitySnapshot,
    ProductSpec,
    compute_comparable_delta,
    evaluate_offer_against_spec,
)
from backend.domain.resilience import (
    AsyncTokenBucketLimiter,
    ProviderCircuitBreaker,
    TRANSIENT_FAILURE_STATUSES,
    redact_secrets,
)
from backend.domain.statuses import PricingScope, RetrievalStatus, RunStatus, TaxBasis
from backend.models import (
    MonitoringRun,
    PriceAlert,
    PriceObservation,
    Product,
    RetrievalAttempt,
    Supplier,
)
from backend.providers.base import ProviderRegistry, ProviderResponse


CATALOG_NON_FATAL_STATUSES = frozenset(
    {
        RetrievalStatus.PRICE_UNAVAILABLE,
        RetrievalStatus.VARIANT_MISMATCH,
        RetrievalStatus.PACK_MISMATCH,
        RetrievalStatus.CURRENCY_MISMATCH,
        RetrievalStatus.AMBIGUOUS_MATCH,
        RetrievalStatus.NOT_FOUND,
    }
)


class DuplicateRunError(RuntimeError):
    """Raised when a monitoring run is already in progress."""


class MonitoringOrchestrator:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        registry: ProviderRegistry,
        *,
        batch_flush_size: int = 100,
    ) -> None:
        self._session_factory = session_factory
        self._registry = registry
        self._batch_flush_size = max(1, batch_flush_size)
        self._run_lock = asyncio.Lock()
        self._active_tasks: dict[int, asyncio.Task[MonitoringRun]] = {}
        self._cancel_events: dict[int, asyncio.Event] = {}
        self._breakers: dict[str, ProviderCircuitBreaker] = {}
        self._limiters: dict[str, AsyncTokenBucketLimiter] = {}

    def get_circuit_snapshot(self, supplier_key: str) -> dict[str, Any]:
        cb = self._breakers.get(supplier_key)
        if cb is None:
            return {"state": "CLOSED", "consecutive_failures": 0, "trip_reason": None}
        return {
            "state": cb.state.value,
            "consecutive_failures": cb.consecutive_failures,
            "trip_reason": cb.trip_reason,
        }

    def reset_circuit(self, supplier_key: str) -> None:
        cb = self._breakers.get(supplier_key)
        if cb is not None:
            cb.reset()

    async def recover_interrupted_runs(self) -> int:
        now = datetime.now(timezone.utc)
        async with self._session_factory() as session:
            result = await session.execute(
                update(MonitoringRun)
                .where(MonitoringRun.status == RunStatus.RUNNING.value)
                .values(
                    status=RunStatus.INTERRUPTED.value,
                    completed_at=now,
                    summary_note="Recovered cleanly on startup after ungraceful process interruption.",
                )
            )
            await session.commit()
            return int(result.rowcount or 0)

    async def start_background_run(
        self,
        *,
        trigger_source: str = "manual",
        supplier_filter_id: int | None = None,
        schedule_id: int | None = None,
        item_delay_ms: int = 0,
    ) -> int:
        run_id, cancel_event = await self._create_locked_run(
            trigger_source=trigger_source,
            supplier_filter_id=supplier_filter_id,
            schedule_id=schedule_id,
        )
        task = asyncio.create_task(
            self._run_pipeline(run_id, cancel_event, supplier_filter_id=supplier_filter_id, item_delay_ms=item_delay_ms)
        )
        self._active_tasks[run_id] = task
        return run_id

    async def execute_run(
        self,
        *,
        trigger_source: str = "manual",
        supplier_filter_id: int | None = None,
        schedule_id: int | None = None,
    ) -> MonitoringRun:
        run_id = await self.start_background_run(
            trigger_source=trigger_source,
            supplier_filter_id=supplier_filter_id,
            schedule_id=schedule_id,
        )
        return await self.wait_for_run(run_id)

    async def wait_for_run(self, run_id: int, timeout: float | None = None) -> MonitoringRun:
        task = self._active_tasks.get(run_id)
        if task is not None:
            if timeout is not None:
                return await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            return await task
        async with self._session_factory() as session:
            run = await session.get(MonitoringRun, run_id)
            if run is None:
                raise KeyError(f"Run {run_id} not found.")
            return run

    async def cancel_run(self, run_id: int) -> bool:
        ev = self._cancel_events.get(run_id)
        if ev is None:
            return False
        ev.set()
        return True

    async def shutdown(self) -> None:
        for ev in list(self._cancel_events.values()):
            ev.set()
        tasks = list(self._active_tasks.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _create_locked_run(
        self,
        *,
        trigger_source: str,
        supplier_filter_id: int | None,
        schedule_id: int | None,
    ) -> tuple[int, asyncio.Event]:
        async with self._run_lock:
            # Clean finished task handles
            for rid, t in list(self._active_tasks.items()):
                if t.done():
                    self._active_tasks.pop(rid, None)
                    self._cancel_events.pop(rid, None)

            if self._active_tasks:
                raise DuplicateRunError("A monitoring run is already in progress.")

            async with self._session_factory() as session:
                existing_running = await session.scalar(
                    select(MonitoringRun.id).where(MonitoringRun.status == RunStatus.RUNNING.value).limit(1)
                )
                if existing_running is not None:
                    raise DuplicateRunError(f"Monitoring run #{existing_running} is already marked RUNNING.")

                stmt = select(Product.id).where(Product.is_archived.is_(False))
                if supplier_filter_id is not None:
                    stmt = stmt.where(Product.supplier_id == supplier_filter_id)
                product_ids = list((await session.scalars(stmt)).all())

                run = MonitoringRun(
                    trigger_source=trigger_source,
                    supplier_filter_id=supplier_filter_id,
                    schedule_id=schedule_id,
                    status=RunStatus.RUNNING.value,
                    total_products=len(product_ids),
                    started_at=datetime.now(timezone.utc),
                )
                session.add(run)
                await session.commit()
                await session.refresh(run)

                cancel_event = asyncio.Event()
                self._cancel_events[run.id] = cancel_event
                return run.id, cancel_event

    async def _run_pipeline(
        self,
        run_id: int,
        cancel_event: asyncio.Event,
        *,
        supplier_filter_id: int | None,
        item_delay_ms: int = 0,
    ) -> MonitoringRun:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(Product)
                    .options(selectinload(Product.supplier))
                    .where(Product.is_archived.is_(False))
                    .order_by(Product.id.asc())
                )
                if supplier_filter_id is not None:
                    stmt = stmt.where(Product.supplier_id == supplier_filter_id)
                products = list((await session.scalars(stmt)).all())

            # Advance demo provider market cycle once per run
            seen_providers: set[int] = set()
            for p in products:
                prov = self._registry.get(p.supplier.provider_type)
                if prov is not None and id(prov) not in seen_providers:
                    seen_providers.add(id(prov))
                    adv = getattr(prov, "advance_market_cycle", None)
                    if callable(adv):
                        adv()

            # Ensure limiters & circuit breakers exist per supplier
            for p in products:
                s = p.supplier
                if s.key not in self._breakers:
                    self._breakers[s.key] = ProviderCircuitBreaker(failure_threshold=4, cooldown_seconds=120.0)
                if s.key not in self._limiters:
                    self._limiters[s.key] = AsyncTokenBucketLimiter(
                        requests_per_minute=s.requests_per_minute,
                        max_concurrency=s.max_concurrency,
                    )

            # Group by supplier so multiple suppliers run concurrently while each supplier respects its own semaphore!
            by_supplier: dict[str, list[Product]] = {}
            for p in products:
                by_supplier.setdefault(p.supplier.key, []).append(p)

            result_queue: asyncio.Queue[tuple[Product, ProviderResponse] | None] = asyncio.Queue()

            async def _fetch_one(prod: Product) -> None:
                if cancel_event.is_set():
                    return
                sup = prod.supplier
                cb = self._breakers[sup.key]
                limiter = self._limiters[sup.key]

                async with limiter.semaphore:
                    if cancel_event.is_set():
                        return
                    if not cb.allow_request():
                        resp = ProviderResponse(
                            status=RetrievalStatus.CIRCUIT_OPEN,
                            http_status=None,
                            latency_ms=0,
                            diagnostic=f"Skipped upstream call: provider circuit breaker OPEN ({cb.trip_reason}).",
                        )
                        await result_queue.put((prod, resp))
                        return

                    provider = self._registry.get(sup.provider_type)
                    if provider is None:
                        resp = ProviderResponse(
                            status=RetrievalStatus.PARSE_ERROR,
                            http_status=None,
                            latency_ms=0,
                            diagnostic=f"No registered provider implementation for '{sup.provider_type}'.",
                        )
                        await result_queue.put((prod, resp))
                        return

                    # Proactive rate-limit acquisition when RPM < 600
                    if sup.requests_per_minute < 600:
                        await limiter.acquire()

                    if item_delay_ms > 0:
                        await asyncio.sleep(item_delay_ms / 1000.0)

                    # Bounded retry for transient 5xx / timeout
                    resp = await provider.fetch_product(prod)
                    if resp.status == RetrievalStatus.RATE_LIMITED and resp.retry_after_seconds:
                        limiter.pause_for(resp.retry_after_seconds)
                    elif resp.status in (RetrievalStatus.UPSTREAM_5XX, RetrievalStatus.UPSTREAM_TIMEOUT) and not cancel_event.is_set():
                        await asyncio.sleep(0.05)
                        resp = await provider.fetch_product(prod)

                    cb.record_outcome(resp.status, resp.diagnostic)
                    await result_queue.put((prod, resp))

            async def _supplier_worker(items: list[Product]) -> None:
                tasks = [asyncio.create_task(_fetch_one(item)) for item in items]
                await asyncio.gather(*tasks)

            async def _producer() -> None:
                await asyncio.gather(*[_supplier_worker(group) for group in by_supplier.values()])
                await result_queue.put(None)

            producer_task = asyncio.create_task(_producer())

            processed = 0
            succeeded = 0
            missing_or_mismatch = 0
            failed = 0
            alerts_created = 0
            pending_in_tx = 0

            async with self._session_factory() as write_session:
                run_obj = await write_session.get(MonitoringRun, run_id)
                assert run_obj is not None
                db_products_stmt = select(Product).where(Product.is_archived.is_(False))
                if supplier_filter_id is not None:
                    db_products_stmt = db_products_stmt.where(Product.supplier_id == supplier_filter_id)
                prod_by_id = {
                    p.id: p for p in (await write_session.scalars(db_products_stmt)).all()
                }

                while True:
                    queued = await result_queue.get()
                    if queued is None:
                        break
                    prod_snapshot, resp = queued
                    now = datetime.now(timezone.utc)

                    prod_db = prod_by_id.get(prod_snapshot.id)
                    if prod_db is None:
                        continue

                    final_status = resp.status
                    final_diag = redact_secrets(resp.diagnostic) if resp.diagnostic else None
                    observed_price_for_attempt: Decimal | None = None

                    if resp.status == RetrievalStatus.SUCCEEDED:
                        spec = self._build_spec(prod_db)
                        verdict = evaluate_offer_against_spec(spec, resp.candidates)
                        final_status = verdict.status
                        if verdict.diagnostic:
                            final_diag = redact_secrets(verdict.diagnostic)

                        if verdict.status == RetrievalStatus.SUCCEEDED and verdict.effective_pack_price is not None:
                            assert verdict.normalized_unit_price is not None
                            assert verdict.applied_tier_min_qty is not None
                            assert verdict.comparability_key is not None
                            observed_price_for_attempt = verdict.effective_pack_price

                            delta_abs: Decimal | None = None
                            delta_pct: Decimal | None = None
                            prev_price: Decimal | None = None

                            if (
                                prod_db.last_verified_price is not None
                                and prod_db.last_comparability_key == verdict.comparability_key
                            ):
                                prev_price = prod_db.last_verified_price
                                delta_abs, delta_pct = compute_comparable_delta(
                                    ComparabilitySnapshot(
                                        comparability_key=prod_db.last_comparability_key,
                                        price=prod_db.last_verified_price,
                                        currency=prod_db.expected_currency,
                                    ),
                                    ComparabilitySnapshot(
                                        comparability_key=verdict.comparability_key,
                                        price=verdict.effective_pack_price,
                                        currency=prod_db.expected_currency,
                                    ),
                                )

                            cand = verdict.matched_candidate
                            obs = PriceObservation(
                                product_id=prod_db.id,
                                run_id=run_id,
                                supplier_sku=prod_db.supplier_sku,
                                comparability_key=verdict.comparability_key,
                                observed_price=verdict.effective_pack_price,
                                normalized_unit_price=verdict.normalized_unit_price,
                                currency=prod_db.expected_currency,
                                tax_basis=prod_db.expected_tax_basis,
                                pack_quantity=prod_db.pack_quantity,
                                base_uom=prod_db.base_uom,
                                applied_tier_min_qty=verdict.applied_tier_min_qty,
                                moq=cand.moq if cand else Decimal("1"),
                                in_stock=cand.in_stock if cand else True,
                                delta_abs=delta_abs,
                                delta_pct=delta_pct,
                                raw_price_text=resp.raw_price_text or (cand.raw_price_text if cand else None),
                                evidence_snippet=redact_secrets(cand.evidence_snippet if cand else None),
                                observed_at=now,
                            )
                            write_session.add(obs)

                            # Update verified product snapshot ONLY on comparable SUCCEEDED observation!
                            if prev_price is not None:
                                prod_db.previous_verified_price = prev_price
                            prod_db.last_verified_price = verdict.effective_pack_price
                            prod_db.last_normalized_unit_price = verdict.normalized_unit_price
                            prod_db.last_comparability_key = verdict.comparability_key
                            prod_db.last_delta_abs = delta_abs
                            prod_db.last_delta_pct = delta_pct
                            prod_db.last_verified_at = now

                            # Create price alert ONLY when comparable verified delta exceeds threshold
                            if (
                                prev_price is not None
                                and delta_abs is not None
                                and delta_pct is not None
                                and abs(delta_pct) >= prod_db.alert_threshold_pct
                            ):
                                write_session.add(
                                    PriceAlert(
                                        product_id=prod_db.id,
                                        observation=obs,
                                        run_id=run_id,
                                        direction="INCREASE" if delta_abs > Decimal("0") else "DECREASE",
                                        previous_price=prev_price,
                                        new_price=verdict.effective_pack_price,
                                        currency=prod_db.expected_currency,
                                        delta_abs=delta_abs,
                                        delta_pct=delta_pct,
                                        created_at=now,
                                    )
                                )
                                alerts_created += 1

                    # Always append operational RetrievalAttempt audit row
                    write_session.add(
                        RetrievalAttempt(
                            run_id=run_id,
                            product_id=prod_db.id,
                            supplier_id=prod_db.supplier_id,
                            status=final_status.value,
                            http_status=resp.http_status,
                            latency_ms=resp.latency_ms,
                            observed_price=observed_price_for_attempt,
                            currency=prod_db.expected_currency if observed_price_for_attempt is not None else None,
                            raw_price_text=resp.raw_price_text,
                            diagnostic_message=final_diag,
                            attempted_at=now,
                        )
                    )

                    # Update attempt status WITHOUT touching last_verified_price when non-SUCCEEDED!
                    prod_db.last_attempt_at = now
                    prod_db.last_attempt_status = final_status.value
                    prod_db.last_diagnostic = final_diag

                    processed += 1
                    if final_status == RetrievalStatus.SUCCEEDED:
                        succeeded += 1
                    elif final_status in CATALOG_NON_FATAL_STATUSES:
                        missing_or_mismatch += 1
                    else:
                        failed += 1

                    run_obj.processed_count = processed
                    run_obj.succeeded_count = succeeded
                    run_obj.missing_or_mismatch_count = missing_or_mismatch
                    run_obj.failed_count = failed
                    run_obj.alerts_created_count = alerts_created

                    pending_in_tx += 1
                    effective_flush = 2 if item_delay_ms > 0 else self._batch_flush_size
                    if pending_in_tx >= effective_flush or cancel_event.is_set():
                        await write_session.commit()
                        pending_in_tx = 0

                await producer_task

                end_now = datetime.now(timezone.utc)
                run_obj.completed_at = end_now
                if cancel_event.is_set():
                    run_obj.status = RunStatus.CANCELLED.value
                    run_obj.summary_note = (
                        f"Cancelled cooperatively after {processed}/{run_obj.total_products} products; "
                        f"{succeeded} verified observations preserved."
                    )
                elif failed > 0 or missing_or_mismatch > 0:
                    run_obj.status = RunStatus.COMPLETED_WITH_ISSUES.value
                    run_obj.summary_note = (
                        f"{succeeded} verified, {missing_or_mismatch} missing/mismatch quarantined, "
                        f"{failed} upstream/access failures safely isolated."
                    )
                else:
                    run_obj.status = RunStatus.COMPLETED.value
                    run_obj.summary_note = f"All {succeeded} tracked products verified cleanly."

                await write_session.commit()
                await write_session.refresh(run_obj)
                return run_obj
        finally:
            self._active_tasks.pop(run_id, None)
            self._cancel_events.pop(run_id, None)

    @staticmethod
    def _build_spec(product: Product) -> ProductSpec:
        try:
            variants = json.loads(product.variants_json or "{}")
            clean_variants = {str(k): str(v) for k, v in variants.items()} if isinstance(variants, dict) else {}
        except json.JSONDecodeError:
            clean_variants = {}
        return ProductSpec(
            supplier_sku=product.supplier_sku,
            expected_variants=clean_variants,
            pack_quantity=product.pack_quantity,
            base_uom=product.base_uom,
            reference_quantity=product.reference_quantity,
            expected_currency=product.expected_currency,
            expected_tax_basis=TaxBasis(product.expected_tax_basis),
            account_context=product.account_context,
            pricing_scope=PricingScope(product.pricing_scope),
        )
