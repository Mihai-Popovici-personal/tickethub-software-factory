"""Secret detection and redaction guard for prompts, logs, and agent outputs."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

# High-confidence secret patterns (matched before prompts are sent and before commits)
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google / Gemini API key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
    ("GitHub classic token", re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}")),
    ("GitHub fine-grained PAT", re.compile(r"github_pat_[0-9A-Za-z_]{30,}")),
    ("Stripe secret key", re.compile(r"sk_(live|test)_[0-9A-Za-z]{16,}")),
    ("OpenAI / Anthropic key", re.compile(r"sk-(proj-|ant-)?[0-9A-Za-z_\-]{20,}")),
    ("AWS access key ID", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Render deploy hook URL", re.compile(r"https://api\.render\.com/deploy/srv-[^\s\"']+")),
    (
        "Hardcoded secret assignment",
        re.compile(
            r"(?i)\b(api_key|secret_key|access_token|private_key|deploy_hook)\s*=\s*['\"][A-Za-z0-9_\-\/+=]{16,}['\"]"
        ),
    ),
)

SENSITIVE_ENV_VARS = (
    "GEMINI_API_KEY",
    "AGENT_BOT_TOKEN",
    "GITHUB_TOKEN",
    "RENDER_DEPLOY_HOOK_URL",
    "STRIPE_SECRET_KEY",
)


@dataclass(frozen=True)
class SecretFinding:
    rule: str
    snippet: str


def scan_text(text: str) -> list[SecretFinding]:
    """Scan text for secret patterns or active sensitive environment variable values."""
    findings: list[SecretFinding] = []
    for rule_name, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(0)
            masked = raw[:6] + "..." + raw[-3:] if len(raw) > 12 else "***"
            findings.append(SecretFinding(rule=rule_name, snippet=masked))

    # Also catch verbatim leaks of active runtime secrets from env vars
    for env_name in SENSITIVE_ENV_VARS:
        val = os.getenv(env_name, "").strip()
        if len(val) >= 12 and val in text:
            findings.append(SecretFinding(rule=f"Active env secret ({env_name})", snippet="***"))

    return findings


def assert_no_secrets(text: str, context: str = "content") -> None:
    """Raise ValueError if any secret appears in the supplied text."""
    findings = scan_text(text)
    if findings:
        rules = ", ".join(sorted({f.rule for f in findings}))
        raise ValueError(f"Secret detected in {context}: {rules}")


def redact_secrets(text: str) -> str:
    """Replace any matching secrets or sensitive env values with [REDACTED]."""
    sanitized = text
    for env_name in SENSITIVE_ENV_VARS:
        val = os.getenv(env_name, "").strip()
        if len(val) >= 8 and val in sanitized:
            sanitized = sanitized.replace(val, "[REDACTED]")
    for _rule_name, pattern in SECRET_PATTERNS:
        sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized
