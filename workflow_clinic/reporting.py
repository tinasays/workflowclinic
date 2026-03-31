from __future__ import annotations

import json
from pathlib import Path

from workflow_clinic.models import RepositoryReport, WorkflowReport

ReportLike = WorkflowReport | RepositoryReport


def report_to_json(report: ReportLike) -> str:
    return json.dumps(report.to_dict(), indent=2)


def report_to_summary(report: ReportLike) -> str:
    if isinstance(report, RepositoryReport):
        return repository_report_to_summary(report)
    return workflow_report_to_summary(report)


def report_to_issue_markdown(report: ReportLike) -> str:
    if isinstance(report, RepositoryReport):
        return repository_report_to_issue_markdown(report)
    return workflow_report_to_issue_markdown(report)


def report_to_doctor_plan(report: ReportLike) -> str:
    if isinstance(report, RepositoryReport):
        return repository_report_to_doctor_plan(report)
    return workflow_report_to_doctor_plan(report)


def report_to_github_comment(
    report: RepositoryReport,
    changed_workflow_paths: list[str] | None = None,
    agent_summary: str | None = None,
    issue_sync_results: list[object] | None = None,
) -> str:
    counts = report.summary["severity_counts"]
    changed_note = ""
    if changed_workflow_paths:
        changed_note = f"Changed workflows in this PR: `{len(changed_workflow_paths)}`  \n"

    lines = [
        "## Workflow Clinic",
        "",
        changed_note + f"Average cloud-ready score: `{report.summary['average_cloud_ready_score']}/100`  ",
        f"Findings: `{report.summary['total_findings']}` "
        f"(critical={counts['critical']}, high={counts['high']}, medium={counts['medium']}, low={counts['low']})",
        "",
    ]

    if agent_summary:
        lines.extend(
            [
                "### Agent Summary",
                "",
                agent_summary,
                "",
            ]
        )

    if issue_sync_results:
        lines.append("### Repository Issues")
        lines.append("")
        for item in issue_sync_results:
            issue_number = getattr(item, "issue_number", "?")
            action = getattr(item, "action", "synced")
            url = getattr(item, "url", "")
            workflow_path = getattr(item, "workflow_path", "")
            lines.append(f"- `{workflow_path}`: issue #{issue_number} {action} {url}".rstrip())
        lines.append("")

    if not report.workflow_reports:
        lines.extend(
            [
                "No supported workflows were selected for analysis.",
                "",
                "_No action required._",
            ]
        )
        return "\n".join(lines)

    for workflow in report.workflow_reports:
        name = Path(workflow.workflow_path).name
        lines.append(
            f"### {name} - score `{workflow.cloud_ready_score}/100` - findings `{workflow.summary['finding_count']}`"
        )
        if not workflow.findings:
            lines.extend(["- No portability gaps detected.", ""])
            continue
        for finding in workflow.findings[:6]:
            lines.append(
                f"- [{finding.severity.upper()}] {finding.title} (`{finding.rule_id}`)"
            )
        if len(workflow.findings) > 6:
            lines.append(f"- ...and {len(workflow.findings) - 6} more findings")
        lines.append("")

    lines.extend(
        [
            "<details>",
            "<summary>Suggested next step</summary>",
            "",
            "Generate the full issue bundle and doctor plan from the uploaded artifacts if you want a patching handoff.",
            "",
            "</details>",
        ]
    )
    return "\n".join(lines)


def workflow_report_to_summary(report: WorkflowReport) -> str:
    counts = report.summary["severity_counts"]
    lines = [
        f"Workflow: {report.workflow_path}",
        f"Type: {report.workflow_type}",
        f"Cloud-ready score: {report.cloud_ready_score}/100",
        (
            "Findings: "
            f"{report.summary['finding_count']} "
            f"(critical={counts['critical']}, high={counts['high']}, "
            f"medium={counts['medium']}, low={counts['low']})"
        ),
    ]
    for index, finding in enumerate(report.findings, start=1):
        lines.append(
            f"{index}. [{finding.severity.upper()}] {finding.title} "
            f"on {finding.target}"
        )
    return "\n".join(lines)


def repository_report_to_summary(report: RepositoryReport) -> str:
    counts = report.summary["severity_counts"]
    lines = [
        f"Repository: {report.repo_path}",
        f"Workflows analyzed: {report.summary['workflow_count']}",
        f"Workflows with findings: {report.summary['workflows_with_findings']}",
        f"Average cloud-ready score: {report.summary['average_cloud_ready_score']}/100",
        (
            "Findings: "
            f"{report.summary['total_findings']} "
            f"(critical={counts['critical']}, high={counts['high']}, "
            f"medium={counts['medium']}, low={counts['low']})"
        ),
    ]
    for workflow in report.workflow_reports:
        lines.append(
            f"- {Path(workflow.workflow_path).name}: "
            f"{workflow.summary['finding_count']} findings, score {workflow.cloud_ready_score}/100"
        )
    return "\n".join(lines)


