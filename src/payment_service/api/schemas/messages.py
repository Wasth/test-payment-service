"""Broker message schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from payment_service.db.enums import CurrencyCode, PaymentStatus


class PaymentCreatedEvent(BaseModel):
    """Event published after a payment is accepted."""

    payment_id: UUID
    amount: str
    currency: CurrencyCode
    description: str
    metadata: dict[str, Any]
    status: PaymentStatus
    idempotency_key: str
    webhook_url: str
    created_at: datetime | None = None


class PaymentWebhookPayload(BaseModel):
    """Payload sent to the client webhook."""

    payment_id: UUID
    status: PaymentStatus
    processed_at: datetime


class PaymentProcessingDlqEvent(BaseModel):
    """DLQ event for payments whose webhook delivery failed."""

    payment_id: UUID
    attempts: int
    error: str
    original_event: PaymentCreatedEvent
