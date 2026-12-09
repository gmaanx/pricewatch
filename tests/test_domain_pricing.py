"""RED-first TDD suite for B2B pricing semantics, localized parsing, and comparability."""

from decimal import Decimal
import pytest

from backend.domain.statuses import RetrievalStatus, TaxBasis, PricingScope
from backend.domain.parser import parse_localized_price
from backend.domain.matching import (
    ProductSpec,
    OfferCandidate,
    PriceTier,
    evaluate_offer_against_spec,
    compute_comparable_delta,
    ComparabilitySnapshot,
)


class TestLocalizedPriceParsing:
    def test_missing_price_markers_never_become_zero(self) -> None:
        for raw in ["", "   ", None, "POA", "Call for quote", "N/A", "-", "Out of stock"]:
            parsed = parse_localized_price(raw, expected_currency="EUR", locale="de_DE")
            assert parsed.status == RetrievalStatus.PRICE_UNAVAILABLE
            assert parsed.amount is None
            assert parsed.amount != Decimal("0.00")

    def test_login_wall_marker_classified_as_auth_required(self) -> None:
        parsed = parse_localized_price("Login to view your trade price", expected_currency="EUR", locale="en_US")
        assert parsed.status == RetrievalStatus.AUTH_REQUIRED
        assert parsed.amount is None

    def test_genuine_zero_price_is_accepted_as_decimal_zero(self) -> None:
        parsed = parse_localized_price("0,00 €", expected_currency="EUR", locale="de_DE")
        assert parsed.status == RetrievalStatus.SUCCEEDED
        assert parsed.amount == Decimal("0.00")
        assert parsed.currency == "EUR"

    def test_localized_european_us_french_and_swiss_formats(self) -> None:
        de = parse_localized_price("1.234,56 €", expected_currency="EUR", locale="de_DE")
        assert de.status == RetrievalStatus.SUCCEEDED
        assert de.amount == Decimal("1234.56")
        assert de.currency == "EUR"

        us = parse_localized_price("$1,234.56", expected_currency="USD", locale="en_US")
        assert us.status == RetrievalStatus.SUCCEEDED
        assert us.amount == Decimal("1234.56")
        assert us.currency == "USD"

        fr = parse_localized_price("1\u202f234,56 EUR", expected_currency="EUR", locale="fr_FR")
        assert fr.status == RetrievalStatus.SUCCEEDED
        assert fr.amount == Decimal("1234.56")

        ch = parse_localized_price("CHF 1'234.50", expected_currency="CHF", locale="de_CH")
        assert ch.status == RetrievalStatus.SUCCEEDED
        assert ch.amount == Decimal("1234.50")
        assert ch.currency == "CHF"

    def test_ambiguous_three_digit_separator_without_locale_fails_closed(self) -> None:
        parsed = parse_localized_price("1,250", expected_currency="USD", locale=None)
        assert parsed.status == RetrievalStatus.PARSE_ERROR
        assert parsed.amount is None

    def test_currency_conflict_detected_immediately(self) -> None:
        parsed = parse_localized_price("$89.50", expected_currency="EUR", locale="en_US")
        assert parsed.status == RetrievalStatus.CURRENCY_MISMATCH
        assert parsed.detected_currency == "USD"


