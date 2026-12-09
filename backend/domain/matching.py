"""Exact SKU, variant, pack/UoM, volume-tier resolution, and Comparability Key logic."""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import json
from typing import Mapping, Sequence

from backend.domain.statuses import PricingScope, RetrievalStatus, TaxBasis

STORAGE_QUANT = Decimal("0.000001")
PCT_QUANT = Decimal("0.0001")

# Deterministic physical UoM conversion factors to canonical base dimension
# (dimension_family, multiplier_to_family_base)
UOM_DIMENSIONS: dict[str, tuple[str, Decimal]] = {
    "EA": ("COUNT", Decimal("1")),
    "PC": ("COUNT", Decimal("1")),
    "PCS": ("COUNT", Decimal("1")),
    "UNIT": ("COUNT", Decimal("1")),
    "G": ("MASS", Decimal("1")),
    "KG": ("MASS", Decimal("1000")),
    "MG": ("MASS", Decimal("0.001")),
    "ML": ("VOLUME", Decimal("1")),
    "L": ("VOLUME", Decimal("1000")),
    "MM": ("LENGTH", Decimal("1")),
    "CM": ("LENGTH", Decimal("10")),
    "M": ("LENGTH", Decimal("1000")),
    "SQM": ("AREA", Decimal("1")),
}


def canonical_variant_signature(variants: Mapping[str, str] | None) -> str:
    if not variants:
        return "{}"
    cleaned = {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in sorted(variants.items(), key=lambda kv: str(kv[0]).strip().lower())
        if str(k).strip()
    }
    return json.dumps(cleaned, separators=(",", ":"), sort_keys=True)


def normalize_uom_quantity(quantity: Decimal, uom: str) -> tuple[str, Decimal, str]:
    code = uom.strip().upper()
    if code in UOM_DIMENSIONS:
        family, factor = UOM_DIMENSIONS[code]
        return family, quantity * factor, code
    return f"CUSTOM:{code}", quantity, code


@dataclass(frozen=True, slots=True)
class PriceTier:
    min_qty: Decimal
    unit_price: Decimal
    max_qty: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ProductSpec:
    supplier_sku: str
    expected_variants: Mapping[str, str] = field(default_factory=dict)
    pack_quantity: Decimal = Decimal("1")
    base_uom: str = "EA"
    reference_quantity: Decimal = Decimal("1")
    expected_currency: str = "EUR"
    expected_tax_basis: TaxBasis = TaxBasis.EX_TAX
    account_context: str = "PUBLIC"
    pricing_scope: PricingScope = PricingScope.PUBLIC_LIST


@dataclass(frozen=True, slots=True)
class OfferCandidate:
    supplier_sku: str
    unit_or_pack_price: Decimal | None
    currency: str | None
    tax_basis: TaxBasis = TaxBasis.EX_TAX
    pack_quantity: Decimal = Decimal("1")
    base_uom: str = "EA"
    moq: Decimal = Decimal("1")
    in_stock: bool | None = True
    variants: Mapping[str, str] = field(default_factory=dict)
    account_context: str = "PUBLIC"
    pricing_scope: PricingScope = PricingScope.PUBLIC_LIST
    tiers: Sequence[PriceTier] = field(default_factory=tuple)
    raw_price_text: str | None = None
    evidence_snippet: str | None = None


@dataclass(frozen=True, slots=True)
class MatchEvaluation:
    status: RetrievalStatus
    effective_pack_price: Decimal | None = None
    normalized_unit_price: Decimal | None = None
    applied_tier_min_qty: Decimal | None = None
    comparability_key: str | None = None
    matched_candidate: OfferCandidate | None = None
    diagnostic: str | None = None


@dataclass(frozen=True, slots=True)
class ComparabilitySnapshot:
    comparability_key: str
    price: Decimal
    currency: str


def build_comparability_key(spec: ProductSpec, applied_tier_min_qty: Decimal) -> str:
    family, base_qty, _ = normalize_uom_quantity(spec.pack_quantity, spec.base_uom)
    v_sig = canonical_variant_signature(spec.expected_variants)
    return (
        f"{spec.supplier_sku.strip()}|{v_sig}|{family}:{base_qty.normalize()}|"
        f"tier:{applied_tier_min_qty.normalize()}|{spec.expected_tax_basis.value}|"
        f"{spec.expected_currency.upper().strip()}|{spec.pricing_scope.value}:{spec.account_context.strip()}"
    )


def _variants_match(expected: Mapping[str, str], actual: Mapping[str, str]) -> tuple[bool, bool]:
    """Returns (matches_all_expected, is_exact_keyset)."""
    exp_norm = {str(k).strip().lower(): str(v).strip().lower() for k, v in expected.items() if str(k).strip()}
    act_norm = {str(k).strip().lower(): str(v).strip().lower() for k, v in actual.items() if str(k).strip()}
    for k, exp_val in exp_norm.items():
        if act_norm.get(k) != exp_val:
            return False, False
    return True, set(exp_norm.keys()) == set(act_norm.keys())


def resolve_tier_price(
    base_price: Decimal | None,
    tiers: Sequence[PriceTier],
    reference_quantity: Decimal,
) -> tuple[Decimal | None, Decimal]:
    if not tiers:
        return base_price, Decimal("1")

    eligible = [
        t
        for t in sorted(tiers, key=lambda item: item.min_qty)
        if t.min_qty <= reference_quantity and (t.max_qty is None or reference_quantity <= t.max_qty)
    ]
    if eligible:
        chosen = eligible[-1]
        return chosen.unit_price, chosen.min_qty

    lowest = sorted(tiers, key=lambda item: item.min_qty)[0]
    if base_price is not None and reference_quantity < lowest.min_qty:
        return base_price, Decimal("1")
    return lowest.unit_price, lowest.min_qty


