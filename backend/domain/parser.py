"""Deterministic localized monetary parser enforcing missing-vs-zero B2B invariants."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

from backend.domain.statuses import RetrievalStatus


CURRENCY_TOKENS: dict[str, str] = {
    "EUR": "EUR",
    "€": "EUR",
    "USD": "USD",
    "$": "USD",
    "US$": "USD",
    "GBP": "GBP",
    "£": "GBP",
    "CHF": "CHF",
    "JPY": "JPY",
    "¥": "JPY",
    "VND": "VND",
    "₫": "VND",
}

AUTH_MARKERS = (
    "login",
    "sign in",
    "log in",
    "account required",
    "trade account",
    "anmelden",
)

MISSING_PRICE_MARKERS = (
    "poa",
    "call",
    "quote",
    "request price",
    "on request",
    "auf anfrage",
    "n/a",
    "na",
    "none",
    "unavailable",
    "out of stock",
    "tbd",
    "—",
    "–",
    "-",
)

LOCALE_DECIMAL_SEP: dict[str, str] = {
    "en_US": ".",
    "en_GB": ".",
    "de_CH": ".",
    "de_DE": ",",
    "fr_FR": ",",
    "nl_NL": ",",
    "es_ES": ",",
    "it_IT": ",",
    "vi_VN": ",",
}


@dataclass(frozen=True, slots=True)
class ParsedPriceResult:
    status: RetrievalStatus
    amount: Decimal | None
    currency: str | None
    detected_currency: str | None = None
    raw_text: str | None = None
    diagnostic: str | None = None


def _detect_currency(text: str) -> tuple[str | None, str]:
    cleaned = text
    detected: str | None = None
    for token in sorted(CURRENCY_TOKENS.keys(), key=len, reverse=True):
        if token.isalpha():
            pattern = rf"(?i)\b{re.escape(token)}\b"
            if re.search(pattern, cleaned):
                detected = CURRENCY_TOKENS[token]
                cleaned = re.sub(pattern, " ", cleaned)
                break
        else:
            if token in cleaned:
                detected = CURRENCY_TOKENS[token]
                cleaned = cleaned.replace(token, " ")
                break
    return detected, cleaned.strip()


def parse_localized_price(
    raw_value: str | Decimal | int | None,
    *,
    expected_currency: str = "EUR",
    locale: str | None = "en_US",
) -> ParsedPriceResult:
    expected_curr = expected_currency.upper().strip()

    if raw_value is None:
        return ParsedPriceResult(
            status=RetrievalStatus.PRICE_UNAVAILABLE,
            amount=None,
            currency=None,
            raw_text=None,
            diagnostic="Missing price field (null).",
        )

    if isinstance(raw_value, Decimal):
        if raw_value < Decimal("0"):
            return ParsedPriceResult(
                status=RetrievalStatus.PARSE_ERROR,
                amount=None,
                currency=None,
                raw_text=str(raw_value),
                diagnostic="Negative price rejected.",
            )
        return ParsedPriceResult(
            status=RetrievalStatus.SUCCEEDED,
            amount=raw_value,
            currency=expected_curr,
            detected_currency=expected_curr,
            raw_text=str(raw_value),
        )

    if isinstance(raw_value, int):
        return parse_localized_price(Decimal(raw_value), expected_currency=expected_curr, locale=locale)

    text = str(raw_value).strip()
    if not text:
        return ParsedPriceResult(
            status=RetrievalStatus.PRICE_UNAVAILABLE,
            amount=None,
            currency=None,
            raw_text=text,
            diagnostic="Blank price field.",
        )

    lower = text.lower()
    if any(marker in lower for marker in AUTH_MARKERS):
        return ParsedPriceResult(
            status=RetrievalStatus.AUTH_REQUIRED,
            amount=None,
            currency=None,
            raw_text=text,
            diagnostic="Price hidden behind supplier authentication prompt.",
        )

    if lower in MISSING_PRICE_MARKERS or (
        not any(ch.isdigit() for ch in lower) and any(m in lower for m in MISSING_PRICE_MARKERS)
    ):
        return ParsedPriceResult(
            status=RetrievalStatus.PRICE_UNAVAILABLE,
            amount=None,
            currency=None,
            raw_text=text,
            diagnostic=f"Supplier indicated price unavailable: '{text}'.",
        )

    detected_currency, numeric_part = _detect_currency(text)
    if detected_currency and detected_currency != expected_curr:
        return ParsedPriceResult(
            status=RetrievalStatus.CURRENCY_MISMATCH,
            amount=None,
            currency=None,
            detected_currency=detected_currency,
            raw_text=text,
            diagnostic=f"Expected {expected_curr} but detected {detected_currency}.",
        )

    # Remove Unicode spaces and apostrophe thousands separators
    normalized = re.sub(r"[\s\u00a0\u202f']", "", numeric_part)
    if not re.fullmatch(r"[+-]?[0-9][0-9.,]*", normalized):
        return ParsedPriceResult(
            status=RetrievalStatus.PARSE_ERROR,
            amount=None,
            currency=None,
            detected_currency=detected_currency,
            raw_text=text,
            diagnostic=f"Unparseable numeric string '{text}'.",
        )

    has_dot = "." in normalized
    has_comma = "," in normalized

    if has_dot and has_comma:
        if normalized.rfind(",") > normalized.rfind("."):
            # 1.234,56 -> 1234.56
            canonical = normalized.replace(".", "").replace(",", ".")
        else:
            # 1,234.56 -> 1234.56
            canonical = normalized.replace(",", "")
    elif has_comma or has_dot:
        sep = "," if has_comma else "."
        parts = normalized.lstrip("+-").split(sep)
        if len(parts) > 2:
            # Repeated separator must be thousands grouping (e.g., 1,234,567)
            if all(len(p) == 3 for p in parts[1:]):
                canonical = normalized.replace(sep, "")
            else:
                return ParsedPriceResult(
                    status=RetrievalStatus.PARSE_ERROR,
                    amount=None,
                    currency=None,
                    raw_text=text,
                    diagnostic=f"Malformed grouping separator in '{text}'.",
                )
        else:
            trailing = parts[1]
            if len(trailing) == 3 and locale is None:
                return ParsedPriceResult(
                    status=RetrievalStatus.PARSE_ERROR,
                    amount=None,
                    currency=None,
                    raw_text=text,
                    diagnostic=f"Ambiguous 3-digit separator in '{text}' without explicit locale.",
                )
            expected_dec = LOCALE_DECIMAL_SEP.get(locale or "en_US", ".")
            if sep == expected_dec:
                canonical = normalized.replace(",", ".")
            elif len(trailing) == 3 and parts[0] != "0":
                canonical = normalized.replace(sep, "")
            else:
                canonical = normalized.replace(",", ".")
    else:
        canonical = normalized

    try:
        dec = Decimal(canonical)
    except InvalidOperation:
        return ParsedPriceResult(
            status=RetrievalStatus.PARSE_ERROR,
            amount=None,
            currency=None,
            raw_text=text,
            diagnostic=f"Invalid decimal representation '{canonical}'.",
        )

    if dec < Decimal("0"):
        return ParsedPriceResult(
            status=RetrievalStatus.PARSE_ERROR,
            amount=None,
            currency=None,
            raw_text=text,
            diagnostic=f"Negative price '{dec}' rejected.",
        )

    return ParsedPriceResult(
        status=RetrievalStatus.SUCCEEDED,
        amount=dec,
        currency=detected_currency or expected_curr,
        detected_currency=detected_currency or expected_curr,
        raw_text=text,
    )
