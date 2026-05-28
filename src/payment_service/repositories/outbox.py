"""Database access helpers for the transactional outbox."""

from datetime import datetime, UTC

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from payment_service.db.enums import OutboxStatus
from payment_service.db.models import Outbox


class OutboxRepository:
    """Repository for outbox persistence and polling."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, event: Outbox) -> Outbox:
        """Add and flush a new outbox event."""

        self.session.add(event)
        await self.session.flush()
        return event

    async def list_pending(self, limit: int = 100) -> list[Outbox]:
        """Return pending outbox events ordered by creation time."""

        stmt = (
            select(Outbox)
            .where(Outbox.status == OutboxStatus.PENDING)
            .order_by(Outbox.created_at.asc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def mark_published(self, event: Outbox) -> None:
        """Mark an outbox event as published."""

        event.status = OutboxStatus.PUBLISHED
        event.published_at = datetime.now(UTC)
        await self.session.flush()

    async def register_publish_failure(self, event: Outbox) -> None:
        """Increment publish attempts while keeping the event pending."""

        event.attempts += 1
        await self.session.flush()
