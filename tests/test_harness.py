"""Unit tests verifying the SSDLC Software Factory harness controls."""

from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from factory import llm_client
from factory.audit import append_jsonl, build_event, format_markdown_table, load_events
from factory.check_pins import check_python_version, check_requirements_file, check_workflows
from factory.coding_agent import validate_write_path
from factory.secrets_guard import assert_no_secrets, redact_secrets, scan_text


def test_secrets_guard_detects_and_redacts_api_keys() -> None:
    fake_google_key = "AIza" + "SyD1234567890abcdefghijklmnopqrstuvwx"
    fake_github_pat = "github_pat_" + "11ABCDEF0123456789_abcdefghijklmnop"

    findings = scan_text(f"key={fake_google_key} token={fake_github_pat}")
    assert len(findings) >= 2

    with pytest.raises(ValueError, match="Secret detected"):
        assert_no_secrets(fake_google_key, context="prompt")

    redacted = redact_secrets(f"Bearer {fake_google_key}")
    assert fake_google_key not in redacted
    assert "[REDACTED]" in redacted


def test_coding_agent_blocks_protected_paths(tmp_path: Path) -> None:
    # Allowed paths succeed
    ok_app = validate_write_path("app/events.py", root=tmp_path)
    ok_test = validate_write_path("tests/test_events.py", root=tmp_path)
    assert ok_app.name == "events.py"
    assert ok_test.name == "test_events.py"

    # Protected & traversal paths must be rejected (defense against prompt injection)
    for bad_path in (
        ".github/workflows/ci.yml",
        "factory/coding_agent.py",
        "requirements.txt",
        "render.yaml",
        ".env",
        "app/../../etc/passwd",
        "/abs/path.py",
    ):
        with pytest.raises(ValueError):
            validate_write_path(bad_path, root=tmp_path)


def test_pin_checker_flags_unpinned_deps_and_actions(tmp_path: Path) -> None:
    req_ok = tmp_path / "req_ok.txt"
    req_ok.write_text("fastapi==0.165.0\nuvicorn==0.55.0\n", encoding="utf-8")
    assert check_requirements_file(req_ok) == []

    req_bad = tmp_path / "req_bad.txt"
    req_bad.write_text("fastapi>=0.165.0\nrequests\n", encoding="utf-8")
    assert len(check_requirements_file(req_bad)) == 2

    wf_dir = tmp_path / ".github" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "bad.yml").write_text("steps:\n  - uses: actions/checkout@v4\n", encoding="utf-8")
    assert len(check_workflows(wf_dir)) == 1

    (wf_dir / "bad.yml").write_text(
        "steps:\n  - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683\n",
        encoding="utf-8",
    )
    assert check_workflows(wf_dir) == []

    py_ver = tmp_path / ".python-version"
    py_ver.write_text("3.12.0\n", encoding="utf-8")
    assert check_python_version(py_ver) == []


def test_audit_log_records_who_what_when_ticket(tmp_path: Path) -> None:
    log_file = tmp_path / "audit" / "events.jsonl"
    ev1 = build_event(
        who="coding-agent",
        what="opened_pull_request",
        ticket=1,
        pr=2,
        outcome="success",
        details="Implemented event catalog",
    )
    ev2 = build_event(
        who="review-agent",
        what="reviewed_pull_request_fresh_context",
        ticket=1,
        pr=2,
        outcome="approved",
        details="All acceptance criteria met",
    )
    append_jsonl(ev1, log_file)
    append_jsonl(ev2, log_file)

    loaded = load_events(log_file, ticket="1")
    assert len(loaded) == 2
    assert loaded[0]["who"] == "coding-agent"
    assert loaded[0]["ticket"] == "#1"
    assert loaded[0]["when"].endswith("+00:00")
    assert "coding-agent" in format_markdown_table(loaded)


class _FakeSSEResponse:
    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        lines = []
        for chunk in chunks:
            lines.append(f"data: {json.dumps(chunk)}\r\n".encode())
            lines.append(b"\r\n")
        self._lines = lines

    def __enter__(self) -> _FakeSSEResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def __iter__(self) -> Any:
        return iter(self._lines)


def test_call_gemini_retries_on_timeout_and_parses_sse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-not-a-real-key")
    monkeypatch.setattr(llm_client.time, "sleep", lambda _: None)

    calls = {"count": 0}

    def fake_urlopen(req: Any, timeout: int) -> _FakeSSEResponse:
        calls["count"] += 1
        assert timeout == 300
        assert "streamGenerateContent?alt=sse" in req.full_url
        if calls["count"] == 1:
            raise TimeoutError("The read operation timed out")
        return _FakeSSEResponse(
            [
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "internal thought", "thought": True},
                                    {"text": '{"ok": '},
                                ]
                            }
                        }
                    ]
                },
                {
                    "candidates": [{"content": {"parts": [{"text": "true}"}]}}],
                    "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 7},
                },
            ]
        )

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", fake_urlopen)

    resp = llm_client.call_gemini(
        system_instruction="sys",
        user_prompt="user",
        model="gemini-2.5-flash",
    )
    assert calls["count"] == 2
    assert resp.text == '{"ok": true}'
    assert resp.prompt_tokens == 42
    assert resp.output_tokens == 7


def test_call_gemini_retries_503_but_fails_fast_on_400(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder-not-a-real-key")
    monkeypatch.setattr(llm_client.time, "sleep", lambda _: None)

    calls = {"count": 0}

    def fake_urlopen_503(req: Any, timeout: int) -> _FakeSSEResponse:
        calls["count"] += 1
        if calls["count"] == 1:
            raise urllib.error.HTTPError(
                req.full_url, 503, "Unavailable", hdrs=None, fp=io.BytesIO(b"overloaded")
            )
        return _FakeSSEResponse(
            [{"candidates": [{"content": {"parts": [{"text": '{"status":"ok"}'}]}}]}]
        )

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", fake_urlopen_503)
    resp = llm_client.call_gemini(system_instruction="sys", user_prompt="user")
    assert calls["count"] == 2
    assert resp.text == '{"status":"ok"}'

    calls["count"] = 0

    def fake_urlopen_400(req: Any, timeout: int) -> _FakeSSEResponse:
        calls["count"] += 1
        raise urllib.error.HTTPError(
            req.full_url, 400, "Bad Request", hdrs=None, fp=io.BytesIO(b"invalid argument")
        )

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", fake_urlopen_400)
    with pytest.raises(RuntimeError, match="HTTP 400"):
        llm_client.call_gemini(system_instruction="sys", user_prompt="user", max_retries=3)
    assert calls["count"] == 1
