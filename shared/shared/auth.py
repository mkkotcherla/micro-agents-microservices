"""JWT-based service-to-service authentication middleware."""

from __future__ import annotations

import os
import time
from typing import Any

from fastapi import HTTPException, Request
from jose import JWTError, jwt

__all__ = ["verify_agent_token", "generate_service_token"]

_ALGORITHM = "RS256"
_TOKEN_TTL_SECONDS = 3600


def _get_public_key() -> str:
    key = os.getenv("JWT_PUBLIC_KEY", "")
    if not key:
        raise HTTPException(status_code=500, detail="JWT_PUBLIC_KEY not configured")
    return key


def _get_allowed_callers() -> set[str]:
    raw = os.getenv("ALLOWED_CALLERS", "orchestrator,test")
    return {s.strip() for s in raw.split(",") if s.strip()}


async def verify_agent_token(request: Request) -> dict[str, Any]:
    """FastAPI dependency that validates the RS256 JWT from the Authorization header.

    Returns the decoded claims dict on success.
    Raises HTTP 401 for missing/malformed tokens, HTTP 403 for unauthorised callers.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")

    token = auth_header[len("Bearer "):]
    public_key = _get_public_key()

    try:
        claims: dict[str, Any] = jwt.decode(token, public_key, algorithms=[_ALGORITHM])
    except JWTError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid token: {exc}") from exc

    caller = claims.get("sub", "")
    if caller not in _get_allowed_callers():
        raise HTTPException(
            status_code=403,
            detail=f"Caller '{caller}' is not in ALLOWED_CALLERS",
        )

    return claims


def generate_service_token(service_name: str, private_key: str) -> str:
    """Mint a short-lived RS256 JWT for service-to-service requests."""
    now = int(time.time())
    payload = {
        "sub": service_name,
        "iat": now,
        "exp": now + _TOKEN_TTL_SECONDS,
        "iss": "micro-agents-platform",
    }
    return jwt.encode(payload, private_key, algorithm=_ALGORITHM)
