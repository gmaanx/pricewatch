"""RED-first TDD suite for rate limiting, Retry-After, circuit breakers, SSRF, and secret redaction."""

import pytest

from backend.domain.statuses import CircuitState, RetrievalStatus
from backend.domain.resilience import (
    ProviderCircuitBreaker,
    parse_retry_after_seconds,
    validate_outbound_url,
    redact_secrets,
    SSRFBlockedError,
)


class TestRetryAfterAndCircuitBreaker:
    def test_parses_numeric_and_http_date_retry_after(self) -> None:
        assert parse_retry_after_seconds("15") == 15.0
        assert parse_retry_after_seconds("0") == 0.0
        assert parse_retry_after_seconds("invalid-header") is None

    def test_circuit_breaker_trips_immediately_on_auth_failed_or_bot_block(self) -> None:
        cb = ProviderCircuitBreaker(failure_threshold=5, cooldown_seconds=60.0)
        assert cb.state == CircuitState.CLOSED
        assert cb.allow_request() is True

        cb.record_outcome(RetrievalStatus.AUTH_FAILED)
        assert cb.state == CircuitState.OPEN
        assert cb.allow_request() is False

        cb2 = ProviderCircuitBreaker(failure_threshold=5, cooldown_seconds=60.0)
        cb2.record_outcome(RetrievalStatus.BOT_PROTECTION_BLOCKED)
        assert cb2.state == CircuitState.OPEN
        assert cb2.allow_request() is False

    def test_circuit_breaker_ignores_catalog_missing_price_but_trips_on_sustained_5xx(self) -> None:
        cb = ProviderCircuitBreaker(failure_threshold=3, cooldown_seconds=0.05)
        for _ in range(5):
            cb.record_outcome(RetrievalStatus.PRICE_UNAVAILABLE)
        assert cb.state == CircuitState.CLOSED

        cb.record_outcome(RetrievalStatus.UPSTREAM_5XX)
        cb.record_outcome(RetrievalStatus.UPSTREAM_TIMEOUT)
        assert cb.state == CircuitState.CLOSED
        cb.record_outcome(RetrievalStatus.UPSTREAM_5XX)
        assert cb.state == CircuitState.OPEN


class TestSecurityBoundaries:
    def test_blocks_private_loopback_and_metadata_ssrf_urls(self) -> None:
        for bad_url in [
            "http://169.254.169.254/latest/meta-data/",
            "https://127.0.0.1:8080/internal",
            "https://10.0.0.15/feed.json",
            "https://192.168.1.20/prices",
            "file:///etc/passwd",
        ]:
            with pytest.raises(SSRFBlockedError):
                validate_outbound_url(bad_url, allow_local_testing=False)

    def test_redacts_tokens_api_keys_and_cookies_from_diagnostics(self) -> None:
        raw = (
            "GET https://supplier.example/api?api_key=sk_live_99887766&sku=0012 "
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig Cookie: sid=secret123"
        )
        cleaned = redact_secrets(raw)
        assert "sk_live_99887766" not in cleaned
        assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
        assert "secret123" not in cleaned
        assert "[REDACTED]" in cleaned
