"""Minimal standard-library Gemini API client with prompt secret-scanning."""

from __future__ import annotations

import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from factory.config import DEFAULT_GEMINI_MODEL
from factory.secrets_guard import assert_no_secrets, redact_secrets

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:streamGenerateContent?alt=sse"
)
DEFAULT_TIMEOUT_SECONDS = 300
DEFAULT_MAX_RETRIES = 3
RETRYABLE_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _compute_backoff(attempt: int, retry_after: str | None = None) -> float:
    if retry_after:
        try:
            parsed = float(retry_after.strip())
            if parsed > 0:
                return min(parsed, 60.0)
        except ValueError:
            pass
    return min(float(2**attempt), 30.0)


def _parse_sse_response(lines: Iterable[bytes]) -> tuple[str, dict[str, Any]]:
    """Parse a Gemini SSE stream into concatenated output text and final usage metadata."""
    event_data: list[str] = []
    text_parts: list[str] = []
    usage: dict[str, Any] = {}
    saw_candidate = False
    raw_preview: list[str] = []
    preview_chars = 0

    def _consume_event() -> None:
        nonlocal saw_candidate, usage
        if not event_data:
            return
        payload_str = "\n".join(event_data).strip()
        event_data.clear()
        if not payload_str or payload_str == "[DONE]":
            return
        chunk = json.loads(payload_str)
        if chunk.get("usageMetadata"):
            usage = chunk["usageMetadata"]
        candidates = chunk.get("candidates") or []
        if candidates:
            saw_candidate = True
            parts = candidates[0].get("content", {}).get("parts") or []
            for part in parts:
                if part.get("thought"):
                    continue
                text_parts.append(str(part.get("text", "")))

    for raw_line in lines:
        line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
        if preview_chars < 500:
            raw_preview.append(line)
            preview_chars += len(line) + 1
        if line == "":
            _consume_event()
        elif line.startswith("data:"):
            event_data.append(line[5:].lstrip(" "))

    _consume_event()

    if not saw_candidate:
        snippet = redact_secrets("\n".join(raw_preview))[:400]
        raise RuntimeError(f"Gemini API returned no candidates: {snippet}")

    return "".join(text_parts).strip(), usage


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int
    output_tokens: int


def call_gemini(
    *,
    system_instruction: str,
    user_prompt: str,
    model: str | None = None,
    expect_json: bool = True,
    temperature: float = 0.2,
    timeout: int | None = None,
    max_retries: int | None = None,
) -> LLMResponse:
    """Send a single stateless request to the Gemini API via SSE streaming with retries.

    Enforces secret handling: fails immediately if any secret pattern appears
    in either the system instruction or user prompt before leaving the runner.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    # Never send secrets inside a prompt
    assert_no_secrets(system_instruction, context="LLM system instruction")
    assert_no_secrets(user_prompt, context="LLM user prompt")

    selected_model = (model or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    url = GEMINI_ENDPOINT.format(model=selected_model)

    generation_config: dict[str, Any] = {
        "temperature": temperature,
    }
    if expect_json:
        generation_config["responseMimeType"] = "application/json"

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": generation_config,
    }
    body_bytes = json.dumps(payload).encode("utf-8")

    req_timeout = (
        timeout
        if timeout is not None
        else _env_int("GEMINI_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)
    )
    attempts = max(
        1,
        max_retries
        if max_retries is not None
        else _env_int("GEMINI_MAX_RETRIES", DEFAULT_MAX_RETRIES),
    )

    last_error: RuntimeError | None = None
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(
            url=url,
            data=body_bytes,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                text, usage = _parse_sse_response(resp)
            return LLMResponse(
                text=text,
                model=selected_model,
                prompt_tokens=int(usage.get("promptTokenCount", 0)),
                output_tokens=int(usage.get("candidatesTokenCount", 0)),
            )
        except urllib.error.HTTPError as exc:
            err_body = redact_secrets(exc.read().decode("utf-8", errors="replace"))
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            last_error = RuntimeError(f"Gemini API HTTP {exc.code}: {err_body[:500]}")
            if exc.code in RETRYABLE_HTTP_STATUSES and attempt < attempts:
                delay = _compute_backoff(attempt, retry_after=retry_after)
                print(
                    f"Gemini API HTTP {exc.code} on attempt {attempt}/{attempts}; "
                    f"retrying in {delay:.1f}s...",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise last_error from None
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            reason = getattr(exc, "reason", None) or str(exc) or exc.__class__.__name__
            last_error = RuntimeError(
                f"Gemini API network/timeout error after {attempt} attempt(s): "
                f"{redact_secrets(str(reason))}"
            )
            if attempt < attempts:
                delay = _compute_backoff(attempt)
                print(
                    f"Gemini API error ({exc.__class__.__name__}: {reason}) on attempt "
                    f"{attempt}/{attempts}; retrying in {delay:.1f}s...",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise last_error from None

    raise last_error or RuntimeError("Gemini API request failed.")


def parse_json_response(text: str) -> dict[str, Any]:
    """Parse JSON from an LLM response, stripping optional markdown fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object from Gemini.")
    return parsed
