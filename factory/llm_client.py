"""Minimal standard-library Gemini API client with prompt secret-scanning."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from factory.config import DEFAULT_GEMINI_MODEL
from factory.secrets_guard import assert_no_secrets, redact_secrets

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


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
) -> LLMResponse:
    """Send a single stateless request to the Gemini API.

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

    req = urllib.request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        err_body = redact_secrets(exc.read().decode("utf-8", errors="replace"))
        raise RuntimeError(f"Gemini API HTTP {exc.code}: {err_body[:500]}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gemini API network error: {exc.reason}") from None

    data = json.loads(raw)
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini API returned no candidates: {redact_secrets(raw)[:400]}")

    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts).strip()
    usage = data.get("usageMetadata") or {}
    return LLMResponse(
        text=text,
        model=selected_model,
        prompt_tokens=int(usage.get("promptTokenCount", 0)),
        output_tokens=int(usage.get("candidatesTokenCount", 0)),
    )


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
