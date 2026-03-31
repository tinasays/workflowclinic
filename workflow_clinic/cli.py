from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from workflow_clinic.analyzers import (
    analyze_repository as analyze_supported_repository,
    analyze_workflow as analyze_supported_workflow,
)
from workflow_clinic.models import Evidence, GapFinding, RepositoryReport, WorkflowReport
from workflow_clinic.reporting import (
    report_to_doctor_plan,
    report_to_issue_markdown,
    report_to_json,
    report_to_summary,
)

ReportLike = WorkflowReport | RepositoryReport


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "analyze":
        report = analyze_workflow(Path(args.path), repo_root=args.repo_root)
        rendered = render_report(report, args.format)
        write_output(rendered, args.output)
        return 0

    if args.command == "analyze-repo":
        report = analyze_repository(Path(args.path))
        rendered = render_report(report, args.format)
        write_output(rendered, args.output)
        return 0

    if args.command == "github-bundle":
        return write_github_bundle(
            repo_root=Path(args.path),
            output_dir=Path(args.output_dir),
            changed_files=Path(args.changed_files) if args.changed_files else None,
            agent_mode=args.agent_mode,
        )

    if args.command == "preview-github-bundle":
        return write_github_preview(
            bundle_dir=Path(args.bundle_dir),
            output_path=Path(args.output) if args.output else None,
            repository=args.repository,
        )

    if args.command == "sync-github-issues":
        return sync_github_issues_from_bundle(
            bundle_dir=Path(args.bundle_dir),
            repository=args.repository or os.getenv("GITHUB_REPOSITORY"),
            token=os.getenv("GITHUB_TOKEN"),
        )

    if args.command == "sync-github-prs":
        return sync_github_prs_from_bundle(
            bundle_dir=Path(args.bundle_dir),
            repository=args.repository or os.getenv("GITHUB_REPOSITORY"),
            token=os.getenv("GITHUB_TOKEN"),
        )

    if args.command == "render-issue":
        report = load_report(Path(args.report))
        rendered = report_to_issue_markdown(report)
        write_output(rendered, args.output)
        return 0

    if args.command == "doctor-plan":
        report = load_report(Path(args.report))
        rendered = report_to_doctor_plan(report)
        write_output(rendered, args.output)
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="workflow-clinic",
        description="Detect cloudification gaps in bioinformatics workflows.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze_parser = subparsers.add_parser("analyze", help="Analyze a workflow file.")
    analyze_parser.add_argument("path", help="Path to the workflow file.")
    analyze_parser.add_argument(
        "--repo-root",
        help="Optional repository root used to discover nextflow.config and related workflow files.",
    )
    analyze_parser.add_argument(
        "--format",
        choices=["json", "summary", "markdown"],
        default="json",
        help="Output format for the report.",
    )
    analyze_parser.add_argument(
        "--output",
        help="Write output to a file instead of stdout.",
    )

    analyze_repo_parser = subparsers.add_parser(
        "analyze-repo", help="Analyze all supported workflows in a repository."
    )
    analyze_repo_parser.add_argument("path", help="Path to the repository root.")
    analyze_repo_parser.add_argument(
        "--format",
        choices=["json", "summary", "markdown"],
        default="json",
        help="Output format for the report.",
    )
    analyze_repo_parser.add_argument("--output", help="Write output to a file.")

    github_parser = subparsers.add_parser(
        "github-bundle",
        help="Generate PR-friendly markdown and artifacts for GitHub Actions.",
    )
    github_parser.add_argument("path", help="Path to the repository root.")
    github_parser.add_argument(
        "--output-dir",
        default="artifacts/github",
        help="Directory where the GitHub bundle files should be written.",
    )
    github_parser.add_argument(
        "--changed-files",
        help="Optional newline-delimited file of changed workflow paths; when provided only changed supported workflows are analyzed.",
    )
    github_parser.add_argument(
        "--agent-mode",
        choices=["auto", "required", "off"],
        default="auto",
        help="Whether to use the AI agent team when building the GitHub bundle.",
    )

    preview_parser = subparsers.add_parser(
        "preview-github-bundle",
        help="Render a local HTML preview for a GitHub bundle.",
    )
    preview_parser.add_argument(
        "bundle_dir",
        help="Directory created by `github-bundle`.",
    )
    preview_parser.add_argument(
        "--output",
        help="HTML output path. Defaults to <bundle_dir>/index.html.",
    )
    preview_parser.add_argument(
        "--repository",
        help="Optional owner/repo label shown in the preview.",
    )

    sync_issues_parser = subparsers.add_parser(
        "sync-github-issues",
        help="Create or update GitHub issues from an agent-generated GitHub bundle.",
    )
    sync_issues_parser.add_argument(
        "bundle_dir",
        help="Directory created by `github-bundle`.",
    )
    sync_issues_parser.add_argument(
        "--repository",
        help="GitHub repository in owner/repo form. Defaults to GITHUB_REPOSITORY.",
    )

    sync_prs_parser = subparsers.add_parser(
        "sync-github-prs",
        help="Create or update GitHub pull requests from an agent-generated GitHub bundle.",
    )
    sync_prs_parser.add_argument(
        "bundle_dir",
        help="Directory created by `github-bundle`.",
    )
    sync_prs_parser.add_argument(
        "--repository",
        help="GitHub repository in owner/repo form. Defaults to GITHUB_REPOSITORY.",
    )

    render_issue_parser = subparsers.add_parser(
        "render-issue", help="Render a JSON report into issue markdown."
    )
    render_issue_parser.add_argument("report", help="Path to a JSON report.")
    render_issue_parser.add_argument("--output", help="Write output to a file.")

    doctor_parser = subparsers.add_parser(
        "doctor-plan", help="Generate a deterministic remediation plan."
    )
    doctor_parser.add_argument("report", help="Path to a JSON report.")
    doctor_parser.add_argument("--output", help="Write output to a file.")

    return parser


