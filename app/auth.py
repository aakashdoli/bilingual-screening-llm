"""Reviewer authentication using env-configured password hash and HMAC-SHA256 tokens.

Environment variables (NEVER commit real secrets to git):
  - REVIEWER_PASSWORD_HASH : PBKDF2-SHA256 hash (`pbkdf2_sha256$<iters>$<salt_hex>$<digest_hex>`)
  - REVIEWER_AUTH_SECRET   : Random secret key used to sign/verify bearer tokens
  - REVIEWER_TOKEN_TTL_SECONDS : Optional token lifetime in seconds (default 28800 = 8 hours)

Generate a password hash for your local `.env`:
  .venv/bin/python -m app.auth "your-strong-password"
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_DEFAULT_ITERATIONS = 310_000
_DEFAULT_TTL_SECONDS = 8 * 3600
_BEARER_SCHEME = HTTPBearer(auto_error=False)


def hash_password(password: str, iterations: int = _DEFAULT_ITERATIONS) -> str:
    """Create a salted PBKDF2-HMAC-SHA256 password hash string."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not password or not stored_hash:
        return False
    try:
        scheme, iter_str, salt_hex, digest_hex = stored_hash.strip().split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except Exception:
        return False
    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(computed, expected)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(token_part: str) -> bytes:
    padding = "=" * (-len(token_part) % 4)
    return base64.urlsafe_b64decode(token_part + padding)


def create_access_token(
    secret: str,
    subject: str = "reviewer",
    ttl_seconds: Optional[int] = None,
) -> tuple[str, int]:
    """Create a signed HMAC-SHA256 bearer token `(token, ttl_seconds)`."""
    ttl = ttl_seconds or int(os.environ.get("REVIEWER_TOKEN_TTL_SECONDS", str(_DEFAULT_TTL_SECONDS)))
    now = int(time.time())
    payload = {
        "sub": subject,
        "role": "reviewer",
        "iat": now,
        "exp": now + ttl,
        "jti": secrets.token_hex(8),
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}", ttl


def verify_access_token(token: str, secret: str) -> Optional[dict]:
    """Verify signature and expiration of a reviewer bearer token."""
    if not token or not secret or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if payload.get("role") != "reviewer":
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def get_auth_config() -> tuple[str, str]:
    """Read required reviewer auth secrets from environment variables."""
    pw_hash = os.environ.get("REVIEWER_PASSWORD_HASH", "").strip()
    secret = os.environ.get("REVIEWER_AUTH_SECRET", "").strip()
    if not pw_hash or not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Reviewer authentication is not configured. "
                "Set REVIEWER_PASSWORD_HASH and REVIEWER_AUTH_SECRET environment variables."
            ),
        )
    return pw_hash, secret


def require_reviewer(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_BEARER_SCHEME),
) -> dict:
    """FastAPI dependency enforcing valid server-side reviewer authentication."""
    _, secret = get_auth_config()
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reviewer authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = verify_access_token(credentials.credentials, secret)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired reviewer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage: python -m app.auth "<password>"')
        sys.exit(1)
    print(f"REVIEWER_PASSWORD_HASH={hash_password(sys.argv[1])}")
    print(f"REVIEWER_AUTH_SECRET={secrets.token_hex(32)}")
