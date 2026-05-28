"""Idempotency header validation."""

from fastapi import Header, HTTPException, status


async def get_idempotency_key(
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
) -> str:
    """Validate and normalize the idempotency key header."""

    normalized_key = idempotency_key.strip()
    if not normalized_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key must not be empty",
        )
    return normalized_key
