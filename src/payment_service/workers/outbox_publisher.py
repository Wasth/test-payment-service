"""Polling worker for pending outbox events."""

import asyncio
import logging

from payment_service.broker.rabbit import broker
from payment_service.db.session import SessionLocal
from payment_service.services.outbox import FastStreamRabbitPublisher, OutboxPublisherService


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


async def run_once() -> int:
    """Publish one batch of pending events."""

    async with SessionLocal() as session:
        service = OutboxPublisherService(session, FastStreamRabbitPublisher(broker))
        return await service.publish_pending()


async def run_forever(poll_interval: float = 5.0) -> None:
    """Continuously poll the outbox table for unpublished events."""

    await broker.connect()
    try:
        while True:
            published_count = await run_once()
            if published_count:
                logger.info("Published %s outbox event(s)", published_count)
            await asyncio.sleep(poll_interval)
    finally:
        await broker.close()


def main() -> None:
    """Entry point for the polling publisher worker."""

    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
