"""Security primitives: password hashing, JWT, API keys, and AES-GCM secret encryption."""

import base64
import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import bcrypt
import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user_id: UUID, tenant_id: UUID) -> str:
    """Create a signed JWT carrying user_id (sub) and tenant_id (tid)."""
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "tid": str(tenant_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])


def generate_api_key(prefix: str = "ath") -> tuple[str, str, str]:
    """Generate a new API key returning (plaintext_key, key_prefix, sha256_hash)."""
    raw = secrets.token_urlsafe(32)
    plaintext = f"{prefix}_{raw}"
    key_prefix = plaintext[:12]
    key_hash = hashlib.sha256(plaintext.encode("utf-8")).hexdigest()
    return plaintext, key_prefix, key_hash


def hash_api_key(plaintext_key: str) -> str:
    """Return SHA-256 hex digest of an API key for DB lookup."""
    return hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()


def _derive_aes_key() -> bytes:
    """Derive a 32-byte AES-256 key from MASTER_ENCRYPTION_KEY."""
    settings = get_settings()
    return hashlib.sha256(settings.master_encryption_key.encode("utf-8")).digest()


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive string (e.g. LLM API key) using AES-256-GCM."""
    key = _derive_aes_key()
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_secret(token: str) -> str:
    """Decrypt an AES-256-GCM encrypted secret."""
    key = _derive_aes_key()
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ciphertext = raw[:12], raw[12:]
    return AESGCM(key).decrypt(nonce, ciphertext, None).decode("utf-8")


def mask_secret(plaintext: str) -> str:
    """Return a safe masked representation of an API key for UI display."""
    if len(plaintext) <= 8:
        return "****"
    return f"{plaintext[:4]}...{plaintext[-4:]}"
