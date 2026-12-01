"""Tests for the public campus events listing page and event cards."""

from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import get_connection
from app.main import create_app
from app.routers.events import ensure_events_table


def test_events_page_returns_200_and_html(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_status.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    assert "Discover Campus Events" in response.text


def test_events_page_displays_at_least_three_cards(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_cards.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200

    # Count event card instances in response
    card_matches = re.findall(r'class="[^"]*event-card[^"]*"', response.text)
    assert len(card_matches) >= 3, f"Expected >= 3 event cards, found {len(card_matches)}"


def test_event_cards_render_key_metadata(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_meta.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    html_text = response.text
    plain_text = html_lib.unescape(html_text)

    # Verify each required field is present in the rendered content
    assert "Annual Campus Tech & AI Symposium" in plain_text
    assert "2025-04-15 10:00 AM" in plain_text
    assert "Student Union Hall A" in plain_text
    assert "Join student builders, researchers, and industry keynote speakers" in plain_text

    assert "Spring Quad Music & Arts Festival" in plain_text
    assert "2025-04-22 02:00 PM" in plain_text
    assert "Central Quad Lawn" in plain_text

    assert "Varsity Basketball Championship Night" in plain_text
    assert "2025-04-28 07:00 PM" in plain_text
    assert "Campus Arena — Court 1" in plain_text


def test_layout_gracefully_handles_varying_text_lengths(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_varying.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    # Seed custom events with varying lengths of text
    short_desc = "Brief info."
    long_desc = (
        "This is an exceptionally detailed description that spans multiple sentences and "
        "contains rich context about the itinerary, keynote addresses, security protocols, "
        "catered lunch options, parking instructions, and accessible seating arrangements "
        "intended to rigorously test the layout integrity of information cards."
    )
    very_long_unbroken = "UnbrokenWord" * 15

    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("Short Event", short_desc, "2025-06-01 10:00 AM", "Room 101", "Workshop", 25, 1, 0),
        )
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("Long Event", long_desc, "2025-06-02 01:00 PM", "Main Quad", "Festival", 500, 1, 0),
        )
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Extreme Text Event",
                very_long_unbroken,
                "2025-06-03 03:00 PM",
                "Lab",
                "Science",
                10,
                1,
                0,
            ),
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    plain_text = html_lib.unescape(response.text)
    assert "Short Event" in plain_text
    assert short_desc in plain_text
    assert "Long Event" in plain_text
    assert long_desc in plain_text
    assert very_long_unbroken in plain_text


def test_events_page_autoescapes_xss_payloads(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_xss.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    xss_title = "<script>alert('xss-title')</script> Hackathon"
    xss_desc = "<img src=x onerror=alert('xss-desc')> Description"
    xss_loc = "<svg onload=alert('xss-loc')> Hall"

    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (xss_title, xss_desc, "2025-07-01 12:00 PM", xss_loc, "Security", 50, 1, 0),
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    html_text = response.text

    # Unescaped tags must NOT exist in HTML
    assert "<script>alert('xss-title')</script>" not in html_text
    assert "<img src=x onerror=" not in html_text
    assert "<svg onload=" not in html_text

    # Escaped HTML entities must exist
    assert "&lt;script&gt;alert(&#39;xss-title&#39;)&lt;/script&gt;" in html_text or (
        "&lt;script&gt;alert(&#x27;xss-title&#x27;)&lt;/script&gt;" in html_text
    )
    assert "&lt;img src=x onerror=" in html_text
    assert "&lt;svg onload=" in html_text


def test_draft_and_unpublished_events_not_displayed(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_drafts.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft, admin_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Secret Draft Event",
                "Draft agenda not yet approved for public release.",
                "2025-08-01 09:00 AM",
                "Room 999",
                "Faculty",
                10,
                1,
                1,
                "Confidential draft note",
            ),
        )
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft, admin_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Unpublished Cancelled Event",
                "This event has been withdrawn from public view.",
                "2025-08-02 02:00 PM",
                "Main Quad",
                "Social",
                100,
                0,
                0,
                "Cancelled due to weather",
            ),
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    assert "Secret Draft Event" not in response.text
    assert "Draft agenda not yet approved" not in response.text
    assert "Unpublished Cancelled Event" not in response.text


def test_sensitive_admin_notes_and_flags_not_exposed(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_admin.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    sensitive_secret = "CLASSIFIED_ADMIN_FLAG_998877"

    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft, admin_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Open Keynote Lecture",
                "A public keynote on astronomy and astrophysics.",
                "2025-09-10 06:00 PM",
                "Science Auditorium",
                "Academic",
                150,
                1,
                0,
                sensitive_secret,
            ),
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    assert "Open Keynote Lecture" in response.text
    assert sensitive_secret not in response.text


def test_empty_events_state_rendered_cleanly(monkeypatch, tmp_path: Path) -> None:
    db_path = str(tmp_path / "events_empty.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        conn.execute("DELETE FROM events")

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    assert "No Upcoming Events" in response.text
    assert "0 Upcoming Events" in response.text


def test_parameterized_query_safeguards(monkeypatch, tmp_path: Path) -> None:
    """Verify query logic uses parameterized inputs safely without SQL injection risk."""
    db_path = str(tmp_path / "events_sqli.db")
    monkeypatch.setenv("DATABASE_PATH", db_path)

    sqli_title = "Tech Talk ' OR '1'='1"
    with get_connection(db_path) as conn:
        ensure_events_table(conn)
        conn.execute(
            """
            INSERT INTO events (
                title, description, date_time, location, category,
                capacity, is_published, is_draft
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (sqli_title, "Legit description", "2025-10-01 10:00 AM", "Room A", "Tech", 50, 1, 0),
        )

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/events")
    assert response.status_code == 200
    plain_text = html_lib.unescape(response.text)
    assert sqli_title in plain_text
