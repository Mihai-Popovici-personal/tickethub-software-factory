"""TicketHub FastAPI entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.db import init_db
from app.routers.events import router as events_router
from app.routers.pages import router as pages_router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    @application.get("/health")
    def health() -> dict[str, str]:
        current = get_settings()
        return {
            "status": "ok",
            "app": current.app_name,
            "env": current.app_env,
            "version": current.app_version,
        }

    application.include_router(pages_router)
    application.include_router(events_router)

    return application


app = create_app()
