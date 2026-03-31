from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from workflow_clinic.models import Evidence, GapFinding, RepositoryReport, WorkflowReport

PROCESS_HEADER_RE = re.compile(r"^\s*process\s+([A-Za-z_][\w-]*)\s*\{")
PARAM_ASSIGN_RE = re.compile(r"^\s*params\.(\w+)\s*=\s*['\"]([^'\"]+)['\"]")
PUBLISH_DIR_RE = re.compile(r"publishDir\s+(?:path\s*:\s*)?['\"]([^'\"]+)['\"]")
CONTAINER_RE = re.compile(r"^\s*container\s+['\"]([^'\"]+)['\"]", re.MULTILINE)
INPUT_BLOCK_RE = re.compile(
    r"^\s*input:\s*(.*?)(?=^\s*(output:|when:|script:|shell:|exec:|stub:|\}))",
    re.MULTILINE | re.DOTALL,
)
OUTPUT_BLOCK_RE = re.compile(
    r"^\s*output:\s*(.*?)(?=^\s*(input:|when:|script:|shell:|exec:|stub:|\}))",
    re.MULTILINE | re.DOTALL,
)
FROM_PATH_LITERAL_RE = re.compile(
    r"fromPath\s*\(\s*['\"]([^'\"]+)['\"](?:\s*,.*?)?\)", re.IGNORECASE
)
FROM_PATH_PARAM_RE = re.compile(
    r"fromPath\s*\(\s*params\.(\w+)(?:\s*,.*?)?\)", re.IGNORECASE
)
CLOUD_URI_RE = re.compile(r"^(s3|gs|az|abfs|https?)://", re.IGNORECASE)
LOCAL_PATH_RE = re.compile(r"^(\./|\.\./|/|[A-Za-z]:\\)")
PARAM_REF_RE = re.compile(r"params\.(\w+)")
CONFIG_BLOCK_RE = re.compile(r"(?ms)^\s*(docker|podman|singularity|apptainer)\s*\{(.*?)^\s*\}")
CONFIG_ENGINE_ENABLED_RE = re.compile(r"^\s*enabled\s*=\s*true\b", re.MULTILINE)
CONFIG_INLINE_ENGINE_RE = re.compile(
    r"\b(docker|podman|singularity|apptainer)\.enabled\s*=\s*true\b"
)
CONFIG_CONTAINER_RE = re.compile(
    r"\bprocess(?:\.[A-Za-z_][\w-]*)*\.container\s*=\s*['\"]([^'\"]+)['\"]"
)
CONFIG_PROCESS_BLOCK_CONTAINER_RE = re.compile(
    r"(?ms)^\s*process\s*\{.*?^\s*container\s*=\s*['\"]([^'\"]+)['\"].*?^\s*\}"
)


@dataclass(slots=True)
class ProcessBlock:
    name: str
    start_line: int
    body: str


@dataclass(slots=True)
class AnalysisContext:
    param_defaults: dict[str, str]
    config_files: list[Path]
    global_container: str | None
    container_engine_enabled: bool


def detect_nextflow(path: Path) -> bool:
    if path.suffix.lower() == ".nf":
        return True
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return False
    return "nextflow.enable.dsl" in text or bool(PROCESS_HEADER_RE.search(text))


def analyze_nextflow(path: Path, repo_root: Path | None = None) -> WorkflowReport:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    findings: list[GapFinding] = []
    context = build_analysis_context(path, lines, repo_root=repo_root)
    processes = extract_processes(lines)
    workflow_path = normalize_workflow_path(path, repo_root=repo_root)

    for process in processes:
        findings.extend(analyze_process(process, context))

    findings.extend(analyze_top_level(lines, processes, context))

    metadata = {
        "process_count": len(processes),
        "repo_relative_path": workflow_path if repo_root else None,
        "source_path": str(path.resolve()),
        "config_files": [str(item) for item in context.config_files],
        "config_features": {
            "global_container": context.global_container,
            "container_engine_enabled": context.container_engine_enabled,
        },
        "detected_features": {
            "has_cloud_uri": bool(CLOUD_URI_RE.search(text)),
            "has_publish_dir": bool(PUBLISH_DIR_RE.search(text)),
        },
    }
    return WorkflowReport.create(
        workflow_type="nextflow",
        workflow_path=workflow_path,
        findings=findings,
        metadata=metadata,
    )