def analyze_workflow(path: Path, repo_root: str | None = None) -> WorkflowReport:
    root = Path(repo_root) if repo_root else None
    return analyze_supported_workflow(path, repo_root=root)


def analyze_repository(path: Path) -> RepositoryReport:
    return analyze_supported_repository(path)


def render_report(report: ReportLike, output_format: str) -> str:
    if output_format == "json":
        return report_to_json(report)
    if output_format == "summary":
        return report_to_summary(report)
    if output_format == "markdown":
        return report_to_issue_markdown(report)
    raise ValueError(f"Unsupported output format: {output_format}")


def write_github_bundle(
    repo_root: Path,
    output_dir: Path,
    changed_files: Path | None,
    agent_mode: str,
) -> int:
    from workflow_clinic.github_integration import (
        agent_result_to_json,
        build_github_bundle,
        read_changed_files_file,
    )

    changed = read_changed_files_file(changed_files) if changed_files else None
    bundle = build_github_bundle(repo_root, changed_files=changed, agent_mode=agent_mode)

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(bundle.report_json, encoding="utf-8")
    (output_dir / "summary.txt").write_text(bundle.summary, encoding="utf-8")
    (output_dir / "pr_comment.md").write_text(bundle.comment_markdown, encoding="utf-8")
    (output_dir / "issue_bundle.md").write_text(bundle.issue_markdown, encoding="utf-8")
    (output_dir / "doctor_plan.md").write_text(bundle.doctor_plan, encoding="utf-8")
    (output_dir / "changed_workflows.txt").write_text(
        "\n".join(bundle.changed_workflow_paths), encoding="utf-8"
    )
    (output_dir / "agent_outputs.json").write_text(
        agent_result_to_json(bundle.agent_team_result), encoding="utf-8"
    )

    print(f"GitHub bundle written to {output_dir}")
    return 0


def sync_github_issues_from_bundle(
    bundle_dir: Path, repository: str | None, token: str | None
) -> int:
    from workflow_clinic.agent_team import (
        AgentTeamResult,
        CriticReview,
        DoctorDraft,
        FixDraft,
        IssueDraft,
    )
    from workflow_clinic.github_integration import GitHubBundle, sync_github_issues

    if not repository:
        raise ValueError("GitHub repository is required. Pass --repository or set GITHUB_REPOSITORY.")
    if not token:
        raise ValueError("GITHUB_TOKEN is required to sync issues.")

    report = load_report(bundle_dir / "report.json")
    payload = json.loads((bundle_dir / "agent_outputs.json").read_text(encoding="utf-8"))
    if not payload:
        raise ValueError("No agent outputs found in bundle; run github-bundle with agent mode enabled.")

    agent_team_result = AgentTeamResult(
        repository_summary=payload["repository_summary"],
        critic_reviews=[CriticReview(**item) for item in payload["critic_reviews"]],
        issue_drafts=[IssueDraft(**item) for item in payload["issue_drafts"]],
        doctor_drafts=[DoctorDraft(**item) for item in payload["doctor_drafts"]],
        fix_drafts=[FixDraft(**item) for item in payload.get("fix_drafts", [])],
    )
    bundle = GitHubBundle(
        report=report,
        summary=(bundle_dir / "summary.txt").read_text(encoding="utf-8"),
        comment_markdown=(bundle_dir / "pr_comment.md").read_text(encoding="utf-8"),
        issue_markdown=(bundle_dir / "issue_bundle.md").read_text(encoding="utf-8"),
        doctor_plan=(bundle_dir / "doctor_plan.md").read_text(encoding="utf-8"),
        report_json=(bundle_dir / "report.json").read_text(encoding="utf-8"),
        changed_workflow_paths=(bundle_dir / "changed_workflows.txt").read_text(encoding="utf-8").splitlines(),
        agent_team_result=agent_team_result,
    )
    results = sync_github_issues(bundle, token=token, repository=repository)
    for item in results:
        print(f"{item.workflow_path}: issue #{item.issue_number} {item.action} {item.url}")
    return 0


