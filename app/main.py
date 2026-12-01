"""TicketHub FastAPI entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.db import init_db

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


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

    @application.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        current = get_settings()
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "app_name": current.app_name,
                "app_env": current.app_env,
                "app_version": current.app_version,
            },
        )

    return application


app = create_app()