def analyze_nextflow_repository(
    root: Path, workflow_paths: list[Path] | None = None
) -> RepositoryReport:
    if workflow_paths is None:
        workflow_paths = sorted(
            path
            for path in root.rglob("*.nf")
            if path.is_file() and not is_ignored_path(path.relative_to(root))
        )
    else:
        workflow_paths = sorted(path.resolve() for path in workflow_paths)
    workflow_reports = [analyze_nextflow(path, repo_root=root) for path in workflow_paths]
    metadata = {"workflow_paths": [str(path) for path in workflow_paths]}
    return RepositoryReport.create(
        repo_path=str(root),
        workflow_reports=workflow_reports,
        metadata=metadata,
    )


def build_analysis_context(
    workflow_path: Path,
    workflow_lines: list[str],
    repo_root: Path | None = None,
) -> AnalysisContext:
    config_files = find_context_files(workflow_path, repo_root=repo_root)
    config_defaults: dict[str, str] = {}
    global_container: str | None = None
    container_engine_enabled = False

    for config_path in config_files:
        config_text = config_path.read_text(encoding="utf-8")
        config_defaults.update(extract_param_defaults(config_text.splitlines()))
        if not global_container:
            global_container = extract_config_container(config_text)
        if not container_engine_enabled:
            container_engine_enabled = has_enabled_container_engine(config_text)

    workflow_defaults = extract_param_defaults(workflow_lines)
    config_defaults.update(workflow_defaults)

    return AnalysisContext(
        param_defaults=config_defaults,
        config_files=config_files,
        global_container=global_container,
        container_engine_enabled=container_engine_enabled,
    )


def find_context_files(workflow_path: Path, repo_root: Path | None = None) -> list[Path]:
    files: list[Path] = []
    stop_at = repo_root.resolve() if repo_root else None
    current = workflow_path.parent.resolve()

    while True:
        config_path = current / "nextflow.config"
        if config_path.exists():
            files.append(config_path)
        if stop_at and current == stop_at:
            break
        if current.parent == current:
            break
        current = current.parent

    files.reverse()
    return files


def extract_param_defaults(lines: list[str]) -> dict[str, str]:
    defaults: dict[str, str] = {}
    for line in lines:
        param_match = PARAM_ASSIGN_RE.match(line)
        if param_match:
            defaults[param_match.group(1)] = param_match.group(2)
    return defaults


def extract_processes(lines: list[str]) -> list[ProcessBlock]:
    processes: list[ProcessBlock] = []
    index = 0
    while index < len(lines):
        match = PROCESS_HEADER_RE.match(lines[index])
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

        processes.append(
            ProcessBlock(name=name, start_line=start_line, body="\n".join(body_lines))
        )
    return processes