def write_github_preview(
    bundle_dir: Path,
    output_path: Path | None,
    repository: str | None,
) -> int:
    from workflow_clinic.preview import render_bundle_preview

    resolved_output = output_path or (bundle_dir / "index.html")
    content = render_bundle_preview(
        bundle_dir=bundle_dir,
        output_path=resolved_output,
        repository=repository,
    )
    resolved_output.parent.mkdir(parents=True, exist_ok=True)
    resolved_output.write_text(content, encoding="utf-8")
    print(f"GitHub preview written to {resolved_output}")
    return 0


def sync_github_prs_from_bundle(
    bundle_dir: Path, repository: str | None, token: str | None
) -> int:
    from workflow_clinic.agent_team import (
        AgentTeamResult,
        CriticReview,
        DoctorDraft,
        FixDraft,
        IssueDraft,
    )
    from workflow_clinic.github_integration import GitHubBundle, sync_github_pull_requests

    if not repository:
        raise ValueError("GitHub repository is required. Pass --repository or set GITHUB_REPOSITORY.")
    if not token:
        raise ValueError("GITHUB_TOKEN is required to sync pull requests.")

    report = load_report(bundle_dir / "report.json")
    payload = json.loads((bundle_dir / "agent_outputs.json").read_text(encoding="utf-8"))
    if not payload:
        raise ValueError("No agent outputs found in bundle; run github-bundle with agent mode enabled.")

    agent_team_result = AgentTeamResult(
        repository_summary=payload["repository_summary"],
        critic_reviews=[CriticReview(**item) for item in payload["critic_reviews"]],
        issue_drafts=[IssueDraft(**item) for item in payload["issue_drafts"]],
        doctor_drafts=[DoctorDraft(**item) for item in payload["doctor_drafts"]],
        fix_drafts=[FixDraft(**item) for item in payload.get("fix_drafts", [])],
    )
    bundle = GitHubBundle(
        report=report,
        summary=(bundle_dir / "summary.txt").read_text(encoding="utf-8"),
        comment_markdown=(bundle_dir / "pr_comment.md").read_text(encoding="utf-8"),
        issue_markdown=(bundle_dir / "issue_bundle.md").read_text(encoding="utf-8"),
        doctor_plan=(bundle_dir / "doctor_plan.md").read_text(encoding="utf-8"),
        report_json=(bundle_dir / "report.json").read_text(encoding="utf-8"),
        changed_workflow_paths=(bundle_dir / "changed_workflows.txt").read_text(encoding="utf-8").splitlines(),
        agent_team_result=agent_team_result,
    )
    results = sync_github_pull_requests(bundle, token=token, repository=repository)
    for item in results:
        print(f"{item.workflow_path}: PR #{item.pull_number} {item.action} {item.url}")
    return 0


def write_output(content: str, output_path: str | None) -> None:
    if output_path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return
    print(content)


def load_report(path: Path) -> ReportLike:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("report_kind") == "repository" or "workflow_reports" in payload:
        return load_repository_report(payload)
    return load_workflow_report(payload)


def load_repository_report(payload: dict[str, object]) -> RepositoryReport:
    workflow_reports = [
        load_workflow_report(item) for item in payload.get("workflow_reports", [])
    ]
    return RepositoryReport(
        report_kind="repository",
        repo_path=str(payload["repo_path"]),
        analyzed_at=str(payload["analyzed_at"]),
        summary=dict(payload["summary"]),
        workflow_reports=workflow_reports,
        metadata=dict(payload.get("metadata", {})),
    )


def load_workflow_report(payload: dict[str, object]) -> WorkflowReport:
    findings = []
    for item in payload["findings"]:
        findings.append(
            GapFinding(
                rule_id=item["rule_id"],
                severity=item["severity"],
                category=item["category"],
                title=item["title"],
                target=item["target"],
                description=item["description"],
                rationale=item["rationale"],
                recommendation=item["recommendation"],
                confidence=float(item["confidence"]),
                evidence=[
                    Evidence(
                        line=evidence["line"],
                        snippet=evidence["snippet"],
                        source=evidence.get("source"),
                    )
                    for evidence in item.get("evidence", [])
                ],
            )
        )
    return WorkflowReport(
        report_kind="workflow",
        workflow_type=payload["workflow_type"],
        workflow_path=payload["workflow_path"],
        analyzed_at=payload["analyzed_at"],
        cloud_ready_score=int(payload["cloud_ready_score"]),
        summary=payload["summary"],
        findings=findings,
        metadata=payload.get("metadata", {}),
    )
