"""Authorized JSON REST API provider using pooled httpx, SSRF guard, Retry-After, and secret redaction."""

import os
import time
import httpx

from backend.config import settings
from backend.domain.matching import OfferCandidate, PriceTier
from backend.domain.parser import parse_localized_price
from backend.domain.resilience import SSRFBlockedError, parse_retry_after_seconds, redact_secrets, validate_outbound_url
from backend.domain.statuses import PricingScope, RetrievalStatus, TaxBasis
from backend.models import Product
from backend.providers.base import ProviderResponse


class AuthorizedJsonApiProvider:
    """Connects to an explicitly authorized B2B supplier JSON endpoint."""

    def __init__(
        self,
        provider_key: str = "authorized_json_api",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider_key = provider_key
        self._external_client = http_client

    async def fetch_product(self, product: Product) -> ProviderResponse:
        t0 = time.perf_counter()
        url = (product.target_url or "").strip()
        if not url and product.supplier and product.supplier.base_url:
            base = product.supplier.base_url.rstrip("/")
            url = f"{base}/items/{product.supplier_sku}"

        if not url:
            return ProviderResponse(
                status=RetrievalStatus.PARSE_ERROR,
                http_status=None,
                latency_ms=1,
                diagnostic="No authorized endpoint URL configured for product.",
            )

        try:
            validate_outbound_url(url, allow_local_testing=settings.allow_local_test_urls)
        except SSRFBlockedError as exc:
            return ProviderResponse(
                status=RetrievalStatus.ACCESS_DENIED,
                http_status=None,
                latency_ms=1,
                diagnostic=f"Blocked unsafe outbound URL: {exc}",
            )

        headers = {
            "Accept": "application/json",
            "User-Agent": "PriceWatch-B2B-Monitor/1.0 (Authorized Procurement Client)",
        }
        if product.supplier and product.supplier.auth_env_var:
            token = os.environ.get(product.supplier.auth_env_var, "").strip()
            if not token:
                return ProviderResponse(
                    status=RetrievalStatus.AUTH_REQUIRED,
                    http_status=None,
                    latency_ms=1,
                    diagnostic=(
                        f"Credential environment variable '{product.supplier.auth_env_var}' is not set."
                    ),
                )
            headers["Authorization"] = f"Bearer {token}"

        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds, connect=5.0),
            follow_redirects=False,
        )
        try:
            resp = await client.get(url, headers=headers)
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            # Detect anti-bot / Cloudflare challenges immediately and fail safe (never bypass!)
            cf_mitigated = resp.headers.get("cf-mitigated", "")
            server_hdr = resp.headers.get("server", "").lower()
            body_preview = resp.text[:512].lower() if resp.status_code in (403, 429, 503) else ""
            if cf_mitigated or (
                resp.status_code in (403, 503)
                and any(tok in body_preview for tok in ("cf-turnstile", "captcha", "just a moment", "attention required"))
            ) or (resp.status_code == 403 and "cloudflare" in server_hdr and "challenge" in body_preview):
                return ProviderResponse(
                    status=RetrievalStatus.BOT_PROTECTION_BLOCKED,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    diagnostic="Upstream bot-protection/WAF challenge detected. Halting requests per compliance policy.",
                )

            if resp.status_code == 401:
                return ProviderResponse(
                    status=RetrievalStatus.AUTH_FAILED,
                    http_status=401,
                    latency_ms=latency_ms,
                    diagnostic="HTTP 401 Unauthorized from supplier API.",
                )
            if resp.status_code == 403:
                return ProviderResponse(
                    status=RetrievalStatus.ACCESS_DENIED,
                    http_status=403,
                    latency_ms=latency_ms,
                    diagnostic="HTTP 403 Forbidden from supplier API.",
                )
            if resp.status_code == 404:
                return ProviderResponse(
                    status=RetrievalStatus.NOT_FOUND,
                    http_status=404,
                    latency_ms=latency_ms,
                    diagnostic=f"SKU '{product.supplier_sku}' returned HTTP 404.",
                )
            if resp.status_code == 429:
                retry_s = parse_retry_after_seconds(resp.headers.get("Retry-After"))
                return ProviderResponse(
                    status=RetrievalStatus.RATE_LIMITED,
                    http_status=429,
                    latency_ms=latency_ms,
                    retry_after_seconds=retry_s,
                    diagnostic=f"HTTP 429 Rate Limited (Retry-After={retry_s}s).",
                )
            if resp.status_code >= 500:
                return ProviderResponse(
                    status=RetrievalStatus.UPSTREAM_5XX,
                    http_status=resp.status_code,
                    latency_ms=latency_ms,
                    retry_after_seconds=parse_retry_after_seconds(resp.headers.get("Retry-After")),
                    diagnostic=f"Upstream supplier error HTTP {resp.status_code}.",
                )

            payload = resp.json()
            items = payload.get("offers", [payload]) if isinstance(payload, dict) else payload
            locale = product.supplier.number_locale if product.supplier else "en_US"
            candidates: list[OfferCandidate] = []
            raw_price_seen: str | None = None

            for item in items:
                if not isinstance(item, dict):
                    continue
                raw_price = item.get("price")
                raw_price_seen = None if raw_price is None else str(raw_price)
                parsed = parse_localized_price(
                    raw_price_seen,
                    expected_currency=str(item.get("currency") or product.expected_currency),
                    locale=locale,
                )
                if parsed.status in (RetrievalStatus.AUTH_REQUIRED, RetrievalStatus.PARSE_ERROR):
                    return ProviderResponse(
                        status=parsed.status,
                        http_status=resp.status_code,
                        latency_ms=latency_ms,
                        raw_price_text=raw_price_seen,
                        diagnostic=parsed.diagnostic,
                    )

                from decimal import Decimal
                tiers = [
                    PriceTier(
                        min_qty=Decimal(str(t["min_qty"])),
                        unit_price=Decimal(str(t["unit_price"])),
                    )
                    for t in item.get("tiers", [])
                    if isinstance(t, dict) and "min_qty" in t and "unit_price" in t
                ]
                candidates.append(
                    OfferCandidate(
                        supplier_sku=str(item.get("sku", "")),
                        unit_or_pack_price=parsed.amount,
                        currency=str(item.get("currency") or parsed.currency or product.expected_currency),
                        tax_basis=TaxBasis(str(item.get("tax_basis", product.expected_tax_basis))),
                        pack_quantity=Decimal(str(item.get("pack_quantity", product.pack_quantity))),
                        base_uom=str(item.get("base_uom", product.base_uom)),
                        moq=Decimal(str(item.get("moq", "1"))),
                        in_stock=item.get("in_stock", True),
                        variants={str(k): str(v) for k, v in (item.get("variants") or {}).items()},
                        account_context=str(item.get("account_context", product.account_context)),
                        pricing_scope=PricingScope(str(item.get("pricing_scope", product.pricing_scope))),
                        tiers=tiers,
                        raw_price_text=raw_price_seen,
                        evidence_snippet=redact_secrets(str(item)[:360]),
                    )
                )

            return ProviderResponse(
                status=RetrievalStatus.SUCCEEDED,
                http_status=resp.status_code,
                latency_ms=latency_ms,
                raw_price_text=raw_price_seen,
                candidates=candidates,
            )
        except httpx.TimeoutException as exc:
            return ProviderResponse(
                status=RetrievalStatus.UPSTREAM_TIMEOUT,
                http_status=None,
                latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                diagnostic=redact_secrets(f"Request timed out: {exc}"),
            )
        except (httpx.HTTPError, ValueError) as exc:
            return ProviderResponse(
                status=RetrievalStatus.PARSE_ERROR,
                http_status=None,
                latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                diagnostic=redact_secrets(f"Transport/payload error: {exc}"),
            )
        finally:
            if owns_client:
                await client.aclose()
