"""Append an audit event JSON line to the dedicated `audit-log` branch.

Runs inside an isolated `audit-record` job with NO LLM API keys and NO production
deploy secrets. Never touches the protected `main` branch.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from factory.audit import append_jsonl, format_markdown_table
from factory.secrets_guard import redact_secrets


def run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)


def write_job_summary(event: dict) -> None:
    summary_path = os.getenv("GITHUB_STEP_SUMMARY", "")
    if not summary_path:
        return
    md = "### Audit Log Entry Recorded\n\n" + format_markdown_table([event]) + "\n"
    with Path(summary_path).open("a", encoding="utf-8") as fh:
        fh.write(md)


def main() -> int:
    raw = os.getenv("AUDIT_EVENT_JSON", "").strip()
    if not raw:
        print("No AUDIT_EVENT_JSON provided; skipping audit branch update.")
        return 0

    event = json.loads(raw)
    write_job_summary(event)

    repo = os.getenv("GITHUB_REPOSITORY", "")
    token = os.getenv("GITHUB_TOKEN", "")
    if not repo or not token:
        print("Missing GITHUB_REPOSITORY or GITHUB_TOKEN; wrote summary only.")
        return 0

    remote_url = f"https://x-access-token:{token}@github.com/{repo}.git"
    branch = "audit-log"

    with tempfile.TemporaryDirectory(prefix="audit-log-") as tmp:
        work = Path(tmp)
        run_cmd(["git", "init"], cwd=work)
        run_cmd(["git", "config", "user.name", "Factory Audit Recorder"], cwd=work)
        run_cmd(["git", "config", "user.email", "audit-recorder@tickethub.local"], cwd=work)
        run_cmd(["git", "remote", "add", "origin", remote_url], cwd=work)

        for attempt in range(1, 4):
            fetch = run_cmd(["git", "fetch", "origin", branch], cwd=work)
            if fetch.returncode == 0:
                run_cmd(["git", "checkout", "-B", branch, f"origin/{branch}"], cwd=work)
            else:
                run_cmd(["git", "checkout", "--orphan", branch], cwd=work)

            log_file = work / "audit" / "events.jsonl"
            append_jsonl(event, log_file)
            run_cmd(["git", "add", "audit/events.jsonl"], cwd=work)

            who = event.get("who", "factory")
            ticket = event.get("ticket", "n/a")
            what = event.get("what", "event")
            commit = run_cmd(
                ["git", "commit", "-m", f"audit({who}): {what} [{ticket}]"],
                cwd=work,
            )
            if commit.returncode != 0:
                err = redact_secrets(commit.stderr or commit.stdout)
                raise RuntimeError(f"Failed to commit audit entry: {err}")

            push = run_cmd(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], cwd=work)
            if push.returncode == 0:
                print(f"Appended audit entry to branch '{branch}' for {who} ({ticket}).")
                return 0

            print(f"Audit push conflict (attempt {attempt}/3); retrying...")
            run_cmd(["git", "reset", "--hard", "HEAD~1"], cwd=work)
            time.sleep(attempt)

    raise RuntimeError("Failed to push audit entry after 3 attempts.")


if __name__ == "__main__":
    sys.exit(main())
