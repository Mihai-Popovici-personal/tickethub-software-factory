"""Lightweight SQLite persistence layer for TicketHub."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from app.config import get_settings

DEFAULT_EVENTS = [
    (
        "Campus Spring Music Festival",
        "Annual outdoor campus music festival featuring student bands, guest indie performers, "
        "food trucks, and interactive art installations on the lawn.",
        "2025-04-18 18:00",
        "Campus Amphitheater & South Lawn",
        "published",
        "Arts & Music",
        500,
        None,
    ),
    (
        "AI & Quantum Computing Guest Lecture",
        "Distinguished research seminar by Dr. Evelyn Vance exploring next-generation neural "
        "architectures and quantum acceleration followed by an open Q&A.",
        "2025-04-22 14:30",
        "Science & Engineering Hall, Auditorium B",
        "published",
        "Academic",
        150,
        None,
    ),
    (
        "Varsity Basketball Championship Finals",
        "Support the campus athletics team as they compete for the regional championship trophy! "
        "Doors open 45 minutes before tip-off. Blue and gold gear encouraged.",
        "2025-04-26 19:00",
        "Recreation & Athletics Center, Main Arena",
        "published",
        "Athletics",
        800,
        None,
    ),
    (
        "Student Startup Pitch Showcase",
        "Watch campus innovators pitch startup ventures to alumni investors and venture partners. "
        "Networking reception with refreshments to follow the presentations.",
        "2025-05-02 16:00",
        "Student Innovation Hub, Room 101",
        "published",
        "Career & Tech",
        120,
        None,
    ),
]


@contextmanager
def get_connection(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with row_factory enabled and auto-commit/close."""
    path = db_path or get_settings().database_path
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> None:
    """Initialize baseline metadata and domain tables with default seed data."""
    with get_connection(db_path) as conn:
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
                status TEXT NOT NULL DEFAULT 'published',
                category TEXT NOT NULL DEFAULT 'General',
                capacity INTEGER NOT NULL DEFAULT 100,
                internal_notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor = conn.execute("SELECT COUNT(*) AS count FROM events")
        row = cursor.fetchone()
        if row and row["count"] == 0:
            conn.executemany(
                """
                INSERT INTO events (
                    title, description, date_time, location, status,
                    category, capacity, internal_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                DEFAULT_EVENTS,
            )
