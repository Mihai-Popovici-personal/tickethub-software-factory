"""Events router serving public event listing and event cards."""

from __future__ import annotations

import sqlite3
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

DEFAULT_EVENTS: list[dict[str, Any]] = [
    {
        "title": "Annual Campus Tech & AI Symposium",
        "description": (
            "Join student builders, researchers, and industry keynote speakers to discuss "
            "emerging trends in artificial intelligence, robotics, and ethical software systems. "
            "Includes hands-on demonstrations and student lightning talks."
        ),
        "date_time": "2025-04-15 10:00 AM",
        "location": "Student Union Hall A",
        "category": "Technology",
        "capacity": 200,
        "is_published": 1,
        "is_draft": 0,
        "admin_notes": None,
    },
    {
        "title": "Spring Quad Music & Arts Festival",
        "description": (
            "An outdoor afternoon celebrating student musical performances, live acoustic "
            "sets, artisan market stalls, and local food trucks across campus. Free admission "
            "open to all students, staff, and campus visitors."
        ),
        "date_time": "2025-04-22 02:00 PM",
        "location": "Central Quad Lawn",
        "category": "Arts & Culture",
        "capacity": 500,
        "is_published": 1,
        "is_draft": 0,
        "admin_notes": None,
    },
    {
        "title": "Varsity Basketball Championship Night",
        "description": (
            "Cheer on the campus basketball team as they take on their cross-town rivals in "
            "the regular season final. Features live student pep band, halftime prize "
            "competitions, and complimentary spirit gear for the first 100 attendees."
        ),
        "date_time": "2025-04-28 07:00 PM",
        "location": "Campus Arena — Court 1",
        "category": "Athletics",
        "capacity": 350,
        "is_published": 1,
        "is_draft": 0,
        "admin_notes": None,
    },
    {
        "title": "Career Networking & Internship Fair",
        "description": (
            "Connect directly with hiring recruiters from over 60 partner employers offering "
            "summer internships, graduate programs, and career mentorship across engineering, "
            "business, design, and health sciences."
        ),
        "date_time": "2025-05-02 11:00 AM",
        "location": "Alumni Memorial Center",
        "category": "Career",
        "capacity": 300,
        "is_published": 1,
        "is_draft": 0,
        "admin_notes": None,
    },
]


def ensure_events_table(conn: sqlite3.Connection) -> None:
    """Ensure the events table exists and seed initial events if not already seeded."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            date_time TEXT NOT NULL,
            location TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'General',
            capacity INTEGER NOT NULL DEFAULT 100,
            is_published INTEGER NOT NULL DEFAULT 1,
            is_draft INTEGER NOT NULL DEFAULT 0,
            admin_notes TEXT DEFAULT NULL
        )
        """
    )
    cursor = conn.execute("SELECT value FROM app_meta WHERE key = 'events_seeded'")
    row = cursor.fetchone()
    if not row:
        for ev in DEFAULT_EVENTS:
            conn.execute(
                """
                INSERT INTO events (
                    title, description, date_time, location, category,
                    capacity, is_published, is_draft, admin_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev["title"],
                    ev["description"],
                    ev["date_time"],
                    ev["location"],
                    ev["category"],
                    ev["capacity"],
                    ev["is_published"],
                    ev["is_draft"],
                    ev["admin_notes"],
                ),
            )
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('events_seeded', '1')")


def get_published_events(db_path: str | None = None) -> list[dict[str, Any]]:
    """Retrieve all published, non-draft campus events using parameterized SQL."""
    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        cursor = conn.execute(
            """
            SELECT id, title, description, date_time, location, category, capacity
            FROM events
            WHERE is_published = ? AND is_draft = ?
            ORDER BY id ASC
            """,
            (1, 0),
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


@router.get("/events", response_class=HTMLResponse)
def list_events(request: Request) -> HTMLResponse:
    """Render the public campus events listing page with event cards."""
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
