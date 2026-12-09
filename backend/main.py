"""FastAPI application entry point with lifespan recovery, pooled HTTP client, and SPA static serving."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import router as api_router
from backend.config import settings
from backend.database import create_db_engine, create_session_factory, init_db
from backend.providers.base import ProviderRegistry
from backend.providers.demo_provider import DemoB2BProvider
from backend.providers.json_api_provider import AuthorizedJsonApiProvider
from backend.services.csv_import import CsvProductImporter
from backend.services.exporter import ExportService
from backend.services.monitor import MonitoringOrchestrator
from backend.services.scheduler import PersistentSchedulerService
from backend.services.seed import ensure_demo_seed

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


def create_app(
    *,
    db_path: Path | None = None,
    export_dir: Path | None = None,
    demo_mode: bool | None = None,
    enable_scheduler_loop: bool = True,
) -> FastAPI:
    resolved_db = db_path or settings.db_path
    resolved_exports = export_dir or settings.export_dir
    resolved_demo = settings.demo_mode if demo_mode is None else demo_mode

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_db_engine(resolved_db)
        await init_db(engine)
        session_factory = create_session_factory(engine)

        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds, connect=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            follow_redirects=False,
        )

        registry = ProviderRegistry()
        registry.register(DemoB2BProvider("demo_b2b_api", simulated_latency_ms=10))
        registry.register(DemoB2BProvider("demo_expired_auth_portal", simulated_latency_ms=8))
        registry.register(DemoB2BProvider("demo_unverified_client_portal", simulated_latency_ms=8))
        registry.register(AuthorizedJsonApiProvider("authorized_json_api", http_client=http_client))

        orchestrator = MonitoringOrchestrator(session_factory, registry)
        await orchestrator.recover_interrupted_runs()

        if resolved_demo:
            await ensure_demo_seed(session_factory, orchestrator, force_reset=False)

        scheduler = PersistentSchedulerService(
            session_factory,
            orchestrator,
            poll_seconds=settings.scheduler_poll_seconds,
        )
        if enable_scheduler_loop:
            scheduler.start()

        app.state.demo_mode = resolved_demo
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.orchestrator = orchestrator
        app.state.scheduler = scheduler
        app.state.exporter = ExportService(session_factory, resolved_exports)
        app.state.csv_importer = CsvProductImporter(session_factory)

        try:
            yield
        finally:
            await scheduler.stop()
            await orchestrator.shutdown()
            await http_client.aclose()
            await engine.dispose()

    app = FastAPI(
        title="PriceWatch B2B Supplier Price Monitoring API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000"],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_relative_to(dist_dir.resolve()) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
