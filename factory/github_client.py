"""Minimal standard-library GitHub REST API client."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from factory.secrets_guard import redact_secrets


class GitHubClient:
    def __init__(self, repo: str, token: str) -> None:
        if not repo or "/" not in repo:
            raise ValueError("GITHUB_REPOSITORY must be in 'owner/name' format.")
        if not token:
            raise ValueError("GitHub API token is required.")
        self.repo = repo
        self.token = token
        self.base_url = f"https://api.github.com/repos/{repo}"

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | list[Any] | None = None,
        accept: str = "application/vnd.github+json",
    ) -> Any:
        url = f"{self.base_url}{path}" if path.startswith("/") else path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url=url,
            data=data,
            headers={
                "Accept": accept,
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "tickethub-software-factory",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
                if accept == "application/vnd.github.v3.diff":
                    return raw
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            err_body = redact_secrets(exc.read().decode("utf-8", errors="replace"))
            raise RuntimeError(
                f"GitHub API {method} {path} failed with HTTP {exc.code}: {err_body[:500]}"
            ) from None

    # ---- Issues ----
    def get_issue(self, issue_number: int) -> dict[str, Any]:
        return self._request("GET", f"/issues/{issue_number}")

    def create_issue(
        self, title: str, body: str, labels: list[str] | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels
        return self._request("POST", "/issues", payload)

    def add_issue_comment(self, issue_number: int, body: str) -> dict[str, Any]:
        return self._request("POST", f"/issues/{issue_number}/comments", {"body": body})

    def ensure_labels(self, labels: list[tuple[str, str, str]]) -> None:
        """Create labels if they don't already exist (name, color, description)."""
        existing = {
            item["name"].lower() for item in self._request("GET", "/labels?per_page=100")
        }
        for name, color, description in labels:
            if name.lower() not in existing:
                try:
                    self._request(
                        "POST",
                        "/labels",
                        {"name": name, "color": color, "description": description},
                    )
                except RuntimeError:
                    pass

    def add_labels(self, issue_number: int, labels: list[str]) -> None:
        self._request("POST", f"/issues/{issue_number}/labels", {"labels": labels})

    # ---- Pull Requests ----
    def get_pr(self, pr_number: int) -> dict[str, Any]:
        return self._request("GET", f"/pulls/{pr_number}")

    def get_pr_diff(self, pr_number: int) -> str:
        return self._request(
            "GET", f"/pulls/{pr_number}", accept="application/vnd.github.v3.diff"
        )

    def list_open_prs_for_head(self, head_branch: str) -> list[dict[str, Any]]:
        owner = self.repo.split("/")[0]
        return self._request("GET", f"/pulls?state=open&head={owner}:{head_branch}")

    def find_pr_by_commit(self, sha: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/commits/{sha}/pulls")

    def create_pr(self, *, title: str, body: str, head: str, base: str = "main") -> dict[str, Any]:
        return self._request(
            "POST",
            "/pulls",
            {"title": title, "body": body, "head": head, "base": base},
        )

    def submit_pr_review(self, pr_number: int, *, event: str, body: str) -> dict[str, Any]:
        """Submit a GitHub PR review ('APPROVE', 'REQUEST_CHANGES', or 'COMMENT')."""
        return self._request(
            "POST",
            f"/pulls/{pr_number}/reviews",
            {"event": event, "body": body},
        )
