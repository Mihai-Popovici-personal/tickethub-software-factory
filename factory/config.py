"""Central configuration for the Software Factory harness."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Default Gemini model (can be overridden via repository variable GEMINI_MODEL)
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# Coding agent write allowlist (least-privilege defense in depth).
# Even if a ticket contains prompt injection, the coding agent can NEVER modify
# workflows, harness scripts, dependency pins, or deployment config.
ALLOWED_WRITE_PREFIXES = (
    "app/",
    "tests/",
)

FORBIDDEN_PATH_PARTS = (
    ".github",
    ".git",
    "factory",
    ".env",
    "requirements",
    "render.yaml",
    "pyproject.toml",
)

# Files shown to the coding agent as read-only repository context
CONTEXT_GLOBS = (
    "app/**/*.py",
    "app/templates/**/*.html",
    "tests/**/*.py",
    "pyproject.toml",
)

MAX_REPAIR_ATTEMPTS = 2