def analyze_process(process: ProcessBlock, context: AnalysisContext) -> list[GapFinding]:
    findings: list[GapFinding] = []

    if not CONTAINER_RE.search(process.body) and not context.global_container:
        findings.append(
            GapFinding(
                rule_id="NF001",
                severity="high",
                category="containerization",
                title="Process is not containerized",
                target=f"process:{process.name}",
                description=(
                    f"Process `{process.name}` does not declare a container image and no global container was found in config."
                ),
                rationale=(
                    "Cloud execution depends on portable runtime environments. "
                    "Uncontainerized steps are harder to schedule reproducibly across platforms."
                ),
                recommendation=(
                    "Add a `container` directive with a pinned image reference for this process, "
                    "or define a global `process.container` in `nextflow.config`."
                ),
                confidence=0.98,
                evidence=[
                    Evidence(
                        line=process.start_line,
                        snippet=f"process {process.name} {{",
                    )
                ],
            )
        )

    if not INPUT_BLOCK_RE.search(process.body):
        findings.append(
            GapFinding(
                rule_id="NF002",
                severity="medium",
                category="io-schema",
                title="Process is missing an explicit input block",
                target=f"process:{process.name}",
                description=(
                    f"Process `{process.name}` does not expose an `input:` block."
                ),
                rationale=(
                    "Explicit input declarations improve portability and make workflow interfaces easier to map into WES-style execution inputs."
                ),
                recommendation=(
                    "Declare the expected files or values in an `input:` block instead of relying on implicit context."
                ),
                confidence=0.92,
                evidence=[
                    Evidence(
                        line=process.start_line,
                        snippet=f"process {process.name} {{",
                    )
                ],
            )
        )

    output_match = OUTPUT_BLOCK_RE.search(process.body)
    if not output_match:
        findings.append(
            GapFinding(
                rule_id="NF003",
                severity="medium",
                category="io-schema",
                title="Process is missing an explicit output block",
                target=f"process:{process.name}",
                description=(
                    f"Process `{process.name}` does not expose an `output:` block."
                ),
                rationale=(
                    "Structured output declarations are needed for downstream orchestration and repository-level metadata generation."
                ),
                recommendation=(
                    "Add an `output:` block with the emitted files or values."
                ),
                confidence=0.92,
                evidence=[
                    Evidence(
                        line=process.start_line,
                        snippet=f"process {process.name} {{",
                    )
                ],
            )
        )

    publish_match = PUBLISH_DIR_RE.search(process.body)
    if not publish_match and output_match:
        findings.append(
            GapFinding(
                rule_id="NF004",
                severity="low",
                category="storage",
                title="Process outputs are not explicitly published",
                target=f"process:{process.name}",
                description=(
                    f"Process `{process.name}` defines outputs but no `publishDir` target."
                ),
                rationale=(
                    "Cloud-oriented workflows usually need explicit output publication to stable storage."
                ),
                recommendation=(
                    "Add `publishDir` and prefer a configurable cloud-backed location such as `params.outdir`."
                ),
                confidence=0.85,
                evidence=[
                    Evidence(
                        line=process.start_line,
                        snippet=f"process {process.name} {{",
                    )
                ],
            )
        )
    elif publish_match and classify_storage_value(
        publish_match.group(1), context.param_defaults
    ) == "local":
        findings.append(
            GapFinding(
                rule_id="NF005",
                severity="medium",
                category="storage",
                title="Process publishes outputs to a local-only path",
                target=f"process:{process.name}",
                description=(
                    f"Process `{process.name}` publishes outputs to `{publish_match.group(1)}`."
                ),
                rationale=(
                    "Local output directories reduce portability and make the workflow harder to run on object storage-backed compute."
                ),
                recommendation=(
                    "Parameterize `publishDir` and allow cloud URIs such as `s3://bucket/results`."
                ),
                confidence=0.9,
                evidence=[
                    Evidence(
                        line=find_line(process.body, "publishDir", process.start_line),
                        snippet=publish_match.group(0).strip(),
                    )
                ],
            )
        )

    return findings


