"""Structured audit log emitter and viewer for every software factory action.

Every record captures:
  - who:    agent or pipeline identity (+ actor / model)
  - what:   action performed and concise details
  - when:   UTC ISO-8601 timestamp
  - ticket: GitHub issue number served (e.g. '#1')
plus traceability metadata (PR, commit SHA, GitHub Actions run URL, outcome, tokens).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from factory.secrets_guard import redact_secrets


def build_event(
    *,
    who: str,
    what: str,
    ticket: str | int,
    outcome: str,
    details: str = "",
    pr: str | int | None = None,
    commit: str | None = None,
    model: str | None = None,
    prompt_tokens: int | None = None,
    output_tokens: int | None = None,
    actor: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    ticket_str = str(ticket).strip()
    if ticket_str and not ticket_str.startswith("#") and ticket_str.isdigit():
        ticket_str = f"#{ticket_str}"

    pr_str: str | None = None
    if pr is not None and str(pr).strip():
        raw_pr = str(pr).strip()
        pr_str = f"#{raw_pr}" if raw_pr.isdigit() else raw_pr

    repo = os.getenv("GITHUB_REPOSITORY", "")
    run_id = os.getenv("GITHUB_RUN_ID", "")
    server = os.getenv("GITHUB_SERVER_URL", "https://github.com")
    run_url = f"{server}/{repo}/actions/runs/{run_id}" if (repo and run_id) else ""

    event: dict[str, Any] = {
        "when": now,
        "who": who,
        "actor": actor or os.getenv("GITHUB_ACTOR", "local"),
        "what": redact_secrets(what),
        "ticket": ticket_str or "n/a",
        "pr": pr_str,
        "commit": (commit or os.getenv("GITHUB_SHA", ""))[:12] or None,
        "model": model,
        "outcome": outcome,
        "details": redact_secrets(details),
        "run_url": run_url or None,
    }
    if prompt_tokens is not None or output_tokens is not None:
        event["tokens"] = {
            "prompt": prompt_tokens or 0,
            "output": output_tokens or 0,
        }
    return event


def write_event_file(event: dict[str, Any], out_path: Path) -> None:
    """Write a single JSON audit event file (picked up by the separate audit-record job)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(event, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(event: dict[str, Any], log_path: Path) -> None:
    """Append a single JSON line to the append-only audit JSONL file."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")


def load_events(log_path: Path, ticket: str | None = None) -> list[dict[str, Any]]:
    """Read events from a JSONL audit log, optionally filtered by ticket number."""
    if not log_path.exists():
        return []
    target = None
    if ticket:
        t = ticket.strip()
        target = f"#{t}" if t.isdigit() else t

    events: list[dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        if target is None or item.get("ticket") == target:
            events.append(item)
    return events


def format_markdown_table(events: list[dict[str, Any]]) -> str:
    if not events:
        return "_No audit events recorded._"
    lines = [
        "| When (UTC) | Who | Ticket | What | Outcome | Details |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for e in events:
        details = str(e.get("details", "")).replace("|", "\\|").replace("\n", " ")[:120]
        lines.append(
            f"| `{e.get('when', '')}` | `{e.get('who', '')}` | `{e.get('ticket', '')}` "
            f"| {e.get('what', '')} | **{e.get('outcome', '')}** | {details} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Software Factory Audit Log CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    emit_p = sub.add_parser("emit", help="Write a structured audit event JSON file")
    emit_p.add_argument("--who", required=True)
    emit_p.add_argument("--what", required=True)
    emit_p.add_argument("--ticket", required=True)
    emit_p.add_argument("--outcome", required=True)
    emit_p.add_argument("--details", default="")
    emit_p.add_argument("--pr", default=None)
    emit_p.add_argument("--commit", default=None)
    emit_p.add_argument("--model", default=None)
    emit_p.add_argument("--actor", default=None)
    emit_p.add_argument("--out", required=True, help="Output JSON file path")

    show_p = sub.add_parser("show", help="Display audit events from a JSONL file")
    show_p.add_argument("--log", default="audit/events.jsonl")
    show_p.add_argument("--ticket", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "emit":
        event = build_event(
            who=args.who,
            what=args.what,
            ticket=args.ticket,
            outcome=args.outcome,
            details=args.details,
            pr=args.pr,
            commit=args.commit,
            model=args.model,
            actor=args.actor,
        )
        write_event_file(event, Path(args.out))
        print(json.dumps(event))
        return 0

    if args.cmd == "show":
        events = load_events(Path(args.log), ticket=args.ticket)
        print(format_markdown_table(events))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
