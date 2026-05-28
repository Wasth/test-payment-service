"""Outbox event creation and publishing services."""

from dataclasses import dataclass
import logging
from typing import Any, Protocol

from faststream.rabbit import RabbitBroker
from sqlalchemy.ext.asyncio import AsyncSession

from payment_service.api.schemas.messages import PaymentCreatedEvent
from payment_service.broker.rabbit import (
    PAYMENTS_DLQ_QUEUE_NAME,
    PAYMENTS_NEW_QUEUE_NAME,
    payments_exchange,
)
from payment_service.db.enums import OutboxStatus
from payment_service.db.models import Outbox, Payment
from payment_service.repositories.outbox import OutboxRepository


logger = logging.getLogger(__name__)

PAYMENT_CREATED_EVENT = "payment.created"
PAYMENTS_NEW_TOPIC = "payments.new"


class EventPublisher(Protocol):
    """Abstraction over the actual message broker publisher."""

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        """Publish an event payload to a broker topic."""


@dataclass(slots=True)
class LoggingEventPublisher:
    """Temporary publisher used before RabbitMQ integration."""

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        logger.info("Published event", extra={"topic": topic, "payload": payload})


@dataclass(slots=True)
class FastStreamRabbitPublisher:
    """RabbitMQ publisher implementation based on FastStream."""

    broker: RabbitBroker

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        body = payload
        if topic == "payments.new":
            body = PaymentCreatedEvent.model_validate(payload).model_dump(mode="json")
        await self.broker.publish(
            body,
            exchange=payments_exchange,
            routing_key=topic,
            persist=True,
        )


class OutboxEventFactory:
    """Build outbox rows from domain objects."""

    @staticmethod
    def payment_created(payment: Payment) -> Outbox:
        """Create an outbox event for a newly accepted payment."""

        payload = {
            "payment_id": str(payment.id),
            "amount": str(payment.amount),
            "currency": payment.currency.value,
            "description": payment.description,
            "metadata": payment.metadata_json,
            "status": payment.status.value,
            "idempotency_key": payment.idempotency_key,
            "webhook_url": payment.webhook_url,
            "created_at": payment.created_at.isoformat() if payment.created_at else None,
        }
        return Outbox(
            event_type=PAYMENT_CREATED_EVENT,
            aggregate_id=payment.id,
            payload=payload,
            status=OutboxStatus.PENDING,
        )


class OutboxPublisherService:
    """Poll and publish pending outbox events."""

    def __init__(self, session: AsyncSession, publisher: EventPublisher) -> None:
        self.session = session
        self.publisher = publisher
        self.repository = OutboxRepository(session)

    async def publish_pending(self, limit: int = 100) -> int:
        """Publish pending events and mark them as published."""

        pending_events = await self.repository.list_pending(limit=limit)
        published_count = 0

        for event in pending_events:
            try:
                await self.publisher.publish(PAYMENTS_NEW_TOPIC, event.payload)
                await self.repository.mark_published(event)
                await self.session.commit()
                published_count += 1
            except Exception:
                await self.session.rollback()
                await self.repository.register_publish_failure(event)
                await self.session.commit()
                logger.exception(
                    "Failed to publish outbox event",
                    extra={"outbox_id": str(event.id), "event_type": event.event_type},
                )

        return published_count