class TestProductMatchingAndComparability:
    def _base_spec(self) -> ProductSpec:
        return ProductSpec(
            supplier_sku="00048210",
            expected_variants={"voltage": "24V", "material": "SS316"},
            pack_quantity=Decimal("50"),
            base_uom="EA",
            reference_quantity=Decimal("100"),
            expected_currency="EUR",
            expected_tax_basis=TaxBasis.EX_TAX,
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
        )

    def test_preserves_leading_zero_sku_mismatch(self) -> None:
        spec = self._base_spec()
        candidate = OfferCandidate(
            supplier_sku="48210",  # missing leading zeros!
            unit_or_pack_price=Decimal("125.00"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("50"),
            base_uom="EA",
            variants={"voltage": "24V", "material": "SS316"},
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
        )
        verdict = evaluate_offer_against_spec(spec, [candidate])
        assert verdict.status == RetrievalStatus.NOT_FOUND

    def test_rejects_ambiguous_multi_variant_candidates(self) -> None:
        spec = self._base_spec()
        c1 = OfferCandidate(
            supplier_sku="00048210",
            unit_or_pack_price=Decimal("125.00"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("50"),
            base_uom="EA",
            variants={"voltage": "24V", "material": "SS316", "finish": "matte"},
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
        )
        c2 = OfferCandidate(
            supplier_sku="00048210",
            unit_or_pack_price=Decimal("131.00"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("50"),
            base_uom="EA",
            variants={"voltage": "24V", "material": "SS316", "finish": "polished"},
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
        )
        verdict = evaluate_offer_against_spec(spec, [c1, c2])
        assert verdict.status == RetrievalStatus.AMBIGUOUS_MATCH
        assert verdict.effective_pack_price is None

    def test_rejects_variant_mismatch(self) -> None:
        spec = self._base_spec()
        candidate = OfferCandidate(
            supplier_sku="00048210",
            unit_or_pack_price=Decimal("125.00"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("50"),
            base_uom="EA",
            variants={"voltage": "12V", "material": "SS316"},
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
        )
        verdict = evaluate_offer_against_spec(spec, [candidate])
        assert verdict.status == RetrievalStatus.VARIANT_MISMATCH

    def test_rejects_pack_size_shrinkflation_mismatch(self) -> None:
        spec = self._base_spec()
        candidate = OfferCandidate(
            supplier_sku="00048210",
            unit_or_pack_price=Decimal("115.00"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("40"),  # Box of 40 instead of Box of 50!
            base_uom="EA",
            variants={"voltage": "24V", "material": "SS316"},
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
        )
        verdict = evaluate_offer_against_spec(spec, [candidate])
        assert verdict.status == RetrievalStatus.PACK_MISMATCH

    def test_normalizes_compatible_physical_uom_kg_and_g(self) -> None:
        spec = ProductSpec(
            supplier_sku="CHEM-099",
            expected_variants={},
            pack_quantity=Decimal("1"),
            base_uom="KG",
            reference_quantity=Decimal("1"),
            expected_currency="EUR",
            expected_tax_basis=TaxBasis.EX_TAX,
        )
        candidate = OfferCandidate(
            supplier_sku="CHEM-099",
            unit_or_pack_price=Decimal("48.60"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("1000"),
            base_uom="G",
            variants={},
        )
        verdict = evaluate_offer_against_spec(spec, [candidate])
        assert verdict.status == RetrievalStatus.SUCCEEDED
        assert verdict.effective_pack_price == Decimal("48.600000")
        assert verdict.normalized_unit_price == Decimal("48.600000")

    def test_resolves_quantity_tier_at_reference_quantity(self) -> None:
        spec = self._base_spec()  # reference_quantity = 100
        candidate = OfferCandidate(
            supplier_sku="00048210",
            unit_or_pack_price=Decimal("140.00"),
            currency="EUR",
            tax_basis=TaxBasis.EX_TAX,
            pack_quantity=Decimal("50"),
            base_uom="EA",
            variants={"voltage": "24V", "material": "SS316"},
            account_context="CONTRACT-EU-01",
            pricing_scope=PricingScope.CONTRACT_FIXED,
            tiers=[
                PriceTier(min_qty=Decimal("1"), unit_price=Decimal("140.00")),
                PriceTier(min_qty=Decimal("50"), unit_price=Decimal("128.00")),
                PriceTier(min_qty=Decimal("100"), unit_price=Decimal("119.50")),
                PriceTier(min_qty=Decimal("500"), unit_price=Decimal("105.00")),
            ],
        )
        verdict = evaluate_offer_against_spec(spec, [candidate])
        assert verdict.status == RetrievalStatus.SUCCEEDED
        assert verdict.applied_tier_min_qty == Decimal("100")
        assert verdict.effective_pack_price == Decimal("119.500000")
        assert verdict.normalized_unit_price == Decimal("2.390000")  # 119.50 / 50 EA

    def test_blocks_delta_across_incompatible_comparability_keys(self) -> None:
        prev = ComparabilitySnapshot(
            comparability_key="SKU1|v1|50:EA|tier:100|EX_TAX|EUR|CONTRACT-EU-01",
            price=Decimal("120.000000"),
            currency="EUR",
        )
        curr_wrong_tax = ComparabilitySnapshot(
            comparability_key="SKU1|v1|50:EA|tier:100|INC_TAX|EUR|CONTRACT-EU-01",
            price=Decimal("142.800000"),
            currency="EUR",
        )
        with pytest.raises(ValueError, match="Incompatible"):
            compute_comparable_delta(prev, curr_wrong_tax)

        curr_valid = ComparabilitySnapshot(
            comparability_key="SKU1|v1|50:EA|tier:100|EX_TAX|EUR|CONTRACT-EU-01",
            price=Decimal("126.000000"),
            currency="EUR",
        )
        delta_abs, delta_pct = compute_comparable_delta(prev, curr_valid)
        assert delta_abs == Decimal("6.000000")
        assert delta_pct == Decimal("5.0000")
