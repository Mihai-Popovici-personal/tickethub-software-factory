"""Verify that all Python dependencies, runtime versions, and GitHub Actions are strictly pinned."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from factory.config import REPO_ROOT

EXACT_REQ_LINE = re.compile(r"^[A-Za-z0-9_.\-]+==[A-Za-z0-9_.\-+!]+(\s*;.*)?$")
USES_LINE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
PINNED_ACTION = re.compile(r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-/]+@[0-9a-f]{40}$")
PYTHON_VER = re.compile(r"^\d+\.\d+\.\d+$")


def check_requirements_file(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.exists():
        return [f"Missing required lockfile: {path.name}"]
    for lineno, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if not EXACT_REQ_LINE.match(line):
            errors.append(
                f"{path.name}:{lineno} is not strictly pinned with '==': {line}"
            )
    return errors


def check_workflows(workflows_dir: Path) -> list[str]:
    errors: list[str] = []
    if not workflows_dir.exists():
        return ["Missing .github/workflows directory"]
    for wf in sorted(workflows_dir.glob("*.yml")):
        for lineno, raw_line in enumerate(wf.read_text(encoding="utf-8").splitlines(), start=1):
            match = USES_LINE.match(raw_line)
            if not match:
                continue
            action_ref = match.group(1)
            # Local composite actions starting with ./ are allowed
            if action_ref.startswith("./"):
                continue
            if not PINNED_ACTION.match(action_ref):
                errors.append(
                    f"{wf.relative_to(workflows_dir.parent.parent)}:{lineno} "
                    f"must pin GitHub Action to a 40-char commit SHA: {action_ref}"
                )
    return errors


def check_python_version(path: Path) -> list[str]:
    if not path.exists():
        return [f"Missing {path.name}"]
    ver = path.read_text(encoding="utf-8").strip()
    if not PYTHON_VER.match(ver):
        return [f"{path.name} must pin exact MAJOR.MINOR.PATCH version, found: {ver!r}"]
    return []


def run_all_checks(root: Path = REPO_ROOT) -> list[str]:
    errors: list[str] = []
    errors.extend(check_python_version(root / ".python-version"))
    errors.extend(check_requirements_file(root / "requirements.txt"))
    errors.extend(check_requirements_file(root / "requirements-dev.txt"))
    errors.extend(check_workflows(root / ".github" / "workflows"))
    return errors


def main() -> int:
    errors = run_all_checks()
    if errors:
        print("Pinned dependency check FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("Pinned dependency check PASSED: all Python packages, version, and Actions are exact.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
