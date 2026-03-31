from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from workflow_clinic.llm import OpenAIChatClient
from workflow_clinic.models import RepositoryReport, WorkflowReport


@dataclass(slots=True)
class CriticReview:
    workflow_path: str
    executive_summary: str
    priority: str
    top_gaps: list[str]
    maintainer_questions: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class IssueDraft:
    workflow_path: str
    title: str
    body: str
    labels: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DoctorDraft:
    workflow_path: str
    summary: str
    patch_strategy: list[str]
    guardrails: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FixDraft:
    workflow_path: str
    workflow_type: str
    summary: str
    branch_name: str
    commit_message: str
    pr_title: str
    pr_body: str
    updated_content: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AgentTeamResult:
    repository_summary: str
    critic_reviews: list[CriticReview]
    issue_drafts: list[IssueDraft]
    doctor_drafts: list[DoctorDraft]
    fix_drafts: list[FixDraft]

    def to_dict(self) -> dict[str, Any]:
        return {
            "repository_summary": self.repository_summary,
            "critic_reviews": [item.to_dict() for item in self.critic_reviews],
            "issue_drafts": [item.to_dict() for item in self.issue_drafts],
            "doctor_drafts": [item.to_dict() for item in self.doctor_drafts],
            "fix_drafts": [item.to_dict() for item in self.fix_drafts],
        }


class WorkflowClinicAgentTeam:
    def __init__(self, client: OpenAIChatClient) -> None:
        self.client = client

    def review_repository(self, report: RepositoryReport) -> AgentTeamResult:
        critic_reviews = [self.run_critic_agent(workflow) for workflow in report.workflow_reports]
        issue_drafts = [
            self.run_issue_agent(workflow, critic_review)
            for workflow, critic_review in zip(report.workflow_reports, critic_reviews)
            if workflow.findings
        ]
        doctor_drafts = [
            self.run_doctor_agent(workflow, critic_review)
            for workflow, critic_review in zip(report.workflow_reports, critic_reviews)
            if workflow.findings
        ]
        fix_drafts = [
            self.run_fix_agent(workflow, critic_review)
            for workflow, critic_review in zip(report.workflow_reports, critic_reviews)
            if workflow.findings and workflow.workflow_type == "nextflow"
        ]
        repository_summary = self.run_repository_agent(report, critic_reviews)
        return AgentTeamResult(
            repository_summary=repository_summary,
            critic_reviews=critic_reviews,
            issue_drafts=issue_drafts,
            doctor_drafts=doctor_drafts,
            fix_drafts=fix_drafts,
        )

    def run_critic_agent(self, workflow_report: WorkflowReport) -> CriticReview:
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "executive_summary": {"type": "string"},
                "priority": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "critical"],
                },
                "top_gaps": {"type": "array", "items": {"type": "string"}},
                "maintainer_questions": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["executive_summary", "priority", "top_gaps", "maintainer_questions"],
        }
        result = self.client.generate_json(
            schema_name="workflow_critic_review",
            schema=schema,
            developer_prompt=(
                "You are Workflow Critic, an AI agent reviewing bioinformatics workflows for GA4GH-style "
                "cloud portability. Summarize deterministic findings clearly. Do not invent missing file paths, "
                "container images, or cloud buckets."
            ),
            user_prompt=build_workflow_report_prompt(workflow_report),
        )
        return CriticReview(
            workflow_path=workflow_report.workflow_path,
            executive_summary=result["executive_summary"],
            priority=result["priority"],
            top_gaps=result["top_gaps"],
            maintainer_questions=result["maintainer_questions"],
        )

    def run_issue_agent(
        self, workflow_report: WorkflowReport, critic_review: CriticReview
    ) -> IssueDraft:
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "title": {"type": "string"},
                "body": {"type": "string"},
                "labels": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "body", "labels"],
        }
        result = self.client.generate_json(
            schema_name="workflow_issue_draft",
            schema=schema,
            developer_prompt=(
                "You are Issue Agent. Draft a concise but actionable GitHub issue for workflow maintainers. "
                "Use only the supplied findings. Do not propose exact patches, container images, or bucket names "
                "unless they already appear in the report."
            ),
            user_prompt=build_issue_prompt(workflow_report, critic_review),
        )
        body = append_issue_marker(result["body"], workflow_report.workflow_path)
        return IssueDraft(
            workflow_path=workflow_report.workflow_path,
            title=result["title"],
            body=body,
            labels=result["labels"],
        )

    def run_doctor_agent(
        self, workflow_report: WorkflowReport, critic_review: CriticReview
    ) -> DoctorDraft:
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary": {"type": "string"},
                "patch_strategy": {"type": "array", "items": {"type": "string"}},
                "guardrails": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["summary", "patch_strategy", "guardrails"],
        }
        result = self.client.generate_json(
            schema_name="workflow_doctor_draft",
            schema=schema,
            developer_prompt=(
                "You are Workflow Doctor. Produce patch planning guidance for a workflow maintainer or AI fixer. "
                "Stay bounded to the supplied report. Do not invent unavailable infrastructure details."
            ),
            user_prompt=build_doctor_prompt(workflow_report, critic_review),
        )
        return DoctorDraft(
            workflow_path=workflow_report.workflow_path,
            summary=result["summary"],
            patch_strategy=result["patch_strategy"],
            guardrails=result["guardrails"],
        )

    def run_repository_agent(
        self, report: RepositoryReport, critic_reviews: list[CriticReview]
    ) -> str:
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "repository_summary": {"type": "string"},
            },
            "required": ["repository_summary"],
        }
        result = self.client.generate_json(
            schema_name="workflow_repository_summary",
            schema=schema,
            developer_prompt=(
                "You are the coordinator agent for Workflow Clinic. Summarize repository-wide portability risk "
                "using the deterministic report and critic reviews. Be concise and useful for a pull request comment."
            ),
            user_prompt=build_repository_prompt(report, critic_reviews),
        )
        return result["repository_summary"]

    def run_fix_agent(
        self, workflow_report: WorkflowReport, critic_review: CriticReview
    ) -> FixDraft:
        source_path = workflow_report.metadata.get("source_path")
        if not source_path:
            raise ValueError(f"Workflow report for {workflow_report.workflow_path} does not include source_path metadata.")
        original_content = Path(source_path).read_text(encoding="utf-8")
        schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary": {"type": "string"},
                "branch_name": {"type": "string"},
                "commit_message": {"type": "string"},
                "pr_title": {"type": "string"},
                "pr_body": {"type": "string"},
                "updated_content": {"type": "string"},
            },
            "required": [
                "summary",
                "branch_name",
                "commit_message",
                "pr_title",
                "pr_body",
                "updated_content",
            ],
        }
        result = self.client.generate_json(
            schema_name="workflow_doctor_fix_draft",
            schema=schema,
            developer_prompt=(
                "You are Workflow Doctor Fix Agent. Produce one bounded workflow fix for a bioinformatics workflow. "
                "Return the full updated workflow file content, a safe branch name suffix, and a pull request draft. "
                "Do not invent unavailable bucket names, credentials, or external infrastructure. "
                "Preserve existing workflow intent and local run semantics where possible."
            ),
            user_prompt=build_fix_prompt(workflow_report, critic_review, original_content),
        )
        return FixDraft(
            workflow_path=workflow_report.workflow_path,
            workflow_type=workflow_report.workflow_type,
            summary=result["summary"],
            branch_name=sanitize_branch_name(result["branch_name"], workflow_report.workflow_path),
            commit_message=result["commit_message"],
            pr_title=result["pr_title"],
            pr_body=result["pr_body"],
            updated_content=result["updated_content"],
        )


