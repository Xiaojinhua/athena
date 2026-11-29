"""Security primitives: password hashing, JWT, API keys, and secret encryption."""

import hashlib
import secrets


def generate_api_key(prefix: str = "ath") -> tuple[str, str, str]:
    """Generate a new API key returning (plaintext_key, key_prefix, sha256_hash)."""
    raw = secrets.token_urlsafe(32)
    plaintext = f"{prefix}_{raw}"
    key_prefix = plaintext[:12]
    key_hash = hashlib.sha256(plaintext.encode("utf-8")).hexdigest()
    return plaintext, key_prefix, key_hash


def hash_api_key(plaintext_key: str) -> str:
    """Return SHA-256 hex digest of an API key for constant-time DB lookup."""
    return hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()
