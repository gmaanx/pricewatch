"""Provider abstraction contract and runtime registry."""

from dataclasses import dataclass, field
from typing import Protocol, Sequence

from backend.domain.matching import OfferCandidate
from backend.domain.statuses import RetrievalStatus
from backend.models import Product


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    status: RetrievalStatus
    candidates: Sequence[OfferCandidate] = field(default_factory=tuple)
    http_status: int | None = 200
    latency_ms: int = 0
    diagnostic: str | None = None
    retry_after_seconds: float | None = None
    raw_price_text: str | None = None


class PriceProvider(Protocol):
    provider_key: str

    async def fetch_product(self, product: Product) -> ProviderResponse:
        ...


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, PriceProvider] = {}

    def register(self, provider: PriceProvider) -> None:
        self._providers[provider.provider_key] = provider

    def get(self, provider_key: str) -> PriceProvider | None:
        return self._providers.get(provider_key)

    def keys(self) -> list[str]:
        return sorted(self._providers.keys())
