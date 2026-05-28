"""Payment API routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from payment_service.api.dependencies.auth import verify_api_key
from payment_service.api.dependencies.idempotency import get_idempotency_key
from payment_service.api.schemas.payments import (
    PaymentCreateRequest,
    PaymentCreateResponse,
    PaymentResponse,
)
from payment_service.db.session import get_db_session
from payment_service.services.payments import PaymentService


router = APIRouter(
    prefix="/api/v1/payments",
    tags=["payments"],
    dependencies=[Depends(verify_api_key)],
)


@router.post(
    "",
    response_model=PaymentCreateResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_payment(
    payload: PaymentCreateRequest,
    response: Response,
    idempotency_key: str = Depends(get_idempotency_key),
    session: AsyncSession = Depends(get_db_session),
) -> PaymentCreateResponse:
    """Create a payment request."""

    service = PaymentService(session)
    payment = await service.create_payment(payload, idempotency_key)
    response.status_code = status.HTTP_202_ACCEPTED
    return PaymentCreateResponse(
        payment_id=payment.id,
        status=payment.status,
        created_at=payment.created_at,
    )


@router.get(
    "/{payment_id}",
    response_model=PaymentResponse,
    status_code=status.HTTP_200_OK,
)
async def get_payment(
    payment_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> PaymentResponse:
    """Return detailed payment information."""

    service = PaymentService(session)
    payment = await service.get_payment(payment_id)
    return PaymentResponse.model_validate(payment)
