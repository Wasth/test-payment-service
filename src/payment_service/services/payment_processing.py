"""Background payment processing logic."""

from dataclasses import dataclass
from datetime import datetime, UTC
import asyncio
import logging
import random
from typing import Any, Awaitable, Callable, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from payment_service.api.schemas.messages import PaymentCreatedEvent, PaymentProcessingDlqEvent
from payment_service.broker.rabbit import PAYMENTS_DLQ_ROUTING_KEY
from payment_service.db.enums import PaymentStatus
from payment_service.db.models import Payment
from payment_service.repositories.payments import PaymentRepository
from payment_service.services.webhooks import HttpWebhookNotifier, WebhookNotifier


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class EmulatedGatewayResult:
    """Result of a fake payment gateway call."""

    status: PaymentStatus


class EmulatedPaymentGateway:
    """Slow and probabilistic gateway emulator from the task."""

    async def process(self) -> EmulatedGatewayResult:
        """Wait 2-5 seconds and return success 90% of the time."""

        await asyncio.sleep(random.uniform(2.0, 5.0))
        succeeded = random.random() < 0.9
        return EmulatedGatewayResult(
            status=PaymentStatus.SUCCEEDED if succeeded else PaymentStatus.FAILED
        )


class DeadLetterPublisher(Protocol):
    """Abstraction for publishing failed events to DLQ."""

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        """Publish a DLQ payload to the broker."""


class PaymentProcessingService:
    """Handle payment processing events from RabbitMQ."""

    def __init__(
        self,
        session: AsyncSession,
        gateway: EmulatedPaymentGateway | None = None,
        webhook_notifier: WebhookNotifier | None = None,
        dead_letter_publisher: DeadLetterPublisher | None = None,
        sleep_func: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.session = session
        self.repository = PaymentRepository(session)
        self.gateway = gateway or EmulatedPaymentGateway()
        self.webhook_notifier = webhook_notifier or HttpWebhookNotifier()
        self.dead_letter_publisher = dead_letter_publisher
        self.sleep = sleep_func or asyncio.sleep

    async def _deliver_webhook_with_retry(
        self,
        payment: Payment,
        event: PaymentCreatedEvent,
        max_attempts: int = 3,
    ) -> None:
        """Try to deliver the webhook and send the event to DLQ on final failure."""

        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                await self.webhook_notifier.notify(payment)
                return
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Webhook delivery attempt failed",
                    extra={
                        "payment_id": str(payment.id),
                        "attempt": attempt,
                        "error": str(exc),
                    },
                )
                if attempt < max_attempts:
                    await self.sleep(2 ** (attempt - 1))

        if self.dead_letter_publisher is not None and last_error is not None:
            dlq_event = PaymentProcessingDlqEvent(
                payment_id=payment.id,
                attempts=max_attempts,
                error=str(last_error),
                original_event=event,
            )
            await self.dead_letter_publisher.publish(
                PAYMENTS_DLQ_ROUTING_KEY,
                dlq_event.model_dump(mode="json"),
            )

    async def process_payment(self, event: PaymentCreatedEvent) -> Payment | None:
        """Process a pending payment and persist the final status."""

        payment = await self.repository.get_by_id(event.payment_id)
        if payment is None:
            logger.warning("Received event for unknown payment", extra={"payment_id": str(event.payment_id)})
            return None

        if payment.status != PaymentStatus.PENDING:
            logger.info(
                "Skipping already processed payment",
                extra={"payment_id": str(payment.id), "status": payment.status.value},
            )
            return payment

        result = await self.gateway.process()
        payment.status = result.status
        payment.processed_at = datetime.now(UTC)
        await self.session.commit()
        await self.session.refresh(payment)
        await self._deliver_webhook_with_retry(payment, event)
        return payment
