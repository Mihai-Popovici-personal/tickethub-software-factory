"""Unit and integration tests for public events listing page and event cards."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import get_connection, init_db
from app.main import create_app


@pytest.fixture
def app_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    db_path = str(tmp_path / "test_events.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    monkeypatch.setenv("APP_ENV", "test")
    app = create_app()
    with TestClient(app) as client:
        yield client


def test_events_page_status_and_content_type(app_client: TestClient) -> None:
    """GET /events returns HTTP 200 and text/html content type."""
    response = app_client.get("/events")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    assert "Upcoming Campus Events" in response.text


def test_events_page_displays_at_least_three_cards(app_client: TestClient) -> None:
    """Verify the events listing page renders at least 3 event information cards."""
    response = app_client.get("/events")
    assert response.status_code == 200
    card_matches = re.findall(r'class="[^"]*event-card[^"]*"', response.text)
    assert len(card_matches) >= 3


def test_event_cards_render_required_metadata(app_client: TestClient) -> None:
    """Verify each card renders title, date/time, location, and brief description."""
    response = app_client.get("/events")
    assert response.status_code == 200
    html = response.text

    # Check for known default seed events and their metadata components
    assert "Campus Spring Music Festival" in html
    assert (
        "Campus Amphitheater &amp; South Lawn" in html
        or "Campus Amphitheater & South Lawn" in html
    )
    assert "2025-04-18 18:00" in html
    assert "Annual outdoor campus music festival" in html

    assert (
        "AI &amp; Quantum Computing Guest Lecture" in html
        or "AI & Quantum Computing Guest Lecture" in html
    )
    assert (
        "Science &amp; Engineering Hall, Auditorium B" in html
        or "Science & Engineering Hall, Auditorium B" in html
    )
    assert "2025-04-22 14:30" in html
    assert "Distinguished research seminar" in html

    assert "Varsity Basketball Championship Finals" in html
    assert (
        "Recreation &amp; Athletics Center, Main Arena" in html
        or "Recreation & Athletics Center, Main Arena" in html
    )
    assert "2025-04-26 19:00" in html
    assert "Support the campus athletics team" in html


def test_layout_gracefully_handles_varying_text_lengths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify the layout supports both very short and very long text without errors."""
    db_path = str(tmp_path / "varying_length.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    init_db(db_path)

    long_title = "Extreme Campus Hackathon and Distributed Systems Symposium " * 3
    long_desc = "This is a comprehensive description detailing project rules, mentors, " * 15
    long_loc = "Building 42, Floor 7, Room 705, Wing C, East Campus Research Facility"

    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM events")
        conn.execute(
            """
            INSERT INTO events (title, description, date_time, location, status, category)
            VALUES (?, ?, ?, ?, 'published', 'Tech')
            """,
            (long_title.strip(), long_desc.strip(), "2025-06-01 10:00", long_loc),
        )
        conn.execute(
            """
            INSERT INTO events (title, description, date_time, location, status, category)
            VALUES ('Short', 'Brief.', '2025-06-02', 'Hall A', 'published', 'Misc')
            """,
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")

    assert response.status_code == 200
    assert "Extreme Campus Hackathon" in response.text
    assert "Brief." in response.text
    assert "Hall A" in response.text


def test_xss_autoescaping_in_event_fields(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify Jinja2 autoescaping prevents XSS script execution from event fields."""
    db_path = str(tmp_path / "xss_test.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    init_db(db_path)

    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM events")
        conn.execute(
            """
            INSERT INTO events (title, description, date_time, location, status, category)
            VALUES (?, ?, ?, ?, 'published', ?)
            """,
            (
                "<script>alert('xss-title')</script>",
                "<img src=x onerror=alert('xss-desc')>",
                "2025-07-01 <script>bad()</script>",
                "Venue <script>alert('xss-loc')</script>",
                "<b onmouseover=alert(1)>Cat</b>",
            ),
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")

    assert response.status_code == 200
    assert "<script>alert('xss-title')</script>" not in response.text
    assert "<img src=x onerror=" not in response.text
    assert "&lt;script&gt;alert(&#39;xss-title&#39;)&lt;/script&gt;" in response.text
    assert "&lt;img src=x onerror=" in response.text


def test_draft_events_and_sensitive_notes_are_not_exposed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Ensure draft records and internal administrative notes are excluded from public view."""
    db_path = str(tmp_path / "drafts.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    init_db(db_path)

    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM events")
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, status, internal_notes
            ) VALUES (
                'Secret VIP Performance', 'Unannounced show.',
                '2025-08-01 20:00', 'Secret Stage', 'draft',
                'ADMIN_CONFIDENTIAL_BUDGET_ESTIMATE_9999'
            )
            """,
        )
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, status, internal_notes
            ) VALUES (
                'Public Open Forum', 'Open to campus community.',
                '2025-08-02 12:00', 'Forum Hall', 'published',
                'INTERNAL_STAFF_ASSIGNMENT_RESTRICTED'
            )
            """,
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")

    assert response.status_code == 200
    assert "Secret VIP Performance" not in response.text
    assert "ADMIN_CONFIDENTIAL_BUDGET_ESTIMATE_9999" not in response.text
    assert "INTERNAL_STAFF_ASSIGNMENT_RESTRICTED" not in response.text
    assert "Public Open Forum" in response.text


def test_empty_events_state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify page displays a helpful empty state when no published events exist."""
    db_path = str(tmp_path / "empty.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    app = create_app()
    with TestClient(app) as client:
        with get_connection(db_path) as conn:
            conn.execute("DELETE FROM events")
        response = client.get("/events")

    assert response.status_code == 200
    assert "No Upcoming Events Found" in response.text
    assert 'data-testid="empty-events-state"' in response.text


def test_empty_events_state_when_only_drafts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify empty state is rendered when all events are unpublished/draft."""
    db_path = str(tmp_path / "drafts_only.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    app = create_app()
    with TestClient(app) as client:
        with get_connection(db_path) as conn:
            conn.execute("UPDATE events SET status = 'draft'")
        response = client.get("/events")

    assert response.status_code == 200
    assert "No Upcoming Events Found" in response.text
    assert 'data-testid="empty-events-state"' in response.text
