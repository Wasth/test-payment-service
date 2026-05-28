"""Business logic for payment operations."""

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from payment_service.api.schemas.payments import PaymentCreateRequest
from payment_service.db.enums import PaymentStatus
from payment_service.db.models import Payment
from payment_service.repositories.outbox import OutboxRepository
from payment_service.repositories.payments import PaymentRepository
from payment_service.services.outbox import OutboxEventFactory


class PaymentService:
    """Application service for payment workflows."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = PaymentRepository(session)
        self.outbox_repository = OutboxRepository(session)

    def _payment_matches_request(
        self,
        payment: Payment,
        payload: PaymentCreateRequest,
    ) -> bool:
        """Return whether an existing payment matches the repeated request payload."""

        return all(
            (
                payment.amount == Decimal(payload.amount),
                payment.currency == payload.currency,
                payment.description == payload.description,
                payment.metadata_json == payload.metadata,
                payment.webhook_url == str(payload.webhook_url),
            )
        )

    def _raise_idempotency_conflict(self) -> None:
        """Raise a consistent error for mismatched repeated idempotent requests."""

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key is already used with a different payload",
        )

    async def create_payment(
        self,
        payload: PaymentCreateRequest,
        idempotency_key: str,
    ) -> Payment:
        """Create a new payment or return an existing one for the same key."""

        existing_payment = await self.repository.get_by_idempotency_key(idempotency_key)
        if existing_payment is not None:
            if not self._payment_matches_request(existing_payment, payload):
                self._raise_idempotency_conflict()
            return existing_payment

        payment = Payment(
            amount=payload.amount,
            currency=payload.currency,
            description=payload.description,
            metadata_json=payload.metadata,
            status=PaymentStatus.PENDING,
            idempotency_key=idempotency_key,
            webhook_url=str(payload.webhook_url),
        )

        try:
            await self.repository.add(payment)
            outbox_event = OutboxEventFactory.payment_created(payment)
            await self.outbox_repository.add(outbox_event)
            await self.session.commit()
            await self.session.refresh(payment)
            return payment
        except IntegrityError:
            await self.session.rollback()
            existing_payment = await self.repository.get_by_idempotency_key(idempotency_key)
            if existing_payment is not None:
                if not self._payment_matches_request(existing_payment, payload):
                    self._raise_idempotency_conflict()
                return existing_payment
            raise

    async def get_payment(self, payment_id: UUID) -> Payment:
        """Load a payment or raise 404."""

        payment = await self.repository.get_by_id(payment_id)
        if payment is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Payment not found",
            )
        return payment
