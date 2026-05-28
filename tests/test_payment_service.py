from datetime import datetime, UTC
from decimal import Decimal
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, status
import httpx
from sqlalchemy.exc import IntegrityError

from payment_service.api.schemas.messages import PaymentCreatedEvent, PaymentProcessingDlqEvent
from payment_service.api.schemas.payments import PaymentCreateRequest
from payment_service.db.enums import CurrencyCode, OutboxStatus, PaymentStatus
from payment_service.db.models import Outbox, Payment
from payment_service.services.outbox import FastStreamRabbitPublisher, OutboxPublisherService
from payment_service.services.payment_processing import (
    EmulatedGatewayResult,
    PaymentProcessingService,
)
from payment_service.services.payments import PaymentService


def build_payment_request(
    *,
    amount: str = "1250.50",
    currency: CurrencyCode = CurrencyCode.RUB,
    description: str = "Test payment",
    metadata: dict[str, str] | None = None,
    webhook_url: str = "https://example.com/webhook",
) -> PaymentCreateRequest:
    return PaymentCreateRequest(
        amount=Decimal(amount),
        currency=currency,
        description=description,
        metadata=metadata or {"order_id": "42"},
        webhook_url=webhook_url,
    )


def build_payment(
    *,
    idempotency_key: str = "payment-001",
    amount: str = "1250.50",
    currency: CurrencyCode = CurrencyCode.RUB,
    description: str = "Test payment",
    metadata: dict[str, str] | None = None,
    webhook_url: str = "https://example.com/webhook",
) -> Payment:
    now = datetime.now(UTC)
    return Payment(
        id=uuid4(),
        amount=Decimal(amount),
        currency=currency,
        description=description,
        metadata_json=metadata or {"order_id": "42"},
        status=PaymentStatus.PENDING,
        idempotency_key=idempotency_key,
        webhook_url=webhook_url,
        processed_at=None,
        created_at=now,
        updated_at=now,
    )


def build_payment_created_event(payment: Payment | None = None) -> PaymentCreatedEvent:
    payment = payment or build_payment()
    return PaymentCreatedEvent(
        payment_id=payment.id,
        amount=str(payment.amount),
        currency=payment.currency,
        description=payment.description,
        metadata=payment.metadata_json,
        status=payment.status,
        idempotency_key=payment.idempotency_key,
        webhook_url=payment.webhook_url,
        created_at=payment.created_at,
    )


@pytest.mark.asyncio
async def test_create_payment_returns_existing_payment_for_same_idempotency_key() -> None:
    session = AsyncMock()
    service = PaymentService(session)
    existing_payment = build_payment()
    service.repository = AsyncMock()
    service.repository.get_by_idempotency_key = AsyncMock(return_value=existing_payment)

    result = await service.create_payment(build_payment_request(), "payment-001")

    assert result is existing_payment
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_payment_rejects_same_key_with_different_payload() -> None:
    session = AsyncMock()
    service = PaymentService(session)
    existing_payment = build_payment(description="Original description")
    service.repository = AsyncMock()
    service.repository.get_by_idempotency_key = AsyncMock(return_value=existing_payment)

    with pytest.raises(HTTPException) as exc_info:
        await service.create_payment(
            build_payment_request(description="Changed description"),
            "payment-001",
        )

    assert exc_info.value.status_code == status.HTTP_409_CONFLICT
    assert exc_info.value.detail == "Idempotency-Key is already used with a different payload"
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_payment_adds_outbox_event_in_same_unit_of_work() -> None:
    session = AsyncMock()
    service = PaymentService(session)
    service.repository = AsyncMock()
    service.repository.get_by_idempotency_key = AsyncMock(return_value=None)
    service.repository.add = AsyncMock()
    service.outbox_repository = AsyncMock()
    service.outbox_repository.add = AsyncMock()

    result = await service.create_payment(build_payment_request(), "payment-001")

    assert isinstance(result, Payment)
    service.repository.add.assert_awaited_once()
    service.outbox_repository.add.assert_awaited_once()
    session.commit.assert_awaited_once()
    session.refresh.assert_awaited_once_with(result)


