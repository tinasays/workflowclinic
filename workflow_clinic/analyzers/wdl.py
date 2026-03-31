from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from workflow_clinic.models import Evidence, GapFinding, WorkflowReport

TASK_HEADER_RE = re.compile(r"^\s*task\s+([A-Za-z_][\w]*)\s*\{")
INPUT_BLOCK_RE = re.compile(r"^\s*input\s*\{(.*?)(?=^\s*(command|runtime|output|meta|parameter_meta)\b|\})", re.MULTILINE | re.DOTALL)
OUTPUT_BLOCK_RE = re.compile(r"^\s*output\s*\{(.*?)(?=^\s*(command|runtime|input|meta|parameter_meta)\b|\})", re.MULTILINE | re.DOTALL)
RUNTIME_BLOCK_RE = re.compile(r"^\s*runtime\s*\{(.*?)(?=^\s*(command|input|output|meta|parameter_meta)\b|\})", re.MULTILINE | re.DOTALL)
DOCKER_RE = re.compile(r"^\s*(docker|container)\s*:\s*['\"]([^'\"]+)['\"]", re.MULTILINE)
CLOUD_URI_RE = re.compile(r"(s3|gs|az|abfs|https?)://", re.IGNORECASE)
LOCAL_PATH_LITERAL_RE = re.compile(r"['\"](\./|\.\./|/|[A-Za-z]:\\)([^'\"]*)['\"]")


@dataclass(slots=True)
class TaskBlock:
    name: str
    start_line: int
    body: str


def detect_wdl(path: Path) -> bool:
    if path.suffix.lower() == ".wdl":
        return True
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return False
    return bool(TASK_HEADER_RE.search(text)) and "workflow" in text


def analyze_wdl(path: Path, repo_root: Path | None = None) -> WorkflowReport:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    tasks = extract_tasks(lines)
    findings: list[GapFinding] = []

    for task in tasks:
        findings.extend(analyze_task(task))

    findings.extend(analyze_top_level(lines))

    workflow_path = normalize_workflow_path(path, repo_root=repo_root)
    metadata = {
        "task_count": len(tasks),
        "repo_relative_path": workflow_path if repo_root else None,
        "source_path": str(path.resolve()),
        "detected_features": {
            "has_cloud_uri": bool(CLOUD_URI_RE.search(text)),
            "has_container": bool(DOCKER_RE.search(text)),
        },
    }
    return WorkflowReport.create(
        workflow_type="wdl",
        workflow_path=workflow_path,
        findings=findings,
        metadata=metadata,
    )


def extract_tasks(lines: list[str]) -> list[TaskBlock]:
    tasks: list[TaskBlock] = []
    index = 0
    while index < len(lines):
        match = TASK_HEADER_RE.match(lines[index])
        if not match:
            index += 1
            continue

        name = match.group(1)
        start_line = index + 1
        depth = lines[index].count("{") - lines[index].count("}")
        body_lines = [lines[index]]
        index += 1

        while index < len(lines) and depth > 0:
            body_lines.append(lines[index])
            depth += lines[index].count("{") - lines[index].count("}")
            index += 1

        tasks.append(TaskBlock(name=name, start_line=start_line, body="\n".join(body_lines)))
    return tasks


def analyze_task(task: TaskBlock) -> list[GapFinding]:
    findings: list[GapFinding] = []
    runtime_match = RUNTIME_BLOCK_RE.search(task.body)

    if not runtime_match or not DOCKER_RE.search(runtime_match.group(1)):
        findings.append(
            GapFinding(
                rule_id="WDL001",
                severity="high",
                category="containerization",
                title="Task is missing a docker runtime",
                target=f"task:{task.name}",
                description=f"Task `{task.name}` does not declare `runtime {{ docker: ... }}`.",
                rationale="Portable WDL execution on cloud backends depends on explicit container images.",
                recommendation="Add a pinned docker image in the `runtime` block for this task.",
                confidence=0.98,
                evidence=[Evidence(line=task.start_line, snippet=f"task {task.name} {{")],
            )
        )

    if not INPUT_BLOCK_RE.search(task.body):
        findings.append(
            GapFinding(
                rule_id="WDL002",
                severity="medium",
                category="io-schema",
                title="Task is missing an explicit input block",
                target=f"task:{task.name}",
                description=f"Task `{task.name}` does not declare an `input` block.",
                rationale="Explicit task inputs improve interoperability with registries and execution services.",
                recommendation="Declare task inputs in an `input { ... }` block.",
                confidence=0.9,
                evidence=[Evidence(line=task.start_line, snippet=f"task {task.name} {{")],
            )
        )

    if not OUTPUT_BLOCK_RE.search(task.body):
        findings.append(
            GapFinding(
                rule_id="WDL003",
                severity="medium",
                category="io-schema",
                title="Task is missing an explicit output block",
                target=f"task:{task.name}",
                description=f"Task `{task.name}` does not declare an `output` block.",
                rationale="Explicit outputs are needed for structured downstream orchestration.",
                recommendation="Declare emitted outputs in an `output { ... }` block.",
                confidence=0.9,
                evidence=[Evidence(line=task.start_line, snippet=f"task {task.name} {{")],
            )
        )

    for line_offset, line in enumerate(task.body.splitlines(), start=0):
        match = LOCAL_PATH_LITERAL_RE.search(line)
        if match:
            findings.append(
                GapFinding(
                    rule_id="WDL004",
                    severity="medium",
                    category="storage",
                    title="Task uses a local-only filesystem path",
                    target=f"task:{task.name}",
                    description=f"Task `{task.name}` contains a local path literal `{match.group(1)}{match.group(2)}`.",
                    rationale="Local-only path assumptions reduce portability across cloud execution environments.",
                    recommendation="Move path configuration into workflow inputs or backend configuration and allow cloud-backed storage locations.",
                    confidence=0.84,
                    evidence=[Evidence(line=task.start_line + line_offset, snippet=line.strip())],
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
        if LOCAL_PATH_LITERAL_RE.search(line)
    ]
    if not evidences:
        return []

    return [
        GapFinding(
            rule_id="WDL005",
            severity="medium",
            category="storage",
            title="Workflow paths appear local-storage only",
            target="workflow",
            description="No cloud URI was detected and the workflow contains local-only path literals.",
            rationale="Cloud-ready WDL workflows should not assume only local filesystem storage.",
            recommendation="Parameterize data locations and document cloud-backed execution paths.",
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
