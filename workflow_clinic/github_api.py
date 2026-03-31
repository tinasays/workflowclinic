from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from workflow_clinic.agent_team import FixDraft, IssueDraft


Transport = Callable[[str, str, dict[str, Any] | None], Any]


@dataclass(slots=True)
class IssueSyncResult:
    workflow_path: str
    issue_number: int
    action: str
    url: str


@dataclass(slots=True)
class PullRequestSyncResult:
    workflow_path: str
    pull_number: int
    action: str
    url: str
    branch: str


class GitHubIssueClient:
    def __init__(
        self,
        *,
        token: str,
        repository: str,
        api_base: str = "https://api.github.com",
        transport: Transport | None = None,
    ) -> None:
        self.token = token
        self.repository = repository
        self.api_base = api_base.rstrip("/")
        self.transport = transport

    def sync_issue_drafts(self, issue_drafts: list[IssueDraft]) -> list[IssueSyncResult]:
        existing_issues = self.list_open_issues()
        results: list[IssueSyncResult] = []
        for draft in issue_drafts:
            marker = workflow_issue_marker(draft.workflow_path)
            existing = next((issue for issue in existing_issues if marker in issue.get("body", "")), None)
            if existing:
                updated = self.update_issue(existing["number"], draft.title, draft.body, draft.labels)
                results.append(
                    IssueSyncResult(
                        workflow_path=draft.workflow_path,
                        issue_number=updated["number"],
                        action="updated",
                        url=updated["html_url"],
                    )
                )
                continue
            created = self.create_issue(draft.title, draft.body, draft.labels)
            results.append(
                IssueSyncResult(
                    workflow_path=draft.workflow_path,
                    issue_number=created["number"],
                    action="created",
                    url=created["html_url"],
                )
            )
        return results

    def sync_fix_drafts(self, fix_drafts: list[FixDraft]) -> list[PullRequestSyncResult]:
        repository = self.get_repository()
        default_branch = repository["default_branch"]
        owner = self.repository.split("/", 1)[0]
        results: list[PullRequestSyncResult] = []

        for draft in fix_drafts:
            branch = f"workflow-clinic/{draft.branch_name}"
            self.ensure_branch(branch=branch, base_branch=default_branch)
            file_info = self.get_file(draft.workflow_path, ref=default_branch)
            existing_content = file_info["content"]
            if normalize_newlines(existing_content) == normalize_newlines(draft.updated_content):
                continue
            self.upsert_file(
                path=draft.workflow_path,
                branch=branch,
                message=draft.commit_message,
                content=draft.updated_content,
                sha=file_info["sha"],
            )
            open_prs = self.list_open_pull_requests(head=f"{owner}:{branch}", base=default_branch)
            marker = workflow_pr_marker(draft.workflow_path)
            existing_pr = next((item for item in open_prs if marker in item.get("body", "")), None)
            pr_body = append_pr_marker(draft.pr_body, draft.workflow_path)
            if existing_pr:
                updated = self.update_pull_request(existing_pr["number"], draft.pr_title, pr_body)
                results.append(
                    PullRequestSyncResult(
                        workflow_path=draft.workflow_path,
                        pull_number=updated["number"],
                        action="updated",
                        url=updated["html_url"],
                        branch=branch,
                    )
                )
                continue
            created = self.create_pull_request(
                title=draft.pr_title,
                body=pr_body,
                head=branch,
                base=default_branch,
            )
            results.append(
                PullRequestSyncResult(
                    workflow_path=draft.workflow_path,
                    pull_number=created["number"],
                    action="created",
                    url=created["html_url"],
                    branch=branch,
                )
            )
        return results

    def list_open_issues(self) -> list[dict[str, Any]]:
        response = self._request("GET", f"/repos/{self.repository}/issues?state=open&per_page=100", None)
        return [item for item in response if "pull_request" not in item]

    def list_open_pull_requests(self, *, head: str, base: str) -> list[dict[str, Any]]:
        query = urllib.parse.urlencode({"state": "open", "head": head, "base": base, "per_page": 100})
        response = self._request("GET", f"/repos/{self.repository}/pulls?{query}", None)
        return list(response)

    def get_repository(self) -> dict[str, Any]:
        return self._request("GET", f"/repos/{self.repository}", None)

    def get_ref(self, ref_name: str) -> dict[str, Any]:
        return self._request("GET", f"/repos/{self.repository}/git/ref/heads/{ref_name}", None)

    def create_ref(self, ref_name: str, sha: str) -> dict[str, Any]:
        payload = {"ref": f"refs/heads/{ref_name}", "sha": sha}
        return self._request("POST", f"/repos/{self.repository}/git/refs", payload)

    def ensure_branch(self, *, branch: str, base_branch: str) -> None:
        try:
            self.get_ref(branch)
            return
        except RuntimeError:
            base_ref = self.get_ref(base_branch)
            self.create_ref(branch, base_ref["object"]["sha"])

    def get_file(self, path: str, *, ref: str) -> dict[str, str]:
        encoded_path = urllib.parse.quote(path, safe="/")
        response = self._request("GET", f"/repos/{self.repository}/contents/{encoded_path}?ref={urllib.parse.quote(ref, safe='')}", None)
        content = base64.b64decode(response["content"]).decode("utf-8")
        return {"sha": response["sha"], "content": content}

    def upsert_file(
        self,
        *,
        path: str,
        branch: str,
        message: str,
        content: str,
        sha: str | None = None,
    ) -> dict[str, Any]:
        encoded_path = urllib.parse.quote(path, safe="/")
        payload: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        return self._request("PUT", f"/repos/{self.repository}/contents/{encoded_path}", payload)

    def create_issue(self, title: str, body: str, labels: list[str]) -> dict[str, Any]:
        payload = {"title": title, "body": body, "labels": labels}
        return self._request("POST", f"/repos/{self.repository}/issues", payload)

    def update_issue(
        self, issue_number: int, title: str, body: str, labels: list[str]
    ) -> dict[str, Any]:
        payload = {"title": title, "body": body, "labels": labels}
        return self._request("PATCH", f"/repos/{self.repository}/issues/{issue_number}", payload)

    def create_pull_request(self, *, title: str, body: str, head: str, base: str) -> dict[str, Any]:
        payload = {"title": title, "body": body, "head": head, "base": base}
        return self._request("POST", f"/repos/{self.repository}/pulls", payload)

    def update_pull_request(self, pull_number: int, title: str, body: str) -> dict[str, Any]:
        payload = {"title": title, "body": body}
        return self._request("PATCH", f"/repos/{self.repository}/pulls/{pull_number}", payload)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None
    ) -> Any:
        if self.transport is not None:
            return self.transport(method, path, payload)

        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.api_base}{path}",
            data=data,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # pragma: no cover - network boundary
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GitHub API request failed: {exc.code} {body}") from exc


def workflow_issue_marker(workflow_path: str) -> str:
    normalized = workflow_path.replace("\\", "/")
    return f"<!-- workflow-clinic-issue:{normalized} -->"


def workflow_pr_marker(workflow_path: str) -> str:
    normalized = workflow_path.replace("\\", "/")
    return f"<!-- workflow-clinic-pr:{normalized} -->"


def append_pr_marker(body: str, workflow_path: str) -> str:
    marker = workflow_pr_marker(workflow_path)
    if marker in body:
        return body
    return f"{body.rstrip()}\n\n{marker}\n"


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").strip()
