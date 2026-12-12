"""End-to-end Playwright browser verification of the complete 12-step PriceWatch procurement workflow."""

from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright
import pytest


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_health(base_url: str, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"PriceWatch server did not become healthy at {base_url} within {timeout_s}s")


@pytest.fixture
def live_server(tmp_path: Path):
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = dict(**__import__("os").environ)
    env["PRICEWATCH_HOST"] = "127.0.0.1"
    env["PRICEWATCH_PORT"] = str(port)
    env["PRICEWATCH_DEMO_MODE"] = "true"
    env["PRICEWATCH_DB_PATH"] = str(tmp_path / "e2e_pricewatch.db")
    env["PRICEWATCH_EXPORT_DIR"] = str(tmp_path / "e2e_exports")

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for_health(base_url)
        yield base_url, tmp_path / "e2e_exports"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.mark.e2e
def test_complete_customer_procurement_workflow_and_responsive_layout(live_server) -> None:
    base_url, export_dir = live_server
    console_errors: list[str] = []
    server_5xx_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()

        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on(
            "response",
            lambda resp: server_5xx_errors.append(f"{resp.status} {resp.url}") if resp.status >= 500 else None,
        )

        # 1 & 2. Start PriceWatch and verify Demo Mode disclosure on Overview
        page.goto(base_url, wait_until="networkidle")
        assert page.get_by_text("Demo Mode · Simulated data").is_visible()
        assert page.get_by_role("heading", name="Price Overview").is_visible()
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "dark"
        assert page.locator("header nav").get_by_role("button", name="Overview").get_attribute("aria-current") == "page"

        # Check zero horizontal layout overflow on 1440x900 desktop
        overflow_desktop = page.evaluate(
            "document.documentElement.scrollWidth > window.innerWidth"
        )
        assert overflow_desktop is False

        # 3. Navigate to Products & Import a product CSV (including non-happy-path validation preview)
        page.get_by_role("button", name="Products", exact=True).click()
        page.get_by_role("button", name="Import CSV").click()
        page.get_by_role("button", name="Validate & Preview Rows").click()
        page.get_by_text("Validation Preview: 3 valid").wait_for(timeout=10_000)
        page.get_by_role("button", name="Commit 3 Valid SKUs").click()
        page.get_by_text("Imported 3 SKUs").wait_for(timeout=10_000)

        # 4. Add and Edit a product (preserving leading-zero SKU)
        page.get_by_role("button", name="Add Product SKU").click()
        page.get_by_label("Exact Supplier SKU (Leading Zeros Preserved)").fill("00091234")
        page.get_by_label("Product Description").fill("Sanitary Diaphragm Valve DN20 SS316L")
        page.get_by_role("button", name="Add Tracked SKU").click()
        page.get_by_text("Added new tracked B2B SKU.").wait_for(timeout=10_000)

        page.get_by_label("Edit SKU 00091234").click()
        page.get_by_label("Product Description").fill("Sanitary Diaphragm Valve DN20 SS316L (EPDM)")
        page.get_by_role("button", name="Save Specification Changes").click()
        page.get_by_text("Updated product comparability specification.").wait_for(timeout=10_000)

        # 8. Verify historical price changes & audit trail modal on seeded SKU 00048210
        page.get_by_label("View price history for SKU 00048210").click()
        page.get_by_role("heading", name="Verified price history (EUR)").wait_for(timeout=10_000)
        page.get_by_role("button", name="Close dialog").click()

        # 5, 6 & 7. Start a monitoring run in Paced Live Step Mode, inspect live progress, and review outcomes
        page.get_by_role("button", name="Monitoring Runs").click()
        page.get_by_label("Paced Live Step Mode (350ms/SKU)").check()
        page.get_by_role("button", name="Start Monitoring Run").click()

        # Verify active progress bar appears
        page.get_by_role("progressbar").wait_for(timeout=10_000)
        # Wait for run completion and verify both Verified, Quarantined, and Circuit-Breaker Halted rows appear
        page.get_by_role("button", name="Start Monitoring Run").wait_for(timeout=25_000)
        assert page.get_by_text("Pack Size Mismatch").first.is_visible()
        assert page.get_by_text("Circuit Open (Halted)").first.is_visible()

        # 9. Configure a recurring schedule
        page.get_by_role("button", name="Schedules").click()
        page.get_by_label("Schedule Label").fill("Afternoon Nordic Fastener Check")
        page.get_by_role("button", name="Save Schedule").click()
        page.get_by_text("Afternoon Nordic Fastener Check").wait_for(timeout=10_000)

        # 10. Generate and download CSV and Excel exports
        page.get_by_role("button", name="Exports", exact=True).click()
        page.get_by_role("button", name="Generate Excel (.xlsx)").click()
        page.get_by_text(".XLSX").first.wait_for(timeout=10_000)
        page.get_by_role("button", name="Generate UTF-8 BOM (.csv)").click()
        page.get_by_text(".CSV").first.wait_for(timeout=10_000)

        with page.expect_download() as dl_info:
            page.get_by_role("link", name="Download").first.click()
        download = dl_info.value
        assert download.suggested_filename.startswith("pricewatch_snapshot_")
        assert len(list(export_dir.glob("pricewatch_snapshot_*"))) >= 2

        # 11 & 12. Inspect Access Diagnostics & generate a sample feasibility report
        page.get_by_role("button", name="Diagnostics", exact=True).click()
        assert page.get_by_text("UNVERIFIED").first.is_visible()
        page.get_by_role("button", name="Generate Feasibility Report").click()
        page.get_by_label("Generated feasibility report").wait_for(timeout=10_000)
        report_text = page.get_by_label("Generated feasibility report").inner_text()
        assert "PriceWatch Technical Access & Compliance Feasibility Report" in report_text

        # Test smaller viewport (960x768) for responsive layout without horizontal overflow
        page.set_viewport_size({"width": 960, "height": 768})
        page.get_by_role("button", name="Products", exact=True).click()
        page.wait_for_timeout(200)
        overflow_compact = page.evaluate(
            "document.documentElement.scrollWidth > window.innerWidth"
        )
        assert overflow_compact is False

        assert console_errors == []
        assert server_5xx_errors == []
        browser.close()
