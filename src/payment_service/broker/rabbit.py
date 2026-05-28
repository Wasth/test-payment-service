"""RabbitMQ broker configuration."""

from faststream import FastStream
from faststream.rabbit import RabbitBroker, RabbitExchange, RabbitQueue

from payment_service.core.config import get_settings


settings = get_settings()

PAYMENTS_EXCHANGE_NAME = "payments"
PAYMENTS_NEW_ROUTING_KEY = "payments.new"
PAYMENTS_NEW_QUEUE_NAME = "payments.new"
PAYMENTS_DLQ_ROUTING_KEY = "payments.new.dlq"
PAYMENTS_DLQ_QUEUE_NAME = "payments.new.dlq"

payments_exchange = RabbitExchange(PAYMENTS_EXCHANGE_NAME, durable=True)
payments_new_queue = RabbitQueue(
    PAYMENTS_NEW_QUEUE_NAME,
    durable=True,
    routing_key=PAYMENTS_NEW_ROUTING_KEY,
)
payments_dlq_queue = RabbitQueue(
    PAYMENTS_DLQ_QUEUE_NAME,
    durable=True,
    routing_key=PAYMENTS_DLQ_ROUTING_KEY,
)

broker = RabbitBroker(settings.rabbitmq_url)
app = FastStream(broker)
