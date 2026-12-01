"""Tests for public HTML pages and landing views."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def test_homepage_status_and_content_type(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")


def test_homepage_welcome_banner(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "Welcome to TicketHub" in response.text
    assert "Your central hub for campus life" in response.text
    assert "Campus Event Pass" in response.text


def test_homepage_core_feature_explanations(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "Browsing Events" in response.text
    assert "campus activities" in response.text or "guest lectures" in response.text
    assert "Booking Passes" in response.text
    assert "Secure your admission" in response.text or "Reserve" in response.text
    assert "Campus Check-in" in response.text
    assert "check-in" in response.text.lower()


def test_homepage_call_to_action_links(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert 'href="/events"' in response.text
    assert "Browse Events" in response.text


def test_homepage_autoescapes_variables(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    xss_payload = "<script>alert('xss')</script>"
    monkeypatch.setenv("APP_NAME", f"TicketHub {xss_payload}")
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "<script>alert('xss')</script>" not in response.text
    assert "&lt;script&gt;" in response.text
