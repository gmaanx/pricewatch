"""RED-first FastAPI integration tests covering Demo Mode, CSV preview/import, CRUD, runs, schedules, diagnostics, and exports."""

from pathlib import Path
import httpx
import pytest

from backend.main import create_app


@pytest.fixture
async def api_client(tmp_path: Path):
    app = create_app(
        db_path=tmp_path / "api_test.db",
        export_dir=tmp_path / "exports",
        demo_mode=True,
        enable_scheduler_loop=False,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


class TestFastApiIntegration:
    async def test_health_and_demo_seed_overview(self, api_client: httpx.AsyncClient) -> None:
        health = await api_client.get("/api/health")
        assert health.status_code == 200
        h_data = health.json()
        assert h_data["status"] == "ok"
        assert h_data["demo_mode"] is True
        assert h_data["active_products"] >= 12

        dash = await api_client.get("/api/dashboard")
        assert dash.status_code == 200
        d_data = dash.json()
        assert d_data["kpis"]["active_products"] >= 12
        assert d_data["kpis"]["verified_products"] >= 8
        assert len(d_data["suppliers"]) >= 3

    async def test_product_crud_leading_zeros_and_history_endpoint(self, api_client: httpx.AsyncClient) -> None:
        suppliers = (await api_client.get("/api/suppliers")).json()
        eurovalve = next(s for s in suppliers if s["validation_state"] == "VALIDATED")

        created = await api_client.post(
            "/api/products",
            json={
                "supplier_id": eurovalve["id"],
                "supplier_sku": "00077889",
                "buyer_sku": "00778",
                "gtin": "04006381333999",
                "name": "Precision Pressure Sensor 0-16 bar",
                "category": "Sensors",
                "pack_quantity": "1",
                "base_uom": "EA",
                "reference_quantity": "10",
                "expected_currency": "EUR",
                "expected_tax_basis": "EX_TAX",
                "variants": {"output": "4-20mA", "thread": "G1/4"},
            },
        )
        assert created.status_code == 201
        prod = created.json()
        assert prod["supplier_sku"] == "00077889"
        assert prod["buyer_sku"] == "00778"

        # Edit product name & archive/restore
        patched = await api_client.patch(
            f"/api/products/{prod['id']}",
            json={"name": "Precision Pressure Sensor 0-16 bar (Rev B)", "is_archived": True},
        )
        assert patched.status_code == 200
        assert patched.json()["is_archived"] is True

        hist = await api_client.get(f"/api/products/{prod['id']}/history")
        assert hist.status_code == 200
        assert hist.json()["product"]["supplier_sku"] == "00077889"

    async def test_csv_import_preview_and_commit(self, api_client: httpx.AsyncClient) -> None:
        csv_text = (
            "supplier_sku,buyer_sku,name,supplier_key,category,pack_quantity,base_uom,reference_quantity,currency,tax_basis\n"
            "00033441,00334,DIN Rail Power Supply 24V 10A,eurovalve_api,Power,1,EA,5,EUR,EX_TAX\n"
            ",00335,Broken Row Missing SKU,eurovalve_api,Power,1,EA,1,EUR,EX_TAX\n"
        )
        preview = await api_client.post("/api/products/import/preview", json={"csv_text": csv_text})
        assert preview.status_code == 200
        p_data = preview.json()
        assert p_data["valid_count"] == 1
        assert p_data["error_count"] == 1
        assert p_data["rows"][0]["supplier_sku"] == "00033441"

        commit = await api_client.post("/api/products/import/commit", json={"csv_text": csv_text})
        assert commit.status_code == 200
        assert commit.json()["imported_count"] == 1

        search = await api_client.get("/api/products", params={"q": "00033441"})
        assert search.status_code == 200
        assert search.json()["total"] == 1
        assert search.json()["items"][0]["supplier_sku"] == "00033441"

    async def test_monitoring_run_schedules_diagnostics_feasibility_and_exports(
        self, api_client: httpx.AsyncClient
    ) -> None:
        # Trigger run and wait until completion
        run_resp = await api_client.post("/api/runs", json={"trigger_source": "manual"})
        assert run_resp.status_code == 201
        run_id = run_resp.json()["id"]

        # Poll quick local completion
        import asyncio
        for _ in range(40):
            detail = (await api_client.get(f"/api/runs/{run_id}")).json()
            if detail["run"]["status"] != "RUNNING":
                break
            await asyncio.sleep(0.05)
        assert detail["run"]["processed_count"] == detail["run"]["total_products"]
        assert len(detail["attempts"]) == detail["run"]["total_products"]

        # Create schedule
        sched = await api_client.post(
            "/api/schedules",
            json={"name": "Morning Procurement Check", "interval_minutes": 360, "is_enabled": True},
        )
        assert sched.status_code == 201
        sched_id = sched.json()["id"]
        toggled = await api_client.patch(f"/api/schedules/{sched_id}", json={"is_enabled": False})
        assert toggled.status_code == 200
        assert toggled.json()["is_enabled"] is False

        # Access Diagnostics & Feasibility Report
        diag = await api_client.get("/api/diagnostics")
        assert diag.status_code == 200
        assert any(d["circuit_state"] == "OPEN" for d in diag.json()["suppliers"])

        report = await api_client.post(
            "/api/diagnostics/feasibility-report",
            json={
                "target_portal_name": "Keller-Stahl B2B Portal",
                "target_portal_url": "https://b2b.keller-stahl.example",
            },
        )
        assert report.status_code == 200
        assert "UNVERIFIED" in report.json()["markdown"]
        assert "Keller-Stahl B2B Portal" in report.json()["markdown"]

        # Generate and download XLSX & CSV exports
        for fmt in ("xlsx", "csv"):
            exp = await api_client.post("/api/exports", json={"dataset": "snapshot", "file_format": fmt})
            assert exp.status_code == 201
            exp_id = exp.json()["id"]
            dl = await api_client.get(f"/api/exports/{exp_id}/download")
            assert dl.status_code == 200
            assert len(dl.content) > 100
