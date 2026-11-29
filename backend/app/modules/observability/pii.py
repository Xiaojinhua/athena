"""Lightweight PII and secret redaction hook for observability logs."""

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_API_KEY_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|ath_[A-Za-z0-9_-]{12,})\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")


def redact_pii(text: str) -> str:
    """Mask emails, API keys, and mainland mobile numbers before persisting trace previews."""
    if not text:
        return text
    text = _API_KEY_RE.sub("[REDACTED_API_KEY]", text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    return text