def append_issue_marker(body: str, workflow_path: str) -> str:
    marker = f"<!-- workflow-clinic-issue:{Path(workflow_path).as_posix()} -->"
    if marker in body:
        return body
    return f"{body.rstrip()}\n\n{marker}\n"


def build_workflow_report_prompt(workflow_report: WorkflowReport) -> str:
    return (
        "Structured workflow report:\n"
        f"{json.dumps(workflow_report.to_dict(), indent=2)}\n\n"
        "Summarize the cloudification gaps into a structured critic review."
    )


def build_issue_prompt(workflow_report: WorkflowReport, critic_review: CriticReview) -> str:
    return (
        "Workflow report:\n"
        f"{json.dumps(workflow_report.to_dict(), indent=2)}\n\n"
        "Critic review:\n"
        f"{json.dumps(critic_review.to_dict(), indent=2)}\n\n"
        "Draft one GitHub issue for this workflow."
    )


def build_doctor_prompt(workflow_report: WorkflowReport, critic_review: CriticReview) -> str:
    return (
        "Workflow report:\n"
        f"{json.dumps(workflow_report.to_dict(), indent=2)}\n\n"
        "Critic review:\n"
        f"{json.dumps(critic_review.to_dict(), indent=2)}\n\n"
        "Draft one structured remediation handoff for Workflow Doctor."
    )


def build_repository_prompt(
    report: RepositoryReport, critic_reviews: list[CriticReview]
) -> str:
    return (
        "Repository report:\n"
        f"{json.dumps(report.to_dict(), indent=2)}\n\n"
        "Critic reviews:\n"
        f"{json.dumps([item.to_dict() for item in critic_reviews], indent=2)}\n\n"
        "Summarize the repository-level triage outcome."
    )


def build_fix_prompt(
    workflow_report: WorkflowReport,
    critic_review: CriticReview,
    original_content: str,
) -> str:
    return (
        "Workflow report:\n"
        f"{json.dumps(workflow_report.to_dict(), indent=2)}\n\n"
        "Critic review:\n"
        f"{json.dumps(critic_review.to_dict(), indent=2)}\n\n"
        "Original workflow file:\n"
        f"{original_content}\n\n"
        "Produce one proposed fix for this workflow and return the entire updated file contents."
    )


def sanitize_branch_name(branch_name: str, workflow_path: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in branch_name).strip("-")
    if not cleaned:
        fallback = Path(workflow_path).stem.lower().replace("_", "-")
        cleaned = f"doctor-{fallback or 'workflow'}"
    return cleaned[:48]