@pytest.mark.asyncio
async def test_create_payment_returns_existing_payment_after_integrity_error_race() -> None:
    session = AsyncMock()
    session.commit.side_effect = IntegrityError("insert", {}, Exception("duplicate"))
    service = PaymentService(session)
    existing_payment = build_payment()
    service.repository = AsyncMock()
    service.repository.get_by_idempotency_key = AsyncMock(side_effect=[None, existing_payment])
    service.repository.add = AsyncMock()
    service.outbox_repository = AsyncMock()
    service.outbox_repository.add = AsyncMock()

    result = await service.create_payment(build_payment_request(), "payment-001")

    assert result is existing_payment
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_payment_rejects_race_when_existing_payment_payload_differs() -> None:
    session = AsyncMock()
    session.commit.side_effect = IntegrityError("insert", {}, Exception("duplicate"))
    service = PaymentService(session)
    existing_payment = build_payment(description="Original description")
    service.repository = AsyncMock()
    service.repository.get_by_idempotency_key = AsyncMock(side_effect=[None, existing_payment])
    service.repository.add = AsyncMock()
    service.outbox_repository = AsyncMock()
    service.outbox_repository.add = AsyncMock()

    with pytest.raises(HTTPException) as exc_info:
        await service.create_payment(
            build_payment_request(description="Changed description"),
            "payment-001",
        )

    assert exc_info.value.status_code == status.HTTP_409_CONFLICT
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_outbox_publisher_marks_event_as_published_after_success() -> None:
    session = AsyncMock()
    publisher = AsyncMock()
    service = OutboxPublisherService(session, publisher)
    event = Outbox(
        id=uuid4(),
        event_type="payment.created",
        aggregate_id=uuid4(),
        payload={"payment_id": "123"},
        status=OutboxStatus.PENDING,
        attempts=0,
    )
    service.repository = AsyncMock()
    service.repository.list_pending = AsyncMock(return_value=[event])
    service.repository.mark_published = AsyncMock()

    published_count = await service.publish_pending()

    assert published_count == 1
    publisher.publish.assert_awaited_once_with("payments.new", event.payload)
    service.repository.mark_published.assert_awaited_once_with(event)
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_outbox_publisher_registers_failure_without_marking_published() -> None:
    session = AsyncMock()
    publisher = AsyncMock()
    publisher.publish.side_effect = RuntimeError("broker unavailable")
    service = OutboxPublisherService(session, publisher)
    event = Outbox(
        id=uuid4(),
        event_type="payment.created",
        aggregate_id=uuid4(),
        payload={"payment_id": "123"},
        status=OutboxStatus.PENDING,
        attempts=0,
    )
    service.repository = AsyncMock()
    service.repository.list_pending = AsyncMock(return_value=[event])
    service.repository.register_publish_failure = AsyncMock()
    service.repository.mark_published = AsyncMock()

    published_count = await service.publish_pending()

    assert published_count == 0
    service.repository.mark_published.assert_not_called()
    service.repository.register_publish_failure.assert_awaited_once_with(event)
    session.rollback.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_faststream_publisher_uses_broker_exchange_and_queue() -> None:
    broker = AsyncMock()
    publisher = FastStreamRabbitPublisher(broker)
    payload = PaymentCreatedEvent(
        payment_id=uuid4(),
        amount="1250.50",
        currency=CurrencyCode.RUB,
        description="Test payment",
        metadata={"order_id": "42"},
        status=PaymentStatus.PENDING,
        idempotency_key="payment-001",
        webhook_url="https://example.com/webhook",
        created_at=None,
    ).model_dump(mode="json")

    await publisher.publish("payments.new", payload)

    broker.publish.assert_awaited_once()
    _, kwargs = broker.publish.await_args
    assert kwargs["routing_key"] == "payments.new"
    assert kwargs["exchange"].name == "payments"
    assert kwargs["persist"] is True