def evaluate_offer_against_spec(
    spec: ProductSpec,
    candidates: Sequence[OfferCandidate],
) -> MatchEvaluation:
    if not candidates:
        return MatchEvaluation(
            status=RetrievalStatus.NOT_FOUND,
            diagnostic=f"No offer candidates returned for SKU '{spec.supplier_sku}'.",
        )

    target_sku = spec.supplier_sku.strip()
    sku_matched = [c for c in candidates if c.supplier_sku.strip() == target_sku]
    if not sku_matched:
        observed_skus = ", ".join(sorted({c.supplier_sku.strip() for c in candidates})[:4])
        return MatchEvaluation(
            status=RetrievalStatus.NOT_FOUND,
            diagnostic=f"Exact SKU '{target_sku}' not found (received: {observed_skus}).",
        )

    variant_compatible: list[tuple[OfferCandidate, bool]] = []
    for cand in sku_matched:
        ok, exact_keys = _variants_match(spec.expected_variants, cand.variants)
        if ok:
            variant_compatible.append((cand, exact_keys))

    if not variant_compatible:
        return MatchEvaluation(
            status=RetrievalStatus.VARIANT_MISMATCH,
            diagnostic=(
                f"SKU '{target_sku}' variant mismatch: expected {dict(spec.expected_variants)}, "
                f"received {dict(sku_matched[0].variants)}."
            ),
        )

    exact_matches = [c for c, is_exact in variant_compatible if is_exact]
    selected_pool = exact_matches if len(exact_matches) == 1 else [c for c, _ in variant_compatible]

    if len(selected_pool) > 1:
        return MatchEvaluation(
            status=RetrievalStatus.AMBIGUOUS_MATCH,
            diagnostic=(
                f"Ambiguous match for SKU '{target_sku}': {len(selected_pool)} distinct variant offers "
                "matched without deterministic disambiguation."
            ),
        )

    cand = selected_pool[0]

    # Validate account context / pricing scope
    if cand.account_context.strip() != spec.account_context.strip() or cand.pricing_scope != spec.pricing_scope:
        return MatchEvaluation(
            status=RetrievalStatus.ACCESS_DENIED,
            diagnostic=(
                f"Account pricing context mismatch: expected {spec.pricing_scope}:{spec.account_context}, "
                f"received {cand.pricing_scope}:{cand.account_context}."
            ),
        )

    # Validate tax basis
    if cand.tax_basis != spec.expected_tax_basis:
        return MatchEvaluation(
            status=RetrievalStatus.PARSE_ERROR,
            diagnostic=f"Tax basis mismatch: expected {spec.expected_tax_basis}, received {cand.tax_basis}.",
        )

    # Validate pack size & UoM dimension equivalence
    exp_family, exp_base_qty, _ = normalize_uom_quantity(spec.pack_quantity, spec.base_uom)
    act_family, act_base_qty, _ = normalize_uom_quantity(cand.pack_quantity, cand.base_uom)
    if exp_family != act_family or exp_base_qty != act_base_qty:
        return MatchEvaluation(
            status=RetrievalStatus.PACK_MISMATCH,
            diagnostic=(
                f"Pack/UoM mismatch for SKU '{target_sku}': expected {spec.pack_quantity} {spec.base_uom}, "
                f"received {cand.pack_quantity} {cand.base_uom}."
            ),
        )

    # Validate currency
    if cand.currency is not None and cand.currency.upper().strip() != spec.expected_currency.upper().strip():
        return MatchEvaluation(
            status=RetrievalStatus.CURRENCY_MISMATCH,
            diagnostic=f"Currency mismatch: expected {spec.expected_currency}, received {cand.currency}.",
        )

    resolved_price, tier_min = resolve_tier_price(cand.unit_or_pack_price, cand.tiers, spec.reference_quantity)
    if resolved_price is None:
        return MatchEvaluation(
            status=RetrievalStatus.PRICE_UNAVAILABLE,
            matched_candidate=cand,
            diagnostic=f"SKU '{target_sku}' matched, but supplier returned no numeric price.",
        )

    quant_pack_price = resolved_price.quantize(STORAGE_QUANT, rounding=ROUND_HALF_UP)
    divisor = spec.pack_quantity if spec.pack_quantity > Decimal("0") else Decimal("1")
    unit_price = (quant_pack_price / divisor).quantize(STORAGE_QUANT, rounding=ROUND_HALF_UP)
    comp_key = build_comparability_key(spec, tier_min)

    return MatchEvaluation(
        status=RetrievalStatus.SUCCEEDED,
        effective_pack_price=quant_pack_price,
        normalized_unit_price=unit_price,
        applied_tier_min_qty=tier_min,
        comparability_key=comp_key,
        matched_candidate=cand,
    )


def compute_comparable_delta(
    previous: ComparabilitySnapshot,
    current: ComparabilitySnapshot,
) -> tuple[Decimal, Decimal | None]:
    if previous.comparability_key != current.comparability_key or previous.currency != current.currency:
        raise ValueError(
            f"Incompatible price observations cannot be compared: "
            f"'{previous.comparability_key}' vs '{current.comparability_key}'."
        )
    delta_abs = (current.price - previous.price).quantize(STORAGE_QUANT, rounding=ROUND_HALF_UP)
    if previous.price == Decimal("0"):
        delta_pct = Decimal("0.0000") if current.price == Decimal("0") else None
    else:
        delta_pct = ((delta_abs / previous.price) * Decimal("100")).quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    return delta_abs, delta_pct
