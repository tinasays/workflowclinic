from __future__ import annotations

from pathlib import Path

from workflow_clinic.analyzers.nextflow import analyze_nextflow, detect_nextflow
from workflow_clinic.analyzers.snakemake import analyze_snakemake, detect_snakemake
from workflow_clinic.analyzers.wdl import analyze_wdl, detect_wdl
from workflow_clinic.models import RepositoryReport, WorkflowReport


def detect_workflow_type(path: Path) -> str | None:
    if detect_nextflow(path):
        return "nextflow"
    if detect_snakemake(path):
        return "snakemake"
    if detect_wdl(path):
        return "wdl"
    return None


def analyze_workflow(path: Path, repo_root: Path | None = None) -> WorkflowReport:
    workflow_type = detect_workflow_type(path)
    if workflow_type == "nextflow":
        return analyze_nextflow(path, repo_root=repo_root)
    if workflow_type == "snakemake":
        return analyze_snakemake(path, repo_root=repo_root)
    if workflow_type == "wdl":
        return analyze_wdl(path, repo_root=repo_root)
    raise ValueError(f"Unsupported workflow type for file: {path}")


def analyze_repository(root: Path, workflow_paths: list[Path] | None = None) -> RepositoryReport:
    if workflow_paths is None:
        workflow_paths = sorted(
            path
            for path in root.rglob("*")
            if path.is_file()
            and not is_ignored_repository_path(path.relative_to(root))
            and detect_workflow_type(path) is not None
        )
    else:
        workflow_paths = sorted(path.resolve() for path in workflow_paths)

    reports = [analyze_workflow(path, repo_root=root) for path in workflow_paths]
    metadata = {
        "workflow_paths": [
            str(path.relative_to(root).as_posix()) if path.is_absolute() else path.as_posix()
            for path in workflow_paths
        ],
        "workflow_types": sorted({report.workflow_type for report in reports}),
    }
    return RepositoryReport.create(repo_path=str(root), workflow_reports=reports, metadata=metadata)


def is_ignored_repository_path(path: Path) -> bool:
    ignored_roots = {".git", ".nextflow", ".pytest_cache", "__pycache__", "work"}
    return any(part in ignored_roots for part in path.parts)


__all__ = [
    "analyze_nextflow",
    "analyze_repository",
    "analyze_snakemake",
    "analyze_wdl",
    "analyze_workflow",
    "detect_nextflow",
    "detect_snakemake",
    "detect_wdl",
    "detect_workflow_type",
]
