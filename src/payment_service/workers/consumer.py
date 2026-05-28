"""RabbitMQ consumer for payment processing events."""

import asyncio
import logging

from payment_service.api.schemas.messages import PaymentCreatedEvent, PaymentProcessingDlqEvent
from payment_service.broker.rabbit import (
    app,
    broker,
    payments_dlq_queue,
    payments_exchange,
    payments_new_queue,
)
from payment_service.db.session import SessionLocal
from payment_service.services.outbox import FastStreamRabbitPublisher
from payment_service.services.payment_processing import PaymentProcessingService


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


@broker.subscriber(payments_new_queue, payments_exchange)
async def handle_payment_created(event: PaymentCreatedEvent) -> None:
    """Process accepted payments from the broker queue."""

    async with SessionLocal() as session:
        service = PaymentProcessingService(
            session,
            dead_letter_publisher=FastStreamRabbitPublisher(broker),
        )
        processed_payment = await service.process_payment(event)
        if processed_payment is not None:
            logger.info(
                "Processed payment",
                extra={
                    "payment_id": str(processed_payment.id),
                    "status": processed_payment.status.value,
                },
            )


@broker.subscriber(payments_dlq_queue, payments_exchange)
async def handle_payment_dlq(event: PaymentProcessingDlqEvent) -> None:
    """Log final webhook failures delivered to the DLQ."""

    logger.error(
        "Payment event moved to DLQ",
        extra={
            "payment_id": str(event.payment_id),
            "attempts": event.attempts,
            "error": event.error,
        },
    )


def main() -> None:
    """Entry point for the FastStream consumer application."""

    asyncio.run(app.run())


if __name__ == "__main__":
    main()
