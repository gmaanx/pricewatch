"""REST API routes for PriceWatch B2B monitoring, imports, schedules, diagnostics, and exports."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from backend.models import (
    ExportJob,
    MonitoringRun,
    MonitoringSchedule,
    PriceAlert,
    PriceObservation,
    Product,
    RetrievalAttempt,
    Supplier,
)
from backend.providers.diagnostics import build_supplier_diagnostic, generate_feasibility_report_markdown
from backend.schemas import (
    CsvImportBody,
    ExportCreateRequest,
    FeasibilityReportRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
    ScheduleCreateRequest,
    ScheduleUpdateRequest,
    StartRunRequest,
    serialize_decimal,
    serialize_dt,
    serialize_product,
)
from backend.services.monitor import DuplicateRunError
from backend.services.seed import ensure_demo_seed

router = APIRouter(prefix="/api")


def _serialize_run(run: MonitoringRun) -> dict[str, Any]:
    duration_ms: int | None = None
    if run.started_at and run.completed_at:
        duration_ms = max(1, int((run.completed_at - run.started_at).total_seconds() * 1000))
    return {
        "id": run.id,
        "trigger_source": run.trigger_source,
        "supplier_filter_id": run.supplier_filter_id,
        "schedule_id": run.schedule_id,
        "status": run.status,
        "total_products": run.total_products,
        "processed_count": run.processed_count,
        "succeeded_count": run.succeeded_count,
        "missing_or_mismatch_count": run.missing_or_mismatch_count,
        "failed_count": run.failed_count,
        "alerts_created_count": run.alerts_created_count,
        "started_at": serialize_dt(run.started_at),
        "completed_at": serialize_dt(run.completed_at),
        "duration_ms": duration_ms,
        "summary_note": run.summary_note,
    }


@router.get("/health")
async def get_health(request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    scheduler = request.app.state.scheduler
    async with session_factory() as session:
        active_products = await session.scalar(
            select(func.count(Product.id)).where(Product.is_archived.is_(False))
        ) or 0
    return {
        "status": "ok",
        "demo_mode": bool(request.app.state.demo_mode),
        "sqlite_wal": True,
        "scheduler_running": scheduler.is_running,
        "active_products": int(active_products),
    }


@router.get("/suppliers")
async def list_suppliers(request: Request) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    orchestrator = request.app.state.orchestrator
    async with session_factory() as session:
        suppliers = list((await session.scalars(select(Supplier).order_by(Supplier.id.asc()))).all())
    return [build_supplier_diagnostic(s, orchestrator.get_circuit_snapshot(s.key)) for s in suppliers]


@router.get("/dashboard")
async def get_dashboard(request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    orchestrator = request.app.state.orchestrator
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        kpi_rows = (
            await session.execute(
                select(
                    Product.last_verified_price,
                    Product.last_verified_at,
                    Product.freshness_sla_hours,
                    Product.last_attempt_status,
                ).where(Product.is_archived.is_(False))
            )
        ).all()
        suppliers = list((await session.scalars(select(Supplier).order_by(Supplier.id.asc()))).all())
        total_obs = await session.scalar(select(func.count(PriceObservation.id))) or 0

        recent_runs = list(
            (await session.scalars(select(MonitoringRun).order_by(MonitoringRun.id.desc()).limit(6))).all()
        )
        recent_alerts_rows = list(
            (
                await session.scalars(
                    select(PriceAlert).order_by(PriceAlert.created_at.desc(), PriceAlert.id.desc()).limit(8)
                )
            ).all()
        )
        alert_pids = {a.product_id for a in recent_alerts_rows}
        prod_by_id: dict[int, Product] = {}
        if alert_pids:
            extra_prods = list(
                (
                    await session.scalars(
                        select(Product).options(selectinload(Product.supplier)).where(Product.id.in_(alert_pids))
                    )
                ).all()
            )
            prod_by_id = {ep.id: ep for ep in extra_prods}

    verified_count = 0
    verified_fresh = 0
    stale_count = 0
    issue_count = 0
    for ver_price, ver_at, sla_h, att_status in kpi_rows:
        if ver_price is not None:
            verified_count += 1
        is_stale = True if ver_at is None else (now - ver_at).total_seconds() > (sla_h * 3600)
        if is_stale:
            stale_count += 1
        if att_status == "SUCCEEDED" and not is_stale:
            verified_fresh += 1
        if att_status and att_status != "SUCCEEDED":
            issue_count += 1

    alerts_out = []
    for a in recent_alerts_rows:
        pr = prod_by_id.get(a.product_id)
        alerts_out.append(
            {
                "id": a.id,
                "product_id": a.product_id,
                "supplier_sku": pr.supplier_sku if pr else "",
                "product_name": pr.name if pr else f"Product #{a.product_id}",
                "supplier_name": pr.supplier.name if pr and pr.supplier else "",
                "direction": a.direction,
                "previous_price": serialize_decimal(a.previous_price),
                "new_price": serialize_decimal(a.new_price),
                "currency": a.currency,
                "delta_abs": serialize_decimal(a.delta_abs),
                "delta_pct": serialize_decimal(a.delta_pct, scale=2),
                "created_at": serialize_dt(a.created_at),
            }
        )

    return {
        "demo_mode": bool(request.app.state.demo_mode),
        "kpis": {
            "active_products": len(kpi_rows),
            "verified_products": verified_count,
            "verified_fresh_products": verified_fresh,
            "stale_products": stale_count,
            "issue_products": issue_count,
            "total_observations": int(total_obs),
            "recent_alerts_count": len(alerts_out),
        },
        "recent_alerts": alerts_out,
        "recent_runs": [_serialize_run(r) for r in recent_runs],
        "suppliers": [build_supplier_diagnostic(s, orchestrator.get_circuit_snapshot(s.key)) for s in suppliers],
    }


@router.get("/products")
async def list_products(
    request: Request,
    q: str | None = Query(default=None),
    supplier_id: int | None = Query(default=None),
    status_filter: str = Query(default="ACTIVE"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        stmt = select(Product).options(selectinload(Product.supplier))
        sf = status_filter.upper().strip()
        if sf == "ARCHIVED":
            stmt = stmt.where(Product.is_archived.is_(True))
        elif sf != "ALL":
            stmt = stmt.where(Product.is_archived.is_(False))

        if supplier_id is not None:
            stmt = stmt.where(Product.supplier_id == supplier_id)

        if q and q.strip():
            term = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Product.supplier_sku.ilike(term),
                    Product.buyer_sku.ilike(term),
                    Product.gtin.ilike(term),
                    Product.name.ilike(term),
                    Product.category.ilike(term),
                )
            )

        if sf == "ISSUES":
            stmt = stmt.where(Product.last_attempt_status.is_not(None), Product.last_attempt_status != "SUCCEEDED")
        elif sf == "VERIFIED":
            stmt = stmt.where(Product.last_attempt_status == "SUCCEEDED")

        if sf != "STALE":
            count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
            total = int((await session.scalar(count_stmt)) or 0)
            paged_rows = list(
                (await session.scalars(stmt.order_by(Product.supplier_sku.asc()).limit(limit).offset(offset))).all()
            )
            return {
                "total": total,
                "limit": limit,
                "offset": offset,
                "items": [serialize_product(p, now) for p in paged_rows],
            }

        all_matching = list((await session.scalars(stmt.order_by(Product.supplier_sku.asc()))).all())

    serialized = [serialize_product(p, now) for p in all_matching]
    serialized = [item for item in serialized if item["is_stale"]]
    total = len(serialized)
    sliced = serialized[offset : offset + limit]
    return {"total": total, "limit": limit, "offset": offset, "items": sliced}


@router.post("/products", status_code=201)
async def create_product(body: ProductCreateRequest, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        sup = await session.get(Supplier, body.supplier_id)
        if sup is None:
            raise HTTPException(status_code=404, detail=f"Supplier #{body.supplier_id} not found.")

        dup = await session.scalar(
            select(Product.id).where(
                Product.supplier_id == body.supplier_id,
                Product.supplier_sku == body.supplier_sku,
                Product.account_context == body.account_context,
            )
        )
        if dup is not None:
            raise HTTPException(
                status_code=409,
                detail=f"SKU '{body.supplier_sku}' already exists for supplier '{sup.name}' ({body.account_context}).",
            )

        prod = Product(
            supplier_id=body.supplier_id,
            supplier_sku=body.supplier_sku,
            buyer_sku=body.buyer_sku,
            gtin=body.gtin,
            mpn=body.mpn,
            name=body.name,
            category=body.category,
            target_url=body.target_url,
            variants_json=json.dumps(body.variants, sort_keys=True),
            pack_quantity=body.pack_quantity,
            base_uom=body.base_uom.strip().upper(),
            reference_quantity=body.reference_quantity,
            expected_currency=body.expected_currency,
            expected_tax_basis=body.expected_tax_basis,
            account_context=body.account_context,
            pricing_scope=body.pricing_scope,
            freshness_sla_hours=body.freshness_sla_hours,
            alert_threshold_pct=body.alert_threshold_pct,
        )
        session.add(prod)
        await session.commit()
        loaded = await session.scalar(
            select(Product).options(selectinload(Product.supplier)).where(Product.id == prod.id)
        )
        return serialize_product(loaded, now)


@router.patch("/products/{product_id}")
async def update_product(product_id: int, body: ProductUpdateRequest, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        prod = await session.scalar(
            select(Product).options(selectinload(Product.supplier)).where(Product.id == product_id)
        )
        if prod is None:
            raise HTTPException(status_code=404, detail=f"Product #{product_id} not found.")

        updates = body.model_dump(exclude_unset=True)
        if "variants" in updates and updates["variants"] is not None:
            prod.variants_json = json.dumps(updates.pop("variants"), sort_keys=True)
        if "base_uom" in updates and updates["base_uom"] is not None:
            updates["base_uom"] = updates["base_uom"].strip().upper()
        if "expected_currency" in updates and updates["expected_currency"] is not None:
            updates["expected_currency"] = updates["expected_currency"].strip().upper()

        for k, val in updates.items():
            setattr(prod, k, val)

        await session.commit()
        await session.refresh(prod)
        return serialize_product(prod, now)


@router.get("/products/{product_id}/history")
async def get_product_history(product_id: int, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        prod = await session.scalar(
            select(Product).options(selectinload(Product.supplier)).where(Product.id == product_id)
        )
        if prod is None:
            raise HTTPException(status_code=404, detail=f"Product #{product_id} not found.")

        observations = list(
            (
                await session.scalars(
                    select(PriceObservation)
                    .where(PriceObservation.product_id == product_id)
                    .order_by(PriceObservation.observed_at.asc(), PriceObservation.id.asc())
                    .limit(180)
                )
            ).all()
        )
        attempts = list(
            (
                await session.scalars(
                    select(RetrievalAttempt)
                    .where(RetrievalAttempt.product_id == product_id)
                    .order_by(RetrievalAttempt.attempted_at.desc(), RetrievalAttempt.id.desc())
                    .limit(40)
                )
            ).all()
        )

    return {
        "product": serialize_product(prod, now),
        "observations": [
            {
                "id": o.id,
                "run_id": o.run_id,
                "comparability_key": o.comparability_key,
                "observed_price": serialize_decimal(o.observed_price),
                "normalized_unit_price": serialize_decimal(o.normalized_unit_price),
                "currency": o.currency,
                "tax_basis": o.tax_basis,
                "pack_quantity": serialize_decimal(o.pack_quantity),
                "base_uom": o.base_uom,
                "applied_tier_min_qty": serialize_decimal(o.applied_tier_min_qty),
                "delta_abs": serialize_decimal(o.delta_abs),
                "delta_pct": serialize_decimal(o.delta_pct, scale=2),
                "raw_price_text": o.raw_price_text,
                "evidence_snippet": o.evidence_snippet,
                "observed_at": serialize_dt(o.observed_at),
            }
            for o in observations
        ],
        "attempts": [
            {
                "id": a.id,
                "run_id": a.run_id,
                "status": a.status,
                "http_status": a.http_status,
                "latency_ms": a.latency_ms,
                "observed_price": serialize_decimal(a.observed_price),
                "currency": a.currency,
                "raw_price_text": a.raw_price_text,
                "diagnostic_message": a.diagnostic_message,
                "attempted_at": serialize_dt(a.attempted_at),
            }
            for a in attempts
        ],
    }


@router.post("/products/import/preview")
async def preview_csv_import(body: CsvImportBody, request: Request) -> dict[str, Any]:
    importer = request.app.state.csv_importer
    return await importer.preview_csv(body.csv_text)


@router.post("/products/import/preview-file")
async def preview_csv_file(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(status_code=413, detail="CSV file exceeds 2 MB limit.")
    text = raw.decode("utf-8-sig", errors="replace")
    return await request.app.state.csv_importer.preview_csv(text)


@router.post("/products/import/commit")
async def commit_csv_import(body: CsvImportBody, request: Request) -> dict[str, Any]:
    importer = request.app.state.csv_importer
    return await importer.commit_csv(body.csv_text)


@router.post("/runs", status_code=201)
async def start_monitoring_run(body: StartRunRequest, request: Request) -> dict[str, Any]:
    orchestrator = request.app.state.orchestrator
    session_factory = request.app.state.session_factory
    try:
        run_id = await orchestrator.start_background_run(
            trigger_source=body.trigger_source,
            supplier_filter_id=body.supplier_filter_id,
            item_delay_ms=body.item_delay_ms,
        )
    except DuplicateRunError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    async with session_factory() as session:
        run = await session.get(MonitoringRun, run_id)
        assert run is not None
        return _serialize_run(run)


@router.get("/runs")
async def list_monitoring_runs(request: Request, limit: int = Query(default=25, ge=1, le=100)) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        runs = list(
            (await session.scalars(select(MonitoringRun).order_by(MonitoringRun.id.desc()).limit(limit))).all()
        )
    return [_serialize_run(r) for r in runs]


@router.get("/runs/{run_id}")
async def get_monitoring_run_detail(run_id: int, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        run = await session.get(MonitoringRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Monitoring run #{run_id} not found.")
        attempts = list(
            (
                await session.scalars(
                    select(RetrievalAttempt)
                    .options(selectinload(RetrievalAttempt.product).selectinload(Product.supplier))
                    .where(RetrievalAttempt.run_id == run_id)
                    .order_by(RetrievalAttempt.id.asc())
                )
            ).all()
        )
    return {
        "run": _serialize_run(run),
        "attempts": [
            {
                "id": a.id,
                "product_id": a.product_id,
                "supplier_sku": a.product.supplier_sku if a.product else "",
                "product_name": a.product.name if a.product else "",
                "supplier_name": a.product.supplier.name if a.product and a.product.supplier else "",
                "status": a.status,
                "http_status": a.http_status,
                "latency_ms": a.latency_ms,
                "observed_price": serialize_decimal(a.observed_price),
                "last_verified_price": serialize_decimal(a.product.last_verified_price) if a.product else None,
                "currency": a.currency or (a.product.expected_currency if a.product else None),
                "raw_price_text": a.raw_price_text,
                "diagnostic_message": a.diagnostic_message,
                "attempted_at": serialize_dt(a.attempted_at),
            }
            for a in attempts
        ],
    }


@router.post("/runs/{run_id}/cancel")
async def cancel_monitoring_run(run_id: int, request: Request) -> dict[str, Any]:
    orchestrator = request.app.state.orchestrator
    cancelled = await orchestrator.cancel_run(run_id)
    return {"run_id": run_id, "cancel_requested": cancelled}


@router.get("/schedules")
async def list_schedules(request: Request) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        schedules = list(
            (await session.scalars(select(MonitoringSchedule).order_by(MonitoringSchedule.id.asc()))).all()
        )
        suppliers = {s.id: s.name for s in (await session.scalars(select(Supplier))).all()}

    return [
        {
            "id": sc.id,
            "name": sc.name,
            "interval_minutes": sc.interval_minutes,
            "supplier_filter_id": sc.supplier_filter_id,
            "supplier_name": suppliers.get(sc.supplier_filter_id, "All Active Suppliers")
            if sc.supplier_filter_id
            else "All Active Suppliers",
            "is_enabled": sc.is_enabled,
            "last_run_at": serialize_dt(sc.last_run_at),
            "next_run_at": serialize_dt(sc.next_run_at),
            "last_run_status": sc.last_run_status,
        }
        for sc in schedules
    ]


@router.post("/schedules", status_code=201)
async def create_schedule(body: ScheduleCreateRequest, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        sc = MonitoringSchedule(
            name=body.name.strip(),
            interval_minutes=body.interval_minutes,
            supplier_filter_id=body.supplier_filter_id,
            is_enabled=body.is_enabled,
            next_run_at=now + timedelta(minutes=body.interval_minutes),
        )
        session.add(sc)
        await session.commit()
        await session.refresh(sc)
        sup_name = "All Active Suppliers"
        if sc.supplier_filter_id:
            sup = await session.get(Supplier, sc.supplier_filter_id)
            sup_name = sup.name if sup else "Filtered Supplier"
    return {
        "id": sc.id,
        "name": sc.name,
        "interval_minutes": sc.interval_minutes,
        "supplier_filter_id": sc.supplier_filter_id,
        "supplier_name": sup_name,
        "is_enabled": sc.is_enabled,
        "last_run_at": serialize_dt(sc.last_run_at),
        "next_run_at": serialize_dt(sc.next_run_at),
        "last_run_status": sc.last_run_status,
    }


@router.patch("/schedules/{schedule_id}")
async def update_schedule(schedule_id: int, body: ScheduleUpdateRequest, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        sc = await session.get(MonitoringSchedule, schedule_id)
        if sc is None:
            raise HTTPException(status_code=404, detail=f"Schedule #{schedule_id} not found.")
        updates = body.model_dump(exclude_unset=True)
        for k, val in updates.items():
            setattr(sc, k, val)
        if "interval_minutes" in updates and updates["interval_minutes"] is not None:
            sc.next_run_at = datetime.now(timezone.utc) + timedelta(minutes=sc.interval_minutes)
        await session.commit()
        await session.refresh(sc)
        sup_name = "All Active Suppliers"
        if sc.supplier_filter_id:
            sup = await session.get(Supplier, sc.supplier_filter_id)
            sup_name = sup.name if sup else "Filtered Supplier"
    return {
        "id": sc.id,
        "name": sc.name,
        "interval_minutes": sc.interval_minutes,
        "supplier_filter_id": sc.supplier_filter_id,
        "supplier_name": sup_name,
        "is_enabled": sc.is_enabled,
        "last_run_at": serialize_dt(sc.last_run_at),
        "next_run_at": serialize_dt(sc.next_run_at),
        "last_run_status": sc.last_run_status,
    }


@router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_schedule(schedule_id: int, request: Request) -> None:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        sc = await session.get(MonitoringSchedule, schedule_id)
        if sc is None:
            raise HTTPException(status_code=404, detail=f"Schedule #{schedule_id} not found.")
        await session.delete(sc)
        await session.commit()


@router.get("/diagnostics")
async def get_access_diagnostics(request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    orchestrator = request.app.state.orchestrator
    async with session_factory() as session:
        suppliers = list((await session.scalars(select(Supplier).order_by(Supplier.id.asc()))).all())

    diags = [build_supplier_diagnostic(s, orchestrator.get_circuit_snapshot(s.key)) for s in suppliers]
    return {
        "demo_mode": bool(request.app.state.demo_mode),
        "client_portal_status": "UNVERIFIED — Pending Authorized API Credentials or Supplier CSV Export",
        "zero_bypass_policy": (
            "PriceWatch prohibits CAPTCHA solving, Cloudflare/Turnstile circumvention, stealth fingerprinting, "
            "and unauthorized session reuse. Blocked endpoints trip the provider circuit breaker immediately."
        ),
        "suppliers": diags,
    }


@router.post("/diagnostics/reset-circuit/{supplier_key}")
async def reset_supplier_circuit(supplier_key: str, request: Request) -> dict[str, Any]:
    orchestrator = request.app.state.orchestrator
    orchestrator.reset_circuit(supplier_key)
    return {"supplier_key": supplier_key, "circuit_state": "CLOSED"}


@router.post("/diagnostics/feasibility-report")
async def create_feasibility_report(body: FeasibilityReportRequest, request: Request) -> dict[str, Any]:
    session_factory = request.app.state.session_factory
    orchestrator = request.app.state.orchestrator
    async with session_factory() as session:
        suppliers = list((await session.scalars(select(Supplier).order_by(Supplier.id.asc()))).all())
    diags = [build_supplier_diagnostic(s, orchestrator.get_circuit_snapshot(s.key)) for s in suppliers]
    return generate_feasibility_report_markdown(
        diags,
        target_portal_name=body.target_portal_name,
        target_portal_url=body.target_portal_url,
    )


@router.post("/exports", status_code=201)
async def create_export(body: ExportCreateRequest, request: Request) -> dict[str, Any]:
    exporter = request.app.state.exporter
    job = await exporter.generate_export(
        dataset=body.dataset,
        file_format=body.file_format,
        include_archived=body.include_archived,
    )
    return {
        "id": job.id,
        "dataset": job.dataset,
        "file_format": job.file_format,
        "file_name": job.file_name,
        "row_count": job.row_count,
        "file_size_bytes": job.file_size_bytes,
        "created_at": serialize_dt(job.created_at),
    }


@router.get("/exports")
async def list_exports(request: Request) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        jobs = list((await session.scalars(select(ExportJob).order_by(ExportJob.id.desc()).limit(30))).all())
    return [
        {
            "id": j.id,
            "dataset": j.dataset,
            "file_format": j.file_format,
            "file_name": j.file_name,
            "row_count": j.row_count,
            "file_size_bytes": j.file_size_bytes,
            "created_at": serialize_dt(j.created_at),
        }
        for j in jobs
    ]


@router.get("/exports/{export_id}/download")
async def download_export(export_id: int, request: Request) -> FileResponse:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        job = await session.get(ExportJob, export_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Export #{export_id} not found.")
    path = Path(job.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file is no longer present on disk.")

    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if job.file_format == "xlsx"
        else "text/csv; charset=utf-8"
    )
    return FileResponse(path=path, filename=job.file_name, media_type=media_type)


@router.post("/demo/reset")
async def reset_demo_dataset(request: Request) -> dict[str, Any]:
    counts = await ensure_demo_seed(
        request.app.state.session_factory,
        request.app.state.orchestrator,
        force_reset=True,
    )
    return {"status": "reset_complete", **counts}
