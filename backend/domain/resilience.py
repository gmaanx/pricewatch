"""Rate limiting, Retry-After parsing, circuit breakers, SSRF protection, and secret redaction."""

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import re
import socket
import time
from urllib.parse import urlparse

from backend.domain.statuses import CircuitState, RetrievalStatus


IMMEDIATE_TRIP_STATUSES = frozenset(
    {
        RetrievalStatus.AUTH_FAILED,
        RetrievalStatus.BOT_PROTECTION_BLOCKED,
        RetrievalStatus.ACCESS_DENIED,
    }
)

TRANSIENT_FAILURE_STATUSES = frozenset(
    {
        RetrievalStatus.UPSTREAM_5XX,
        RetrievalStatus.UPSTREAM_TIMEOUT,
        RetrievalStatus.RATE_LIMITED,
    }
)


class SSRFBlockedError(ValueError):
    """Raised when an outbound URL violates scheme or private-network SSRF rules."""


def parse_retry_after_seconds(header_value: str | None, *, now_utc: datetime | None = None) -> float | None:
    if not header_value:
        return None
    cleaned = header_value.strip()
    if not cleaned:
        return None
    try:
        seconds = float(cleaned)
        if seconds >= 0 and seconds < 86_400:
            return seconds
    except ValueError:
        pass

    try:
        parsed_dt = parsedate_to_datetime(cleaned)
        if parsed_dt.tzinfo is None:
            parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
        ref = now_utc or datetime.now(timezone.utc)
        return max(0.0, (parsed_dt - ref).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None


class ProviderCircuitBreaker:
    """State-machine circuit breaker per supplier/provider."""

    def __init__(self, failure_threshold: int = 5, cooldown_seconds: float = 120.0) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_seconds = max(0.01, cooldown_seconds)
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at_monotonic: float | None = None
        self._trip_reason: str | None = None
        self._half_open_probe_inflight = False

    @property
    def state(self) -> CircuitState:
        if self._state == CircuitState.OPEN and self._opened_at_monotonic is not None:
            if (time.monotonic() - self._opened_at_monotonic) >= self.cooldown_seconds:
                self._state = CircuitState.HALF_OPEN
                self._half_open_probe_inflight = False
        return self._state

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    @property
    def trip_reason(self) -> str | None:
        return self._trip_reason

    def allow_request(self) -> bool:
        current = self.state
        if current == CircuitState.CLOSED:
            return True
        if current == CircuitState.HALF_OPEN and not self._half_open_probe_inflight:
            self._half_open_probe_inflight = True
            return True
        return False

    def record_outcome(self, status: RetrievalStatus, reason: str | None = None) -> None:
        if status == RetrievalStatus.SUCCEEDED:
            self._consecutive_failures = 0
            self._state = CircuitState.CLOSED
            self._opened_at_monotonic = None
            self._trip_reason = None
            self._half_open_probe_inflight = False
            return

        if status in IMMEDIATE_TRIP_STATUSES:
            self._consecutive_failures += 1
            self._trip(reason or f"Immediate safety trip on {status.value}")
            return

        if status in TRANSIENT_FAILURE_STATUSES:
            self._consecutive_failures += 1
            if self._state == CircuitState.HALF_OPEN or self._consecutive_failures >= self.failure_threshold:
                self._trip(reason or f"Reached {self._consecutive_failures} consecutive transient failures ({status.value})")
            return

        # Business/catalog outcomes (PRICE_UNAVAILABLE, VARIANT_MISMATCH, PACK_MISMATCH, NOT_FOUND)
        # do not indicate transport/auth failure and do not trip the provider circuit breaker.
        if self._state == CircuitState.HALF_OPEN:
            self._state = CircuitState.CLOSED
            self._half_open_probe_inflight = False

    def reset(self) -> None:
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at_monotonic = None
        self._trip_reason = None
        self._half_open_probe_inflight = False

    def _trip(self, reason: str) -> None:
        self._state = CircuitState.OPEN
        self._opened_at_monotonic = time.monotonic()
        self._trip_reason = reason
        self._half_open_probe_inflight = False


class AsyncTokenBucketLimiter:
    """Conservative per-provider async token bucket supporting Retry-After pauses."""

    def __init__(self, requests_per_minute: int = 30, max_concurrency: int = 2) -> None:
        self.requests_per_minute = max(1, requests_per_minute)
        self.refill_per_sec = self.requests_per_minute / 60.0
        self.capacity = float(max(1, min(self.requests_per_minute, 10)))
        self._tokens = self.capacity
        self._last_refill = time.monotonic()
        self._paused_until = 0.0
        self._lock = asyncio.Lock()
        self.semaphore = asyncio.Semaphore(max(1, max_concurrency))

    def pause_for(self, seconds: float) -> None:
        if seconds > 0:
            self._paused_until = max(self._paused_until, time.monotonic() + min(seconds, 300.0))

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._paused_until > now:
                await asyncio.sleep(self._paused_until - now)
                now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_per_sec)
            self._last_refill = now
            if self._tokens < 1.0:
                wait_sec = (1.0 - self._tokens) / self.refill_per_sec
                await asyncio.sleep(wait_sec)
                self._last_refill = time.monotonic()
                self._tokens = 0.0
            else:
                self._tokens -= 1.0


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_outbound_url(url: str, *, allow_local_testing: bool = False) -> str:
    parsed = urlparse(url.strip())
    allowed_schemes = {"https", "http"} if allow_local_testing else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise SSRFBlockedError(f"Outbound URL scheme '{parsed.scheme}' is not permitted.")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SSRFBlockedError("Outbound URL is missing a valid hostname.")

    if allow_local_testing and host in {"127.0.0.1", "localhost", "testserver"}:
        return url.strip()

    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local") or host.endswith(".internal"):
        raise SSRFBlockedError(f"Outbound hostname '{host}' is blocked by SSRF policy.")

    # Direct IP literal check
    try:
        if _is_forbidden_ip(host):
            raise SSRFBlockedError(f"Outbound IP '{host}' is blocked by SSRF policy.")
        return url.strip()
    except ValueError:
        pass

    # Resolve DNS if possible and verify all returned addresses are public
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
        for info in infos:
            addr = info[4][0]
            if _is_forbidden_ip(addr):
                raise SSRFBlockedError(f"Resolved IP '{addr}' for '{host}' is blocked by SSRF policy.")
    except socket.gaierror:
        # Allow syntactically valid public hostnames in offline unit environments while still blocking private literals
        pass

    return url.strip()


_SECRET_PATTERNS = [
    (re.compile(r"(?i)(Authorization\s*:\s*(?:Bearer|Basic|Token)\s+)[^\s,;\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(Cookie\s*:\s*)[^\r\n\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(Set-Cookie\s*:\s*)[^\r\n\"']+"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)([?&](?:api[_-]?key|token|access[_-]?token|secret|password|auth|sig|key)=)[^&\s\"']+"
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\b(?:sk_live|sk_test|rk_live|ghp|pat)_[A-Za-z0-9]{8,}\b"), "[REDACTED]"),
]


def redact_secrets(text: str | None) -> str:
    if not text:
        return ""
    result = text
    for pattern, repl in _SECRET_PATTERNS:
        result = pattern.sub(repl, result)
    return result