def analyze_top_level(
    lines: list[str],
    processes: list[ProcessBlock],
    context: AnalysisContext,
) -> list[GapFinding]:
    findings: list[GapFinding] = []
    local_params: list[Evidence] = []
    cloud_params = 0

    for line_number, line in enumerate(lines, start=1):
        param_match = PARAM_ASSIGN_RE.match(line)
        if param_match:
            path_value = param_match.group(2)
            storage_class = classify_storage_value(path_value, context.param_defaults)
            if storage_class in {"cloud", "cloud-capable"}:
                cloud_params += 1
            elif storage_class == "local":
                local_params.append(Evidence(line=line_number, snippet=line.strip()))

        from_path_match = FROM_PATH_LITERAL_RE.search(line)
        if from_path_match and classify_storage_value(
            from_path_match.group(1), context.param_defaults
        ) == "local":
            findings.append(
                GapFinding(
                    rule_id="NF006",
                    severity="medium",
                    category="storage",
                    title="Workflow reads inputs from a local-only glob",
                    target="workflow",
                    description=(
                        f"The workflow uses `fromPath('{from_path_match.group(1)}')`."
                    ),
                    rationale=(
                        "Hard-coded local globs limit execution on cloud storage-backed platforms."
                    ),
                    recommendation=(
                        "Move the input location behind a parameter and support cloud URIs or platform-mounted object storage."
                    ),
                    confidence=0.95,
                    evidence=[
                        Evidence(line=line_number, snippet=line.strip()),
                    ],
                )
            )

        from_path_param_match = FROM_PATH_PARAM_RE.search(line)
        if from_path_param_match:
            param_name = from_path_param_match.group(1)
            param_value = context.param_defaults.get(param_name)
            if param_value and classify_storage_value(param_value, context.param_defaults) == "local":
                findings.append(
                    GapFinding(
                        rule_id="NF006",
                        severity="medium",
                        category="storage",
                        title="Workflow reads inputs from a local-only glob",
                        target="workflow",
                        description=(
                            f"The workflow uses `fromPath(params.{param_name})` and the default value is `{param_value}`."
                        ),
                        rationale=(
                            "Hard-coded local globs limit execution on cloud storage-backed platforms."
                        ),
                        recommendation=(
                            "Move the input location behind a parameter and support cloud URIs or platform-mounted object storage."
                        ),
                        confidence=0.95,
                        evidence=[
                            Evidence(line=line_number, snippet=line.strip()),
                        ],
                    )
                )

    for name, value in context.param_defaults.items():
        storage_class = classify_storage_value(value, context.param_defaults)
        if storage_class in {"cloud", "cloud-capable"}:
            cloud_params += 1

    if local_params and cloud_params == 0:
        findings.append(
            GapFinding(
                rule_id="NF007",
                severity="medium",
                category="storage",
                title="Workflow parameters appear local-storage only",
                target="workflow",
                description=(
                    "Default workflow parameters use local filesystem paths and no cloud-backed URI was detected."
                ),
                rationale=(
                    "Cloud-ready workflows should avoid assuming POSIX-local data locations."
                ),
                recommendation=(
                    "Parameterize inputs and outputs so they can resolve to cloud URIs or platform-provided storage mounts."
                ),
                confidence=0.88,
                evidence=local_params[:3],
            )
        )

    if processes and all(not PUBLISH_DIR_RE.search(process.body) for process in processes):
        findings.append(
            GapFinding(
                rule_id="NF008",
                severity="low",
                category="storage",
                title="Workflow lacks explicit output publishing",
                target="workflow",
                description=(
                    "No `publishDir` directive was detected in any process."
                ),
                rationale=(
                    "Publishing outputs to a configurable destination improves portability and repository-level discoverability."
                ),
                recommendation=(
                    "Add `publishDir` directives or an equivalent mechanism tied to a configurable output location."
                ),
                confidence=0.84,
                evidence=[],
            )
        )

    return findings


def extract_config_container(config_text: str) -> str | None:
    match = CONFIG_CONTAINER_RE.search(config_text)
    if match:
        return match.group(1)
    block_match = CONFIG_PROCESS_BLOCK_CONTAINER_RE.search(config_text)
    if block_match:
        return block_match.group(1)
    return None


def has_enabled_container_engine(config_text: str) -> bool:
    if CONFIG_INLINE_ENGINE_RE.search(config_text):
        return True
    for match in CONFIG_BLOCK_RE.finditer(config_text):
        if CONFIG_ENGINE_ENABLED_RE.search(match.group(2)):
            return True
    return False


def is_cloud_path(value: str) -> bool:
    return bool(CLOUD_URI_RE.match(value))


def is_local_path(value: str) -> bool:
    if is_cloud_path(value):
        return False
    if "${" in value or "params." in value:
        return False
    return bool(LOCAL_PATH_RE.match(value)) or "/" in value or "\\" in value


def classify_storage_value(value: str, param_defaults: dict[str, str]) -> str:
    if is_cloud_path(value):
        return "cloud"

    param_refs = PARAM_REF_RE.findall(value)
    if param_refs:
        ref_classes = [
            classify_storage_value(param_defaults[name], param_defaults)
            for name in param_refs
            if name in param_defaults
        ]
        if any(item in {"cloud", "cloud-capable"} for item in ref_classes):
            return "cloud-capable"
        if ref_classes and all(item == "local" for item in ref_classes):
            return "local"
        return "unknown"

    if is_local_path(value):
        return "local"
    return "unknown"


def find_line(body: str, token: str, start_line: int) -> int | None:
    for offset, line in enumerate(body.splitlines(), start=0):
        if token in line:
            return start_line + offset
    return None


def is_ignored_path(path: Path) -> bool:
    ignored_roots = {".git", ".nextflow", ".pytest_cache", "__pycache__", "work"}
    return any(part in ignored_roots for part in path.parts)


def normalize_workflow_path(path: Path, repo_root: Path | None) -> str:
    resolved = path.resolve()
    if repo_root is not None:
        try:
            return resolved.relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            pass
    return str(path)
