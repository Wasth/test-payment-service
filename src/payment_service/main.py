"""Application factory and ASGI entrypoint."""

from fastapi import FastAPI

from payment_service.api.routes.health import router as health_router
from payment_service.api.routes.payments import router as payments_router
from payment_service.core.config import get_settings


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
)
app.include_router(health_router)
app.include_router(payments_router)
