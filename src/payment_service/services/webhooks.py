"""Webhook delivery service with retry support."""

from dataclasses import dataclass
from typing import Protocol

import httpx

from payment_service.api.schemas.messages import PaymentWebhookPayload
from payment_service.db.models import Payment


class WebhookNotifier(Protocol):
    """Abstraction for outbound webhook delivery."""

    async def notify(self, payment: Payment) -> None:
        """Send the payment processing result to the client webhook."""


@dataclass(slots=True)
class HttpWebhookNotifier:
    """HTTP-based webhook sender."""

    timeout: float = 5.0

    async def notify(self, payment: Payment) -> None:
        payload = PaymentWebhookPayload(
            payment_id=payment.id,
            status=payment.status,
            processed_at=payment.processed_at,
        )
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                payment.webhook_url,
                json=payload.model_dump(mode="json"),
            )
            response.raise_for_status()
