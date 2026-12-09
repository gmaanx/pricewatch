"""Access Diagnostics & Supplier Feasibility Report generator (non-bypassing)."""

from datetime import datetime, timezone
import os
from typing import Any

from backend.models import Supplier


def build_supplier_diagnostic(supplier: Supplier, circuit_snapshot: dict[str, Any]) -> dict[str, Any]:
    env_configured = bool(supplier.auth_env_var and os.environ.get(supplier.auth_env_var, "").strip())
    auth_status = (
        "NOT_REQUIRED"
        if not supplier.auth_env_var
        else ("CONFIGURED" if env_configured else f"MISSING_ENV ({supplier.auth_env_var})")
    )

    if supplier.access_classification == "OFFICIAL_API" and supplier.validation_state == "VALIDATED":
        recommendation = "Approved for automated recurring monitoring within configured rate quota."
        risk_level = "LOW"
    elif supplier.access_classification == "AUTHORIZED_FEED" and supplier.validation_state == "VALIDATED":
        recommendation = "Approved for scheduled structured price-list ingestion."
        risk_level = "LOW"
    elif circuit_snapshot.get("state") == "OPEN":
        recommendation = (
            "Circuit breaker OPEN after upstream auth/protection block. "
            "Do not retry until authorized API credentials or supplier CSV/EDI feed are provisioned."
        )
        risk_level = "HIGH"
    else:
        recommendation = (
            "Portal remains UNVERIFIED pending client-provided API documentation, "
            "written supplier authorization, or scheduled CSV/XLSX price export."
        )
        risk_level = "MEDIUM"

    return {
        "id": supplier.id,
        "name": supplier.name,
        "supplier_id": supplier.id,
        "supplier_key": supplier.key,
        "supplier_name": supplier.name,
        "provider_type": supplier.provider_type,
        "base_url": supplier.base_url,
        "is_demo": supplier.is_demo,
        "access_classification": supplier.access_classification,
        "validation_state": supplier.validation_state,
        "auth_status": auth_status,
        "rate_limit_rpm": supplier.requests_per_minute,
        "max_concurrency": supplier.max_concurrency,
        "circuit_state": circuit_snapshot.get("state", "CLOSED"),
        "consecutive_failures": circuit_snapshot.get("consecutive_failures", 0),
        "trip_reason": circuit_snapshot.get("trip_reason"),
        "risk_level": risk_level,
        "recommended_action": recommendation,
    }


def generate_feasibility_report_markdown(
    suppliers_diagnostics: list[dict[str, Any]],
    *,
    target_portal_name: str = "Client Target B2B Supplier Portal",
    target_portal_url: str = "https://portal.client-supplier.example (Pending Authorized Onboarding)",
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    validated_count = sum(1 for s in suppliers_diagnostics if s["validation_state"] == "VALIDATED")
    blocked_count = sum(1 for s in suppliers_diagnostics if s["circuit_state"] == "OPEN")

    lines = [
        f"# PriceWatch Technical Access & Compliance Feasibility Report",
        f"",
        f"- **Generated:** {now_iso}",
        f"- **Assessed Target:** {target_portal_name} (`{target_portal_url}`)",
        f"- **Current Verification Status:** `UNVERIFIED — PENDING AUTHORIZED CREDENTIALS / FEED`",
        f"- **Configured Demo/Workspace Sources:** {len(suppliers_diagnostics)} total ({validated_count} validated, {blocked_count} halted by safety circuit breaker)",
        f"",
        f"## 1. Executive Assessment",
        f"",
        f"PriceWatch enforces strict B2B price accuracy and authorized-access compliance. "
        f"Because the client's production supplier portal has not yet issued API credentials or "
        f"sample export feeds for this environment, it remains explicitly marked **`UNVERIFIED`**. "
        f"PriceWatch never employs CAPTCHA solvers, Cloudflare/Turnstile bypasses, stealth browser "
        f"evasion, or unauthorized cookie reuse.",
        f"",
        f"## 2. Integration Options Ranked by Reliability",
        f"",
        f"| Priority | Integration Path | Reliability | Compliance Posture | Onboarding Requirement |",
        f"| :--- | :--- | :--- | :--- | :--- |",
        f"| **1 (Preferred)** | Official Supplier REST / EDI / PunchOut API | Highest | Fully sanctioned (`OFFICIAL_API`) | Supplier API key / OAuth2 client credentials + endpoint schema |",
        f"| **2 (Recommended Fallback)** | Scheduled Supplier CSV / XLSX / XML Price Feed | High | Sanctioned (`AUTHORIZED_FEED`) | Automated email/SFTP/HTTPS export from supplier ERP or trade account |",
        f"| **3 (Conditional)** | Authorized Authenticated HTTP Endpoint | Moderate | Permitted only with written ToS authorization & absence of anti-bot challenges | Written permission, service account, conservative RPM (`<= 15 req/min`) |",
        f"",
        f"## 3. Current Workspace Provider Diagnostics",
        f"",
        f"| Supplier | Classification | Validation | Auth Posture | Rate Policy | Circuit Breaker | Actionable Next Step |",
        f"| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for diag in suppliers_diagnostics:
        lines.append(
            f"| {diag['supplier_name']} | `{diag['access_classification']}` | `{diag['validation_state']}` | "
            f"`{diag['auth_status']}` | {diag['rate_limit_rpm']} RPM (max {diag['max_concurrency']}x) | "
            f"`{diag['circuit_state']}` | {diag['recommended_action']} |"
        )

    lines.extend(
        [
            "",
            "## 4. Client Handover Checklist for Production Cutover",
            "",
            "1. Request official B2B price list API or scheduled CSV/XLSX catalog export from the supplier account manager.",
            "2. Provide 5–10 real SKU sample payloads (including volume tiers, leading-zero item codes, and net/gross VAT basis) to validate exact field mapping.",
            "3. Configure the supplier token solely via server environment variable (`AUTHORIZED_SUPPLIER_API_TOKEN`) — never commit credentials to Git.",
            "4. Run a single bounded verification check in **Access Diagnostics** and confirm `SUCCEEDED` with sample evidence before enabling recurring schedules.",
        ]
    )

    return {
        "generated_at": now_iso,
        "target_portal_name": target_portal_name,
        "target_portal_url": target_portal_url,
        "verification_status": "UNVERIFIED",
        "validated_sources": validated_count,
        "blocked_sources": blocked_count,
        "markdown": "\n".join(lines),
    }