def workflow_report_to_issue_markdown(report: WorkflowReport) -> str:
    counts = report.summary["severity_counts"]
    lines = [
        f"# Workflow Clinic report: {Path(report.workflow_path).name}",
        "",
        "## Summary",
        "",
        f"- Workflow type: `{report.workflow_type}`",
        f"- Cloud-ready score: `{report.cloud_ready_score}/100`",
        f"- Findings: `{report.summary['finding_count']}`",
        (
            "- Severity breakdown: "
            f"`critical={counts['critical']}, high={counts['high']}, "
            f"medium={counts['medium']}, low={counts['low']}`"
        ),
        "",
        "## Findings",
        "",
    ]

    if not report.findings:
        lines.extend(
            [
                "No portability gaps were detected by the current rule set.",
                "",
            ]
        )
        return "\n".join(lines)

    for finding in report.findings:
        lines.extend(
            [
                f"### [{finding.severity.upper()}] {finding.title}",
                "",
                f"- Target: `{finding.target}`",
                f"- Category: `{finding.category}`",
                f"- Rule: `{finding.rule_id}`",
                f"- Confidence: `{finding.confidence:.2f}`",
                f"- Problem: {finding.description}",
                f"- Why it matters: {finding.rationale}",
                f"- Suggested fix: {finding.recommendation}",
                "",
            ]
        )
        if finding.evidence:
            lines.append("Evidence:")
            for item in finding.evidence:
                prefix = format_evidence_prefix(item.source, item.line)
                lines.append(f"- {prefix}: `{item.snippet}`")
            lines.append("")

    return "\n".join(lines)


def repository_report_to_issue_markdown(report: RepositoryReport) -> str:
    counts = report.summary["severity_counts"]
    lines = [
        f"# Workflow Clinic repository report: {Path(report.repo_path).name}",
        "",
        "## Summary",
        "",
        f"- Workflows analyzed: `{report.summary['workflow_count']}`",
        f"- Workflows with findings: `{report.summary['workflows_with_findings']}`",
        f"- Average cloud-ready score: `{report.summary['average_cloud_ready_score']}/100`",
        f"- Findings: `{report.summary['total_findings']}`",
        (
            "- Severity breakdown: "
            f"`critical={counts['critical']}, high={counts['high']}, "
            f"medium={counts['medium']}, low={counts['low']}`"
        ),
        "",
        "## Workflow Issues",
        "",
    ]

    for workflow in report.workflow_reports:
        lines.extend(
            [
                f"### {Path(workflow.workflow_path).name}",
                "",
                f"- Score: `{workflow.cloud_ready_score}/100`",
                f"- Findings: `{workflow.summary['finding_count']}`",
            ]
        )
        if not workflow.findings:
            lines.extend(["- Status: No portability gaps detected", ""])
            continue
        lines.append("")
        for finding in workflow.findings:
            lines.append(
                f"- [{finding.severity.upper()}] {finding.title} ({finding.rule_id})"
            )
        lines.append("")

    return "\n".join(lines)


def workflow_report_to_doctor_plan(report: WorkflowReport) -> str:
    lines = [
        f"# Workflow Doctor plan: {Path(report.workflow_path).name}",
        "",
        "This is a deterministic remediation plan generated from the structured gap report.",
        "It does not modify the workflow automatically.",
        "",
        "## Proposed changes",
        "",
    ]

    if not report.findings:
        lines.append("No changes proposed.")
        return "\n".join(lines)

    for index, finding in enumerate(report.findings, start=1):
        lines.extend(
            [
                f"### {index}. {finding.title}",
                "",
                f"- Edit target: `{finding.target}`",
                f"- Risk level: `{finding.severity}`",
                f"- Proposed action: {finding.recommendation}",
                f"- Guardrail: Confirm the change preserves local execution semantics before opening an automated PR.",
                "",
            ]
        )

    lines.extend(
        [
            "## Agent handoff",
            "",
            "Use the findings above as bounded tasks for an LLM fixer:",
            "",
            "1. Only edit the workflow file referenced by the report.",
            "2. Propose the smallest viable patch per finding.",
            "3. Reject patches that guess unavailable container images or cloud bucket names.",
            "4. Produce a diff and human-readable rationale before any repository automation step.",
        ]
    )
    return "\n".join(lines)


def repository_report_to_doctor_plan(report: RepositoryReport) -> str:
    lines = [
        f"# Workflow Doctor repository plan: {Path(report.repo_path).name}",
        "",
        "This plan prioritizes workflow fixes across the repository without modifying code automatically.",
        "",
        "## Proposed workflow tasks",
        "",
    ]

    actionable_reports = [item for item in report.workflow_reports if item.findings]
    if not actionable_reports:
        lines.append("No changes proposed.")
        return "\n".join(lines)

    for workflow in actionable_reports:
        lines.extend(
            [
                f"### {Path(workflow.workflow_path).name}",
                "",
                f"- Score: `{workflow.cloud_ready_score}/100`",
                f"- Findings: `{workflow.summary['finding_count']}`",
                f"- Suggested output: create or update one issue for `{Path(workflow.workflow_path).name}`",
                "",
            ]
        )
        for finding in workflow.findings:
            lines.append(f"- [{finding.severity}] {finding.recommendation}")
        lines.append("")

    lines.extend(
        [
            "## Agent handoff",
            "",
            "1. Triage the highest-severity workflows first.",
            "2. Generate one small patch series per workflow instead of one monolithic repository diff.",
            "3. Preserve repository-level config behavior such as `nextflow.config` defaults.",
            "4. Emit issue bodies and diffs before any automated repository action.",
        ]
    )
    return "\n".join(lines)


def format_evidence_prefix(source: str | None, line: int | None) -> str:
    parts: list[str] = []
    if source:
        parts.append(Path(source).name)
    if line:
        parts.append(f"line {line}")
    if not parts:
        return "context"
    return " ".join(parts)
