"""Database enums."""

from enum import StrEnum


class PaymentStatus(StrEnum):
    """Payment processing states."""

    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class CurrencyCode(StrEnum):
    """Supported payment currencies."""

    RUB = "RUB"
    USD = "USD"
    EUR = "EUR"


class OutboxStatus(StrEnum):
    """Outbox event states."""

    PENDING = "pending"
    PUBLISHED = "published"
    FAILED = "failed"