@pytest.mark.asyncio
async def test_payment_processing_updates_pending_payment_status() -> None:
    session = AsyncMock()
    service = PaymentProcessingService(session)
    payment = build_payment()
    event = build_payment_created_event(payment)
    service.repository = AsyncMock()
    service.repository.get_by_id = AsyncMock(return_value=payment)
    service.gateway = AsyncMock()
    service.gateway.process = AsyncMock(
        return_value=EmulatedGatewayResult(status=PaymentStatus.SUCCEEDED)
    )
    service.webhook_notifier = AsyncMock()

    result = await service.process_payment(event)

    assert result is payment
    assert payment.status == PaymentStatus.SUCCEEDED
    assert payment.processed_at is not None
    session.commit.assert_awaited_once()
    session.refresh.assert_awaited_once_with(payment)
    service.webhook_notifier.notify.assert_awaited_once_with(payment)


@pytest.mark.asyncio
async def test_payment_processing_skips_already_processed_payment() -> None:
    session = AsyncMock()
    service = PaymentProcessingService(session)
    payment = build_payment()
    event = build_payment_created_event(payment)
    payment.status = PaymentStatus.SUCCEEDED
    service.repository = AsyncMock()
    service.repository.get_by_id = AsyncMock(return_value=payment)
    service.gateway = AsyncMock()

    result = await service.process_payment(event)

    assert result is payment
    service.gateway.process.assert_not_called()
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_payment_processing_retries_webhook_then_succeeds() -> None:
    session = AsyncMock()
    sleep = AsyncMock()
    service = PaymentProcessingService(session, sleep_func=sleep)
    payment = build_payment()
    event = build_payment_created_event(payment)
    service.repository = AsyncMock()
    service.repository.get_by_id = AsyncMock(return_value=payment)
    service.gateway = AsyncMock()
    service.gateway.process = AsyncMock(
        return_value=EmulatedGatewayResult(status=PaymentStatus.SUCCEEDED)
    )
    service.webhook_notifier = AsyncMock()
    service.webhook_notifier.notify = AsyncMock(
        side_effect=[
            httpx.HTTPError("first"),
            httpx.HTTPError("second"),
            None,
        ]
    )
    service.dead_letter_publisher = AsyncMock()

    result = await service.process_payment(event)

    assert result is payment
    assert service.webhook_notifier.notify.await_count == 3
    sleep.assert_any_await(1)
    sleep.assert_any_await(2)
    service.dead_letter_publisher.publish.assert_not_called()


@pytest.mark.asyncio
async def test_payment_processing_publishes_dlq_after_three_failed_webhooks() -> None:
    session = AsyncMock()
    sleep = AsyncMock()
    service = PaymentProcessingService(session, sleep_func=sleep)
    payment = build_payment()
    event = build_payment_created_event(payment)
    service.repository = AsyncMock()
    service.repository.get_by_id = AsyncMock(return_value=payment)
    service.gateway = AsyncMock()
    service.gateway.process = AsyncMock(
        return_value=EmulatedGatewayResult(status=PaymentStatus.FAILED)
    )
    service.webhook_notifier = AsyncMock()
    service.webhook_notifier.notify = AsyncMock(
        side_effect=[
            httpx.HTTPError("first"),
            httpx.HTTPError("second"),
            httpx.HTTPError("third"),
        ]
    )
    service.dead_letter_publisher = AsyncMock()

    result = await service.process_payment(event)

    assert result is payment
    assert service.webhook_notifier.notify.await_count == 3
    service.dead_letter_publisher.publish.assert_awaited_once()
    args, _ = service.dead_letter_publisher.publish.await_args
    assert args[0] == "payments.new.dlq"
    dlq_payload = PaymentProcessingDlqEvent.model_validate(args[1])
    assert dlq_payload.payment_id == payment.id
    assert dlq_payload.attempts == 3
    assert dlq_payload.original_event.payment_id == event.payment_id
