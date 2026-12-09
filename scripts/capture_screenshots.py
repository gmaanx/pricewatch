"""Automated 1440x900 Playwright portfolio screenshot capture & Top-3 Upwork selector for PriceWatch."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT_DIR = ROOT / "docs" / "screenshots"
SAMPLES_EXPORT_DIR = ROOT / "samples" / "exports"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_health(base_url: str, timeout_s: float = 25.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not start at {base_url}")


def main() -> None:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    SAMPLES_EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        port = _find_free_port()
        base_url = f"http://127.0.0.1:{port}"
        export_dir = tmp_path / "exports"

        env = dict(os.environ)
        env["PRICEWATCH_HOST"] = "127.0.0.1"
        env["PRICEWATCH_PORT"] = str(port)
        env["PRICEWATCH_DEMO_MODE"] = "true"
        env["PRICEWATCH_DB_PATH"] = str(tmp_path / "demo_portfolio.db")
        env["PRICEWATCH_EXPORT_DIR"] = str(export_dir)

        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        captured: list[dict[str, object]] = []

        try:
            _wait_for_health(base_url)

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(
                    viewport={"width": 1440, "height": 900},
                    device_scale_factor=1,
                )
                page = context.new_page()

                def snap(filename: str, title: str, proposal_score: int, rationale: str, settle_ms: int = 220) -> None:
                    if settle_ms > 0:
                        page.wait_for_timeout(settle_ms)
                    out_file = SCREENSHOT_DIR / filename
                    page.screenshot(path=str(out_file), full_page=False)
                    captured.append(
                        {
                            "file": f"docs/screenshots/{filename}",
                            "title": title,
                            "size_kb": round(out_file.stat().st_size / 1024, 1),
                            "proposal_score": proposal_score,
                            "rationale": rationale,
                        }
                    )

                # 1. Overview Dashboard
                page.goto(base_url, wait_until="networkidle")
                page.get_by_role("heading", name="Procurement Price Integrity Overview").wait_for()
                snap(
                    "01-overview-dashboard.png",
                    "Overview Dashboard — Price Integrity KPIs, Alerts & Supplier Circuit Breakers",
                    98,
                    "Shows executive procurement value at a glance: verified price alerts, circuit-breaker protections, and explicit Demo Mode disclosure.",
                )

                # 2. Product Management
                page.get_by_role("button", name="Products & SKUs").click()
                page.get_by_text("00048210").first.wait_for()
                snap(
                    "02-product-management.png",
                    "Tracked Supplier Catalog — Leading-Zero SKUs, Variants, Pack/Tier Basis & Quarantines",
                    96,
                    "Demonstrates exact leading-zero SKUs, variant chips, pack/reference tier quantities, and quarantined pack/variant mismatches preserving prior prices.",
                )

                # 3. CSV Import Preview
                page.get_by_role("button", name="Import CSV").click()
                page.get_by_role("button", name="Validate & Preview Rows").click()
                page.get_by_text("Validation Preview: 3 valid").wait_for()
                snap(
                    "03-csv-import-preview.png",
                    "Procurement CSV Import & Pre-Commit Validation Preview",
                    86,
                    "Highlights zero-friction CSV onboarding for non-technical buyers with leading-zero SKU validation.",
                )
                page.get_by_role("button", name="Cancel").click()

                # 4. Product Price History
                page.get_by_label("View price history for SKU 00048210").click()
                page.get_by_text("Comparable Verified Price Trajectory (EUR)").wait_for()
                snap(
                    "04-product-price-history.png",
                    "Comparable Price History Chart & Raw Evidence Audit Trail",
                    91,
                    "Illustrates comparable historical price trending and raw retrieval audit trail.",
                )
                page.get_by_role("button", name="Close dialog").click()

                # 5. Active Monitoring Run & 6. Completed Monitoring Run
                page.get_by_role("button", name="Monitoring Runs").click()
                page.get_by_label("Paced Live Step Mode (350ms/SKU)").check()
                page.get_by_role("button", name="Start Monitoring Run").click()
                page.get_by_role("progressbar").wait_for()
                page.wait_for_timeout(520)
                snap(
                    "05-active-monitoring-run.png",
                    "Active Monitoring Run — Live Progress Telemetry & Cooperative Cancel Control",
                    88,
                    "Shows bounded async execution in flight with real-time progress bar and Cancel Run safeguard.",
                    settle_ms=0,
                )

                # Wait for run completion
                page.get_by_role("button", name="Start Monitoring Run").wait_for(timeout=25_000)
                snap(
                    "06-completed-monitoring-run.png",
                    "Completed Monitoring Run — Item-by-Item Verified, Quarantined & Halted Outcomes",
                    94,
                    "Proves failed/mismatched retrievals isolate cleanly and preserve last verified baseline prices.",
                )

                # 7. Scheduler
                page.get_by_role("button", name="Schedules").click()
                page.get_by_role("heading", name="Recurring Monitoring Schedules").wait_for()
                snap(
                    "07-scheduler.png",
                    "SQLite-Persisted Recurring Procurement Schedules",
                    84,
                    "Shows simple cadence management and restart-persistent scheduling.",
                )

                # 8. Access Diagnostics & Feasibility Report
                page.get_by_role("button", name="Access Diagnostics").click()
                page.get_by_role("button", name="Generate Feasibility Report").click()
                page.get_by_label("Generated feasibility report").wait_for()
                page.evaluate("window.scrollTo(0, 210)")
                snap(
                    "08-access-diagnostics.png",
                    "Access Diagnostics, Circuit Breakers & Technical Feasibility Report",
                    95,
                    "Directly addresses B2B portal compliance, zero-bypass policy, and client onboarding readiness.",
                )
                page.evaluate("window.scrollTo(0, 0)")

                # 9. Export Management (+ copy real generated CSV & XLSX into samples/exports/)
                page.get_by_role("button", name="Exports (.xlsx / .csv)").click()
                page.get_by_role("button", name="Generate Excel (.xlsx)").click()
                page.get_by_text("Generated Export Files (1)").wait_for(timeout=15_000)
                page.get_by_role("button", name="Generate UTF-8 BOM (.csv)").click()
                page.get_by_text("Generated Export Files (2)").wait_for(timeout=15_000)
                page.get_by_role("button", name="Generate History (.xlsx)").click()
                page.get_by_text("Generated Export Files (3)").wait_for(timeout=15_000)
                snap(
                    "09-export-management.png",
                    "Spreadsheet & CSV Export Center — OpenPyXL Text-Typed SKUs & CSV Guidance",
                    90,
                    "Demonstrates atomic OpenPyXL .xlsx and UTF-8-BOM .csv exports with explicit Excel leading-zero guidance.",
                )

                # Copy real generated sample exports into samples/exports/ for portfolio handover
                for generated in sorted(export_dir.glob("pricewatch_*")):
                    if generated.suffix == ".xlsx" and "snapshot" in generated.name:
                        shutil.copy2(generated, SAMPLES_EXPORT_DIR / "sample_pricewatch_snapshot.xlsx")
                    elif generated.suffix == ".csv" and "snapshot" in generated.name:
                        shutil.copy2(generated, SAMPLES_EXPORT_DIR / "sample_pricewatch_snapshot.csv")
                    elif generated.suffix == ".xlsx" and "history" in generated.name:
                        shutil.copy2(generated, SAMPLES_EXPORT_DIR / "sample_pricewatch_history.xlsx")

                browser.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()

    top_three = sorted(captured, key=lambda x: int(x["proposal_score"]), reverse=True)[:3]
    manifest = {
        "viewport": "1440x900",
        "total_captured": len(captured),
        "top_3_upwork_proposal": top_three,
        "all_screenshots": captured,
    }
    manifest_path = SCREENSHOT_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
