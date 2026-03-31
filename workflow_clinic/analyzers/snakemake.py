from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from workflow_clinic.models import Evidence, GapFinding, WorkflowReport

RULE_HEADER_RE = re.compile(r"^\s*rule\s+([A-Za-z_][\w-]*)\s*:")
CLOUD_URI_RE = re.compile(r"(s3|gs|az|abfs|https?)://", re.IGNORECASE)
LOCAL_PATH_RE = re.compile(r"['\"](\./|\.\./|/|[A-Za-z]:\\)([^'\"]*)['\"]")
CONTAINER_RE = re.compile(r"^\s*(container|singularity)\s*:\s*['\"]([^'\"]+)['\"]", re.MULTILINE)
INPUT_RE = re.compile(r"^\s*input\s*:\s*(.*?)(?=^\s*(output|params|shell|script|run|wrapper|container|singularity|rule)\s*:|\Z)", re.MULTILINE | re.DOTALL)
OUTPUT_RE = re.compile(r"^\s*output\s*:\s*(.*?)(?=^\s*(input|params|shell|script|run|wrapper|container|singularity|rule)\s*:|\Z)", re.MULTILINE | re.DOTALL)


@dataclass(slots=True)
class RuleBlock:
    name: str
    start_line: int
    body: str


def detect_snakemake(path: Path) -> bool:
    if path.suffix.lower() == ".smk" or path.name == "Snakefile":
        return True
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return False
    return bool(RULE_HEADER_RE.search(text))


def analyze_snakemake(path: Path, repo_root: Path | None = None) -> WorkflowReport:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    rules = extract_rules(lines)
    findings: list[GapFinding] = []

    for rule in rules:
        findings.extend(analyze_rule(rule))

    findings.extend(analyze_top_level(lines))

    workflow_path = normalize_workflow_path(path, repo_root=repo_root)
    metadata = {
        "rule_count": len(rules),
        "repo_relative_path": workflow_path if repo_root else None,
        "source_path": str(path.resolve()),
        "detected_features": {
            "has_cloud_uri": bool(CLOUD_URI_RE.search(text)),
            "has_container": bool(CONTAINER_RE.search(text)),
        },
    }
    return WorkflowReport.create(
        workflow_type="snakemake",
        workflow_path=workflow_path,
        findings=findings,
        metadata=metadata,
    )


def extract_rules(lines: list[str]) -> list[RuleBlock]:
    rules: list[RuleBlock] = []
    current_name: str | None = None
    current_start = 0
    current_lines: list[str] = []

    for index, line in enumerate(lines, start=1):
        match = RULE_HEADER_RE.match(line)
        if match:
            if current_name is not None:
                rules.append(RuleBlock(name=current_name, start_line=current_start, body="\n".join(current_lines)))
            current_name = match.group(1)
            current_start = index
            current_lines = [line]
            continue
        if current_name is not None:
            current_lines.append(line)

    if current_name is not None:
        rules.append(RuleBlock(name=current_name, start_line=current_start, body="\n".join(current_lines)))

    return rules


def analyze_rule(rule: RuleBlock) -> list[GapFinding]:
    findings: list[GapFinding] = []

    if not CONTAINER_RE.search(rule.body):
        findings.append(
            GapFinding(
                rule_id="SMK001",
                severity="high",
                category="containerization",
                title="Rule is not containerized",
                target=f"rule:{rule.name}",
                description=f"Rule `{rule.name}` does not declare `container:` or `singularity:`.",
                rationale="Portable execution across shared or cloud environments depends on explicit runtime images.",
                recommendation="Add a pinned `container:` or `singularity:` directive to this rule.",
                confidence=0.97,
                evidence=[Evidence(line=rule.start_line, snippet=f"rule {rule.name}:")],
            )
        )

    if not INPUT_RE.search(rule.body):
        findings.append(
            GapFinding(
                rule_id="SMK002",
                severity="medium",
                category="io-schema",
                title="Rule is missing an explicit input section",
                target=f"rule:{rule.name}",
                description=f"Rule `{rule.name}` does not expose an `input:` section.",
                rationale="Explicit inputs make the workflow interface machine-readable and easier to port into registry and execution tooling.",
                recommendation="Declare expected inputs in an `input:` section.",
                confidence=0.9,
                evidence=[Evidence(line=rule.start_line, snippet=f"rule {rule.name}:")],
            )
        )

    if not OUTPUT_RE.search(rule.body):
        findings.append(
            GapFinding(
                rule_id="SMK003",
                severity="medium",
                category="io-schema",
                title="Rule is missing an explicit output section",
                target=f"rule:{rule.name}",
                description=f"Rule `{rule.name}` does not expose an `output:` section.",
                rationale="Explicit outputs are needed for structured orchestration and portability review.",
                recommendation="Declare emitted files or values in an `output:` section.",
                confidence=0.9,
                evidence=[Evidence(line=rule.start_line, snippet=f"rule {rule.name}:")],
            )
        )

    for line_offset, line in enumerate(rule.body.splitlines(), start=0):
        match = LOCAL_PATH_RE.search(line)
        if match:
            findings.append(
                GapFinding(
                    rule_id="SMK004",
                    severity="medium",
                    category="storage",
                    title="Rule uses a local-only filesystem path",
                    target=f"rule:{rule.name}",
                    description=f"Rule `{rule.name}` references a local path `{match.group(1)}{match.group(2)}`.",
                    rationale="Hard-coded local paths reduce portability to cloud or shared execution backends.",
                    recommendation="Parameterize the path and allow cloud-backed URIs or externally provided storage locations.",
                    confidence=0.84,
                    evidence=[Evidence(line=rule.start_line + line_offset, snippet=line.strip())],
                )
            )
            break

    return findings


def analyze_top_level(lines: list[str]) -> list[GapFinding]:
    if any(CLOUD_URI_RE.search(line) for line in lines):
        return []

    evidences = [
        Evidence(line=index, snippet=line.strip())
        for index, line in enumerate(lines, start=1)
        if LOCAL_PATH_RE.search(line)
    ]
    if not evidences:
        return []

    return [
        GapFinding(
            rule_id="SMK005",
            severity="medium",
            category="storage",
            title="Workflow paths appear local-storage only",
            target="workflow",
            description="No cloud-backed URI was detected and the workflow contains local-only path literals.",
            rationale="Cloud-ready workflows should not assume local POSIX paths as the only storage option.",
            recommendation="Move storage locations behind config or parameters and document cloud-compatible usage.",
            confidence=0.82,
            evidence=evidences[:3],
        )
    ]


def normalize_workflow_path(path: Path, repo_root: Path | None) -> str:
    resolved = path.resolve()
    if repo_root is not None:
        try:
            return resolved.relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            pass
    return str(path)
