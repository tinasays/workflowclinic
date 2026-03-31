from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(slots=True)
class Evidence:
    line: int | None
    snippet: str
    source: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class GapFinding:
    rule_id: str
    severity: str
    category: str
    title: str
    target: str
    description: str
    rationale: str
    recommendation: str
    confidence: float
    evidence: list[Evidence] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["evidence"] = [item.to_dict() for item in self.evidence]
        return payload


@dataclass(slots=True)
class WorkflowReport:
    report_kind: str
    workflow_type: str
    workflow_path: str
    analyzed_at: str
    cloud_ready_score: int
    summary: dict[str, Any]
    findings: list[GapFinding]
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        workflow_type: str,
        workflow_path: str,
        findings: list[GapFinding],
        metadata: dict[str, Any] | None = None,
    ) -> "WorkflowReport":
        summary = build_summary(findings)
        return cls(
            report_kind="workflow",
            workflow_type=workflow_type,
            workflow_path=workflow_path,
            analyzed_at=datetime.now(timezone.utc).isoformat(),
            cloud_ready_score=summary["cloud_ready_score"],
            summary=summary,
            findings=findings,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_kind": self.report_kind,
            "workflow_type": self.workflow_type,
            "workflow_path": self.workflow_path,
            "analyzed_at": self.analyzed_at,
            "cloud_ready_score": self.cloud_ready_score,
            "summary": self.summary,
            "findings": [finding.to_dict() for finding in self.findings],
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class RepositoryReport:
    report_kind: str
    repo_path: str
    analyzed_at: str
    summary: dict[str, Any]
    workflow_reports: list[WorkflowReport]
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        repo_path: str,
        workflow_reports: list[WorkflowReport],
        metadata: dict[str, Any] | None = None,
    ) -> "RepositoryReport":
        return cls(
            report_kind="repository",
            repo_path=repo_path,
            analyzed_at=datetime.now(timezone.utc).isoformat(),
            summary=build_repository_summary(workflow_reports),
            workflow_reports=workflow_reports,
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_kind": self.report_kind,
            "repo_path": self.repo_path,
            "analyzed_at": self.analyzed_at,
            "summary": self.summary,
            "workflow_reports": [report.to_dict() for report in self.workflow_reports],
            "metadata": self.metadata,
        }


def build_summary(findings: list[GapFinding]) -> dict[str, Any]:
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    weights = {"critical": 35, "high": 25, "medium": 12, "low": 5}

    for finding in findings:
        counts[finding.severity] = counts.get(finding.severity, 0) + 1

    penalty = sum(weights.get(finding.severity, 0) for finding in findings)
    score = max(0, 100 - penalty)

    return {
        "finding_count": len(findings),
        "severity_counts": counts,
        "cloud_ready_score": score,
    }


def build_repository_summary(workflow_reports: list[WorkflowReport]) -> dict[str, Any]:
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    total_score = 0
    workflows_with_findings = 0

    for report in workflow_reports:
        total_score += report.cloud_ready_score
        if report.findings:
            workflows_with_findings += 1
        for severity, count in report.summary["severity_counts"].items():
            counts[severity] = counts.get(severity, 0) + count

    workflow_count = len(workflow_reports)
    average_score = round(total_score / workflow_count) if workflow_count else 0

    return {
        "workflow_count": workflow_count,
        "workflows_with_findings": workflows_with_findings,
        "total_findings": sum(report.summary["finding_count"] for report in workflow_reports),
        "severity_counts": counts,
        "average_cloud_ready_score": average_score,
    }
