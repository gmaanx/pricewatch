"""Deterministic B2B Demo Mode providers demonstrating real pricing & security invariants offline."""

import asyncio
from decimal import Decimal
import json
import time

from backend.domain.matching import OfferCandidate, PriceTier
from backend.domain.parser import parse_localized_price
from backend.domain.statuses import PricingScope, RetrievalStatus, TaxBasis
from backend.models import Product
from backend.providers.base import ProviderResponse


class DemoB2BProvider:
    """Simulates realistic B2B supplier APIs, CSV feeds, expired auth, and Cloudflare blocks."""

    def __init__(self, provider_key: str = "demo_b2b_api", simulated_latency_ms: int = 12) -> None:
        self.provider_key = provider_key
        self.simulated_latency_ms = max(0, simulated_latency_ms)
        self._cycle = 0

    def advance_market_cycle(self) -> None:
        self._cycle += 1

    async def fetch_product(self, product: Product) -> ProviderResponse:
        t0 = time.perf_counter()
        if self.simulated_latency_ms > 0:
            await asyncio.sleep(self.simulated_latency_ms / 1000.0)

        sku = product.supplier_sku.strip()

        # Provider-level access scenarios
        if self.provider_key == "demo_expired_auth_portal":
            return ProviderResponse(
                status=RetrievalStatus.AUTH_FAILED,
                http_status=401,
                latency_ms=self._elapsed(t0),
                diagnostic="HTTP 401 Unauthorized: OAuth2 bearer token expired. Circuit breaker tripped safely.",
            )

        if self.provider_key == "demo_unverified_client_portal":
            return ProviderResponse(
                status=RetrievalStatus.BOT_PROTECTION_BLOCKED,
                http_status=403,
                latency_ms=self._elapsed(t0),
                diagnostic=(
                    "HTTP 403 Forbidden (cf-mitigated challenge header). "
                    "Automated bypass prohibited by policy — request official API or CSV feed."
                ),
            )

        # Specific SKU edge-case scenarios in Demo Mode
        if sku == "00099900":
            parsed = parse_localized_price("Call for quote (POA)", expected_currency=product.expected_currency)
            return ProviderResponse(
                status=parsed.status,
                http_status=200,
                latency_ms=self._elapsed(t0),
                raw_price_text="Call for quote (POA)",
                diagnostic=parsed.diagnostic,
            )

        if sku == "00000001":
            parsed = parse_localized_price("0,00 €", expected_currency="EUR", locale="de_DE")
            return ProviderResponse(
                status=RetrievalStatus.SUCCEEDED,
                http_status=200,
                latency_ms=self._elapsed(t0),
                raw_price_text="0,00 €",
                candidates=[
                    OfferCandidate(
                        supplier_sku="00000001",
                        unit_or_pack_price=parsed.amount,
                        currency=parsed.currency,
                        tax_basis=TaxBasis(product.expected_tax_basis),
                        pack_quantity=product.pack_quantity,
                        base_uom=product.base_uom,
                        variants=self._load_variants(product),
                        account_context=product.account_context,
                        pricing_scope=PricingScope(product.pricing_scope),
                        raw_price_text="0,00 €",
                        evidence_snippet='{"sku":"00000001","promo":"calibration_sample","price":"0.00 EUR"}',
                    )
                ],
            )

        if sku == "00062040":
            # Shrinkflation pack-size mismatch: supplier changed Box of 50 to Box of 40!
            return ProviderResponse(
                status=RetrievalStatus.SUCCEEDED,
                http_status=200,
                latency_ms=self._elapsed(t0),
                raw_price_text="88,00 €",
                candidates=[
                    OfferCandidate(
                        supplier_sku="00062040",
                        unit_or_pack_price=Decimal("88.00"),
                        currency=product.expected_currency,
                        tax_basis=TaxBasis(product.expected_tax_basis),
                        pack_quantity=Decimal("40"),  # Product expects 50!
                        base_uom="EA",
                        variants=self._load_variants(product),
                        account_context=product.account_context,
                        pricing_scope=PricingScope(product.pricing_scope),
                        raw_price_text="88,00 € (Box/40)",
                        evidence_snippet='{"sku":"00062040","pack_qty":40,"uom":"EA","price":"88.00"}',
                    )
                ],
            )

        if sku == "00051900":
            # Variant mismatch: supplier endpoint returned 12V coil instead of tracked 24V coil!
            bad_variants = dict(self._load_variants(product))
            bad_variants["voltage"] = "12V"
            return ProviderResponse(
                status=RetrievalStatus.SUCCEEDED,
                http_status=200,
                latency_ms=self._elapsed(t0),
                raw_price_text="64,50 €",
                candidates=[
                    OfferCandidate(
                        supplier_sku="00051900",
                        unit_or_pack_price=Decimal("64.50"),
                        currency=product.expected_currency,
                        tax_basis=TaxBasis(product.expected_tax_basis),
                        pack_quantity=product.pack_quantity,
                        base_uom=product.base_uom,
                        variants=bad_variants,
                        account_context=product.account_context,
                        pricing_scope=PricingScope(product.pricing_scope),
                        raw_price_text="64,50 €",
                        evidence_snippet='{"sku":"00051900","variant":{"voltage":"12V"},"price":"64.50"}',
                    )
                ],
            )

        if sku == "00084500":
            # Ambiguous multi-variant listing without deterministic disambiguation
            base_v = self._load_variants(product)
            return ProviderResponse(
                status=RetrievalStatus.SUCCEEDED,
                http_status=200,
                latency_ms=self._elapsed(t0),
                candidates=[
                    OfferCandidate(
                        supplier_sku=sku,
                        unit_or_pack_price=Decimal("210.00"),
                        currency=product.expected_currency,
                        tax_basis=TaxBasis(product.expected_tax_basis),
                        pack_quantity=product.pack_quantity,
                        base_uom=product.base_uom,
                        variants={**base_v, "seal": "EPDM"},
                        account_context=product.account_context,
                        pricing_scope=PricingScope(product.pricing_scope),
                    ),
                    OfferCandidate(
                        supplier_sku=sku,
                        unit_or_pack_price=Decimal("245.00"),
                        currency=product.expected_currency,
                        tax_basis=TaxBasis(product.expected_tax_basis),
                        pack_quantity=product.pack_quantity,
                        base_uom=product.base_uom,
                        variants={**base_v, "seal": "FKM-Viton"},
                        account_context=product.account_context,
                        pricing_scope=PricingScope(product.pricing_scope),
                    ),
                ],
            )

        # Standard deterministic pricing with realistic B2B tiers and subtle market cycle movement
        baseline = product.last_verified_price or Decimal("95.00")
        # Deterministic small step on select SKUs so runs demonstrate real comparable price alerts
        sku_hash = sum(ord(c) for c in sku)
        step_factor = Decimal("1.00")
        if sku_hash % 5 == 0:
            step_factor = Decimal("1.032") if (self._cycle % 2 == 0) else Decimal("0.985")
        elif sku_hash % 7 == 0:
            step_factor = Decimal("0.964")

        quoted_price = (baseline * step_factor).quantize(Decimal("0.01"))
        tiers: list[PriceTier] = []
        if product.reference_quantity >= Decimal("50"):
            list_price = (quoted_price * Decimal("1.12")).quantize(Decimal("0.01"))
            mid_price = (quoted_price * Decimal("1.05")).quantize(Decimal("0.01"))
            tiers = [
                PriceTier(min_qty=Decimal("1"), unit_price=list_price),
                PriceTier(min_qty=Decimal("25"), unit_price=mid_price),
                PriceTier(min_qty=product.reference_quantity, unit_price=quoted_price),
            ]

        # Exercise UoM normalization on chemical/lubricant SKUs measured in KG by returning 1000 G
        cand_pack_qty = product.pack_quantity
        cand_uom = product.base_uom
        if product.base_uom.upper() == "KG" and product.pack_quantity == Decimal("1"):
            cand_pack_qty = Decimal("1000")
            cand_uom = "G"

        formatted_raw = (
            f"{str(quoted_price).replace('.', ',')} €"
            if product.expected_currency == "EUR"
            else f"{quoted_price} {product.expected_currency}"
        )

        return ProviderResponse(
            status=RetrievalStatus.SUCCEEDED,
            http_status=200,
            latency_ms=self._elapsed(t0),
            raw_price_text=formatted_raw,
            candidates=[
                OfferCandidate(
                    supplier_sku=sku,
                    unit_or_pack_price=quoted_price,
                    currency=product.expected_currency,
                    tax_basis=TaxBasis(product.expected_tax_basis),
                    pack_quantity=cand_pack_qty,
                    base_uom=cand_uom,
                    moq=Decimal("1"),
                    in_stock=True,
                    variants=self._load_variants(product),
                    account_context=product.account_context,
                    pricing_scope=PricingScope(product.pricing_scope),
                    tiers=tiers,
                    raw_price_text=formatted_raw,
                    evidence_snippet=json.dumps(
                        {
                            "sku": sku,
                            "price": str(quoted_price),
                            "currency": product.expected_currency,
                            "pack": f"{cand_pack_qty} {cand_uom}",
                            "tax_basis": product.expected_tax_basis,
                        }
                    ),
                )
            ],
        )

    @staticmethod
    def _load_variants(product: Product) -> dict[str, str]:
        try:
            data = json.loads(product.variants_json or "{}")
            return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    @staticmethod
    def _elapsed(t0: float) -> int:
        return max(1, int((time.perf_counter() - t0) * 1000))
