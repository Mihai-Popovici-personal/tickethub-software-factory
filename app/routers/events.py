"""Public event routes and views for TicketHub."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.db import get_connection

router = APIRouter()

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def get_published_events(db_path: str | None = None) -> list[dict[str, Any]]:
    """Retrieve published events ordered by date/time, excluding sensitive data."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            SELECT id, title, description, date_time, location, category, capacity
            FROM events
            WHERE status = ?
            ORDER BY date_time ASC
            """,
            ("published",),
        )
        return [dict(row) for row in cursor.fetchall()]


@router.get("/events", response_class=HTMLResponse)
def list_events(request: Request) -> HTMLResponse:
    """Render public events listing page with event cards."""
    settings = get_settings()
    events = get_published_events()
    return templates.TemplateResponse(
        request=request,
        name="events.html",
        context={
            "app_name": settings.app_name,
            "events": events,
        },
    )
