from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from workflow_clinic.agent_team import AgentTeamResult, WorkflowClinicAgentTeam
from workflow_clinic.analyzers import analyze_repository, detect_workflow_type
from workflow_clinic.github_api import GitHubIssueClient, IssueSyncResult, PullRequestSyncResult
from workflow_clinic.llm import build_openai_client_from_env
from workflow_clinic.models import RepositoryReport
from workflow_clinic.reporting import (
    report_to_doctor_plan,
    report_to_github_comment,
    report_to_issue_markdown,
    report_to_json,
    report_to_summary,
)


@dataclass(slots=True)
class GitHubBundle:
    report: RepositoryReport
    summary: str
    comment_markdown: str
    issue_markdown: str
    doctor_plan: str
    report_json: str
    changed_workflow_paths: list[str]
    agent_team_result: AgentTeamResult | None = None


def build_github_bundle(
    repo_root: Path,
    changed_files: list[str] | None = None,
    *,
    agent_mode: str = "auto",
    agent_team: WorkflowClinicAgentTeam | None = None,
) -> GitHubBundle:
    normalized_changed_files = normalize_changed_files(changed_files)
    changed_workflow_paths = select_changed_workflow_paths(repo_root, normalized_changed_files or [])
    workflow_paths = None
    if normalized_changed_files is not None:
        if changed_workflow_paths:
            workflow_paths = [repo_root / relative_path for relative_path in changed_workflow_paths]
        elif not should_analyze_full_repository(normalized_changed_files):
            workflow_paths = []
    report = analyze_repository(repo_root, workflow_paths=workflow_paths)

    resolved_agent_team = resolve_agent_team(agent_mode=agent_mode, provided_agent_team=agent_team)
    agent_team_result = (
        resolved_agent_team.review_repository(report) if resolved_agent_team is not None else None
    )

    comment_markdown = report_to_github_comment(
        report,
        changed_workflow_paths,
        agent_summary=agent_team_result.repository_summary if agent_team_result else None,
        issue_sync_results=None,
    )
    doctor_plan = (
        render_agent_doctor_plan(report, agent_team_result)
        if agent_team_result
        else report_to_doctor_plan(report)
    )
    issue_markdown = (
        render_agent_issue_bundle(report, agent_team_result)
        if agent_team_result
        else report_to_issue_markdown(report)
    )

    return GitHubBundle(
        report=report,
        summary=report_to_summary(report),
        comment_markdown=comment_markdown,
        issue_markdown=issue_markdown,
        doctor_plan=doctor_plan,
        report_json=report_to_json(report),
        changed_workflow_paths=changed_workflow_paths,
        agent_team_result=agent_team_result,
    )


def resolve_agent_team(
    *, agent_mode: str, provided_agent_team: WorkflowClinicAgentTeam | None
) -> WorkflowClinicAgentTeam | None:
    if provided_agent_team is not None:
        return provided_agent_team
    if agent_mode == "off":
        return None

    client = build_openai_client_from_env()
    if client is None:
        if agent_mode == "required":
            raise RuntimeError("Agent mode is required but OPENAI_API_KEY is not set.")
        return None
    return WorkflowClinicAgentTeam(client)


def sync_github_issues(
    bundle: GitHubBundle,
    *,
    token: str,
    repository: str,
    client: GitHubIssueClient | None = None,
) -> list[IssueSyncResult]:
    if bundle.agent_team_result is None:
        raise RuntimeError("No agent-generated issue drafts are available to sync.")
    issue_client = client or GitHubIssueClient(token=token, repository=repository)
    return issue_client.sync_issue_drafts(bundle.agent_team_result.issue_drafts)


def sync_github_pull_requests(
    bundle: GitHubBundle,
    *,
    token: str,
    repository: str,
    client: GitHubIssueClient | None = None,
) -> list[PullRequestSyncResult]:
    if bundle.agent_team_result is None:
        raise RuntimeError("No agent-generated outputs are available to sync.")
    issue_client = client or GitHubIssueClient(token=token, repository=repository)
    return issue_client.sync_fix_drafts(bundle.agent_team_result.fix_drafts)


def select_changed_workflow_paths(repo_root: Path, changed_files: list[str]) -> list[str]:
    repo_root = repo_root.resolve()
    selected: list[str] = []
    seen: set[str] = set()

    for item in changed_files:
        normalized = item.strip().replace("\\", "/")
        if not normalized:
            continue
        path = (repo_root / normalized).resolve()
        if not path.exists() or not path.is_file():
            continue
        if detect_workflow_type(path) is None:
            continue
        try:
            relative = path.relative_to(repo_root).as_posix()
        except ValueError:
            continue
        if relative in seen:
            continue
        seen.add(relative)
        selected.append(relative)

    return sorted(selected)


def read_changed_files_file(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def should_analyze_full_repository(changed_files: list[str]) -> bool:
    trigger_files = {
        "nextflow.config",
        ".github/workflows/workflow-clinic.yml",
    }
    return any(item.strip().replace("\\", "/") in trigger_files or Path(item.strip()).name in trigger_files for item in changed_files if item.strip())


def normalize_changed_files(changed_files: list[str] | None) -> list[str] | None:
    if changed_files is None:
        return None
    normalized = [item.strip() for item in changed_files if item and item.strip()]
    if not normalized:
        return None
    return normalized


def render_agent_issue_bundle(
    report: RepositoryReport, agent_team_result: AgentTeamResult
) -> str:
    lines = [f"# Workflow Clinic issues: {Path(report.repo_path).name}", ""]
    if not agent_team_result.issue_drafts:
        lines.append("No issue drafts were produced.")
        return "\n".join(lines)

    for index, issue in enumerate(agent_team_result.issue_drafts, start=1):
        lines.extend(
            [
                f"## {index}. {issue.title}",
                "",
                issue.body,
                "",
                f"Labels: {', '.join(issue.labels) if issue.labels else 'none'}",
                "",
            ]
        )
    return "\n".join(lines)


def render_agent_doctor_plan(
    report: RepositoryReport, agent_team_result: AgentTeamResult
) -> str:
    lines = [f"# Workflow Doctor agent plan: {Path(report.repo_path).name}", ""]
    if not agent_team_result.doctor_drafts:
        lines.append("No doctor drafts were produced.")
        return "\n".join(lines)

    for draft in agent_team_result.doctor_drafts:
        lines.extend(
            [
                f"## {Path(draft.workflow_path).name}",
                "",
                draft.summary,
                "",
                "Patch strategy:",
            ]
        )
        for item in draft.patch_strategy:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("Guardrails:")
        for item in draft.guardrails:
            lines.append(f"- {item}")
        lines.append("")

    if agent_team_result.fix_drafts:
        lines.extend(["Fix proposals:", ""])
        for draft in agent_team_result.fix_drafts:
            lines.append(f"- `{draft.workflow_path}` -> branch `workflow-clinic/{draft.branch_name}`")
        lines.append("")
    return "\n".join(lines)


def agent_result_to_json(agent_team_result: AgentTeamResult | None) -> str:
    if agent_team_result is None:
        return json.dumps({})
    return json.dumps(agent_team_result.to_dict(), indent=2)
