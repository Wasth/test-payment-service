"""Authentication dependencies."""

import secrets

from fastapi import Header, HTTPException, status

from payment_service.core.config import get_settings


async def verify_api_key(x_api_key: str = Header(..., alias="X-API-Key")) -> None:
    """Validate the static API key from the request headers."""

    settings = get_settings()
    if not secrets.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
