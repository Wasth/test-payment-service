"""CLI entrypoints for local development."""

import uvicorn


def main() -> None:
    """Run the API application with sensible local defaults."""
    uvicorn.run(
        "payment_service.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )
