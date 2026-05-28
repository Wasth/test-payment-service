"""Schemas for payment endpoints."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from payment_service.db.enums import CurrencyCode, PaymentStatus


class PaymentCreateRequest(BaseModel):
    """Incoming payload for payment creation."""

    amount: Decimal = Field(..., gt=0, decimal_places=2, max_digits=12)
    currency: CurrencyCode
    description: str = Field(..., min_length=1, max_length=4096)
    metadata: dict[str, Any] = Field(default_factory=dict)
    webhook_url: HttpUrl


class PaymentCreateResponse(BaseModel):
    """Response for accepted payment creation."""

    payment_id: UUID
    status: PaymentStatus
    created_at: datetime


class PaymentResponse(BaseModel):
    """Detailed payment representation."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    payment_id: UUID = Field(validation_alias="id")
    amount: Decimal
    currency: CurrencyCode
    description: str
    metadata_json: dict[str, Any] = Field(serialization_alias="metadata")
    status: PaymentStatus
    idempotency_key: str
    webhook_url: str
    processed_at: datetime | None
    created_at: datetime
    updated_at: datetime
