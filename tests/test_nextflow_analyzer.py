from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from workflow_clinic.agent_team import WorkflowClinicAgentTeam
from workflow_clinic.analyzers import analyze_repository, analyze_workflow
from workflow_clinic.analyzers.nextflow import analyze_nextflow, analyze_nextflow_repository
from workflow_clinic.github_api import GitHubIssueClient
from workflow_clinic.cli import load_report
from workflow_clinic.github_integration import build_github_bundle, select_changed_workflow_paths
from workflow_clinic.llm import OpenAIChatClient, normalize_openai_endpoint
from workflow_clinic.preview import render_bundle_preview
from workflow_clinic.reporting import (
    report_to_doctor_plan,
    report_to_github_comment,
    report_to_issue_markdown,
    report_to_json,
)

SAMPLES = ROOT / "samples" / "nextflow"


class NextflowAnalyzerTests(unittest.TestCase):
    def test_problematic_workflow_produces_expected_rules(self) -> None:
        report = analyze_nextflow(SAMPLES / "problematic_rnaseq.nf")
        rule_ids = {finding.rule_id for finding in report.findings}

        self.assertIn("NF001", rule_ids)
        self.assertIn("NF005", rule_ids)
        self.assertIn("NF006", rule_ids)
        self.assertGreaterEqual(report.summary["finding_count"], 5)

    def test_cloud_ready_sample_has_no_high_severity_findings(self) -> None:
        report = analyze_nextflow(SAMPLES / "cloud_ready_rnaseq.nf")
        high_or_worse = [
            finding for finding in report.findings if finding.severity in {"critical", "high"}
        ]

        self.assertEqual(high_or_worse, [])
        self.assertGreaterEqual(report.cloud_ready_score, 88)

    def test_markdown_renderers_include_expected_sections(self) -> None:
        report = analyze_nextflow(SAMPLES / "problematic_rnaseq.nf")
        issue_md = report_to_issue_markdown(report)
        doctor_md = report_to_doctor_plan(report)

        self.assertIn("# Workflow Clinic report", issue_md)
        self.assertIn("## Findings", issue_md)
        self.assertIn("# Workflow Doctor plan", doctor_md)
        self.assertIn("## Agent handoff", doctor_md)

    def test_publishdir_path_syntax_and_frompath_options_are_supported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            workflow_path = root / "main.nf"
            workflow_path.write_text(
                "\n".join(
                    [
                        "nextflow.enable.dsl=2",
                        "",
                        'params.reads = "./data/*.fastq.gz"',
                        'params.outdir = "s3://bucket/results"',
                        "",
                        "Channel",
                        "    .fromPath(params.reads, checkIfExists: true)",
                        "    .set { reads_ch }",
                        "",
                        "process FASTQC {",
                        '    container "biocontainers/fastqc:0.12.1--0"',
                        '    publishDir path: "${params.outdir}/fastqc", mode: "copy"',
                        "",
                        "    input:",
                        "    path reads",
                        "",
                        "    output:",
                        '    path "*.html"',
                        "",
                        "    script:",
                        '    """',
                        "    fastqc ${reads}",
                        '    """',
                        "}",
                    ]
                ),
                encoding="utf-8",
            )

            report = analyze_nextflow(workflow_path)
            rule_ids = {finding.rule_id for finding in report.findings}

            self.assertNotIn("NF004", rule_ids)
            self.assertNotIn("NF008", rule_ids)
            self.assertIn("NF006", rule_ids)

    def test_repository_analysis_uses_nextflow_config_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "nextflow.config").write_text(
                "\n".join(
                    [
                        'process.container = "biocontainers/fastqc:0.12.1--0"',
                        "docker.enabled = true",
                    ]
                ),
                encoding="utf-8",
            )
            workflow_path = root / "workflows" / "main.nf"
            workflow_path.parent.mkdir(parents=True, exist_ok=True)
            workflow_path.write_text(
                "\n".join(
                    [
                        "nextflow.enable.dsl=2",
                        "",
                        'params.reads = "s3://bucket/data/*.fastq.gz"',
                        'params.outdir = "s3://bucket/results"',
                        "",
                        "Channel",
                        "    .fromPath(params.reads)",
                        "    .set { reads_ch }",
                        "",
                        "process FASTQC {",
                        '    publishDir "${params.outdir}/fastqc"',
                        "",
                        "    input:",
                        "    path reads",
                        "",
                        "    output:",
                        '    path "*.html"',
                        "",
                        "    script:",
                        '    """',
                        "    fastqc ${reads}",
                        '    """',
                        "}",
                    ]
                ),
                encoding="utf-8",
            )

            report = analyze_nextflow_repository(root)

            self.assertEqual(report.summary["workflow_count"], 1)
            workflow_report = report.workflow_reports[0]
            rule_ids = {finding.rule_id for finding in workflow_report.findings}
            self.assertNotIn("NF001", rule_ids)
            self.assertEqual(workflow_report.metadata["config_features"]["global_container"], "biocontainers/fastqc:0.12.1--0")

    def test_repository_report_round_trip_loads(self) -> None:
        report = analyze_nextflow_repository(SAMPLES.parent)
        payload = json.loads(report_to_json(report))
        loaded_report = load_report(Path(self.write_json_payload(payload)))

        self.assertEqual(loaded_report.report_kind, "repository")
        self.assertEqual(loaded_report.summary["workflow_count"], report.summary["workflow_count"])

    def test_changed_workflow_selection_filters_non_nf_and_missing_paths(self) -> None:
        selected = select_changed_workflow_paths(
            SAMPLES.parent,
            [
                "nextflow/problematic_rnaseq.nf",
                "README.md",
                "nextflow/missing.nf",
                "nextflow/problematic_rnaseq.nf",
            ],
        )

        self.assertEqual(selected, ["nextflow/problematic_rnaseq.nf"])

    def test_changed_workflow_selection_supports_snakemake_and_wdl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "Snakefile").write_text("rule a:\n    shell:\n        'echo hi'\n", encoding="utf-8")
            (root / "demo.wdl").write_text(
                "version 1.0\n\ntask T {\n command <<<\n echo hi\n >>>\n}\n\nworkflow W { call T }\n",
                encoding="utf-8",
            )

            selected = select_changed_workflow_paths(
                root,
                ["Snakefile", "demo.wdl", "README.md"],
            )

            self.assertEqual(selected, ["Snakefile", "demo.wdl"])

    def test_github_bundle_and_comment_are_pr_friendly(self) -> None:
        bundle = build_github_bundle(
            SAMPLES.parent,
            changed_files=["nextflow/problematic_rnaseq.nf"],
        )

        self.assertEqual(bundle.changed_workflow_paths, ["nextflow/problematic_rnaseq.nf"])
        self.assertEqual(bundle.report.summary["workflow_count"], 1)
        self.assertIn("Changed workflows in this PR", bundle.comment_markdown)
        self.assertIn("Workflow Clinic", bundle.comment_markdown)
        self.assertIn("problematic_rnaseq.nf", bundle.comment_markdown)

    def test_repository_comment_handles_empty_selection(self) -> None:
        bundle = build_github_bundle(SAMPLES.parent, changed_files=["README.md"])
        comment = report_to_github_comment(bundle.report, bundle.changed_workflow_paths)

        self.assertEqual(bundle.report.summary["workflow_count"], 0)
        self.assertIn("No supported workflows were selected for analysis.", comment)

    def test_github_bundle_preview_renders_html_dashboard(self) -> None:
        bundle = build_github_bundle(
            SAMPLES.parent,
            changed_files=["nextflow/problematic_rnaseq.nf"],
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            bundle_dir = Path(tmp_dir)
            (bundle_dir / "report.json").write_text(bundle.report_json, encoding="utf-8")
            (bundle_dir / "summary.txt").write_text(bundle.summary, encoding="utf-8")
            (bundle_dir / "pr_comment.md").write_text(bundle.comment_markdown, encoding="utf-8")
            (bundle_dir / "issue_bundle.md").write_text(bundle.issue_markdown, encoding="utf-8")
            (bundle_dir / "doctor_plan.md").write_text(bundle.doctor_plan, encoding="utf-8")
            (bundle_dir / "changed_workflows.txt").write_text(
                "\n".join(bundle.changed_workflow_paths), encoding="utf-8"
            )
            (bundle_dir / "agent_outputs.json").write_text("{}", encoding="utf-8")

            html = render_bundle_preview(
                bundle_dir=bundle_dir,
                output_path=bundle_dir / "index.html",
                repository="demo/workflows",
            )

        self.assertIn("Workflow Clinic GitHub Addon Preview", html)
        self.assertIn("demo/workflows", html)
        self.assertIn("problematic_rnaseq.nf", html)
        self.assertIn("Pull Request Comment", html)

    def test_config_change_expands_to_repository_analysis(self) -> None:
        bundle = build_github_bundle(SAMPLES.parent, changed_files=["nextflow.config"])

        self.assertEqual(bundle.report.summary["workflow_count"], 2)

    def test_empty_changed_file_list_expands_to_full_repository_analysis(self) -> None:
        bundle = build_github_bundle(SAMPLES.parent, changed_files=[])

        self.assertEqual(bundle.report.summary["workflow_count"], 2)

    def test_agent_team_generates_structured_issue_and_doctor_outputs(self) -> None:
        responses = [
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "executive_summary": "FASTQC is blocked by missing container and output publishing.",
                                    "priority": "high",
                                    "top_gaps": ["Missing container", "Missing publishDir"],
                                    "maintainer_questions": ["What runtime image should FASTQC use?"],
                                }
                            )
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "title": "Cloudify problematic_rnaseq.nf",
                                    "body": "Please fix containerization and storage portability.",
                                    "labels": ["workflow-clinic", "cloud"],
                                }
                            )
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "Patch the workflow in small deterministic steps.",
                                    "patch_strategy": ["Add containers", "Parameterize outputs"],
                                    "guardrails": ["Do not invent buckets"],
                                }
                            )
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "Apply a minimal fix to containerize the workflow.",
                                    "branch_name": "doctor-problematic-rnaseq",
                                    "commit_message": "Add containerization scaffolding to problematic_rnaseq.nf",
                                    "pr_title": "Workflow Doctor: cloudify problematic_rnaseq.nf",
                                    "pr_body": "This PR proposes a bounded fix generated from the Workflow Clinic gap report.",
                                    "updated_content": (SAMPLES / "problematic_rnaseq.nf").read_text(encoding="utf-8") + "\n// fix draft\n",
                                }
                            )
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "repository_summary": "The PR introduces one high-priority workflow portability risk."
                                }
                            )
                        }
                    }
                ]
            },
        ]

        def fake_transport(_: dict[str, object]) -> dict[str, object]:
            return responses.pop(0)

        client = OpenAIChatClient(api_key="test", transport=fake_transport)
        team = WorkflowClinicAgentTeam(client)
        bundle = build_github_bundle(
            SAMPLES.parent,
            changed_files=["nextflow/problematic_rnaseq.nf"],
            agent_mode="required",
            agent_team=team,
        )

        self.assertIsNotNone(bundle.agent_team_result)
        self.assertEqual(len(bundle.agent_team_result.issue_drafts), 1)
        self.assertEqual(len(bundle.agent_team_result.fix_drafts), 1)
        self.assertEqual(bundle.agent_team_result.issue_drafts[0].title, "Cloudify problematic_rnaseq.nf")
        self.assertIn("Agent Summary", bundle.comment_markdown)
        self.assertIn("Do not invent buckets", bundle.doctor_plan)
        self.assertEqual(
            bundle.agent_team_result.fix_drafts[0].workflow_path,
            "nextflow/problematic_rnaseq.nf",
        )

    def test_github_issue_client_syncs_existing_and_new_issues(self) -> None:
        calls: list[tuple[str, str, dict[str, object] | None]] = []

        def fake_transport(method: str, path: str, payload: dict[str, object] | None) -> object:
            calls.append((method, path, payload))
            if method == "GET":
                return [
                    {
                        "number": 7,
                        "html_url": "https://example.test/issues/7",
                        "body": "Body\n\n<!-- workflow-clinic-issue:samples/nextflow/problematic_rnaseq.nf -->",
                    }
                ]
            if method == "PATCH":
                return {"number": 7, "html_url": "https://example.test/issues/7"}
            if method == "POST":
                return {"number": 8, "html_url": "https://example.test/issues/8"}
            raise AssertionError("Unexpected request")

        client = GitHubIssueClient(
            token="token",
            repository="owner/repo",
            transport=fake_transport,
        )

        from workflow_clinic.agent_team import IssueDraft

        results = client.sync_issue_drafts(
            [
                IssueDraft(
                    workflow_path="samples/nextflow/problematic_rnaseq.nf",
                    title="Update issue",
                    body="Updated body\n\n<!-- workflow-clinic-issue:samples/nextflow/problematic_rnaseq.nf -->",
                    labels=["workflow-clinic"],
                ),
                IssueDraft(
                    workflow_path="samples/nextflow/cloud_ready_rnaseq.nf",
                    title="New issue",
                    body="New body\n\n<!-- workflow-clinic-issue:samples/nextflow/cloud_ready_rnaseq.nf -->",
                    labels=["workflow-clinic"],
                ),
            ]
        )

        self.assertEqual([item.action for item in results], ["updated", "created"])
        self.assertEqual(calls[0][0], "GET")
        self.assertEqual(calls[1][0], "PATCH")
        self.assertEqual(calls[2][0], "POST")

    def test_github_issue_client_syncs_fix_pull_requests(self) -> None:
        calls: list[tuple[str, str, dict[str, object] | None]] = []

        def fake_transport(method: str, path: str, payload: dict[str, object] | None) -> object:
            calls.append((method, path, payload))
            if method == "GET" and path == "/repos/owner/repo":
                return {"default_branch": "main"}
            if method == "GET" and path == "/repos/owner/repo/git/ref/heads/workflow-clinic/doctor-problematic":
                raise RuntimeError("missing")
            if method == "GET" and path == "/repos/owner/repo/git/ref/heads/main":
                return {"object": {"sha": "base-sha"}}
            if method == "POST" and path == "/repos/owner/repo/git/refs":
                return {"ref": "refs/heads/workflow-clinic/doctor-problematic"}
            if method == "GET" and path == "/repos/owner/repo/contents/nextflow/problematic_rnaseq.nf?ref=main":
                return {
                    "sha": "file-sha",
                    "content": "cHJvY2VzcyBGT08ge30K",
                }
            if method == "PUT" and path == "/repos/owner/repo/contents/nextflow/problematic_rnaseq.nf":
                return {"content": {"path": "nextflow/problematic_rnaseq.nf"}}
            if method == "GET" and path.startswith("/repos/owner/repo/pulls?"):
                return []
            if method == "POST" and path == "/repos/owner/repo/pulls":
                return {"number": 12, "html_url": "https://example.test/pulls/12"}
            raise AssertionError(f"Unexpected request: {method} {path}")

        client = GitHubIssueClient(token="token", repository="owner/repo", transport=fake_transport)

        from workflow_clinic.agent_team import FixDraft

        results = client.sync_fix_drafts(
            [
                FixDraft(
                    workflow_path="nextflow/problematic_rnaseq.nf",
                    workflow_type="nextflow",
                    summary="Fix summary",
                    branch_name="doctor-problematic",
                    commit_message="Update workflow",
                    pr_title="Workflow Doctor fix",
                    pr_body="Generated PR body",
                    updated_content="process FOO {}\n# updated\n",
                )
            ]
        )

        self.assertEqual(results[0].action, "created")
        self.assertEqual(results[0].pull_number, 12)
        self.assertEqual(results[0].branch, "workflow-clinic/doctor-problematic")

    def test_repository_supports_additional_workflow_types(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "Snakefile").write_text(
                "\n".join(
                    [
                        "rule align:",
                        "    input:",
                        '        "./reads.fastq.gz"',
                        "    output:",
                        '        "./results.bam"',
                        '    shell: "bwa mem ref.fa {input} > {output}"',
                    ]
                ),
                encoding="utf-8",
            )
            (root / "mini.wdl").write_text(
                "\n".join(
                    [
                        "version 1.0",
                        "",
                        "task Align {",
                        "  command <<<",
                        "    echo hi",
                        "  >>>",
                        "}",
                        "",
                        "workflow Demo {",
                        "  call Align",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )

            repository_report = analyze_repository(root)
            workflow_types = {item.workflow_type for item in repository_report.workflow_reports}

            self.assertEqual(workflow_types, {"snakemake", "wdl"})
            self.assertEqual(repository_report.summary["workflow_count"], 2)

    def test_analyze_workflow_detects_snakemake_and_wdl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            snakefile = root / "Snakefile"
            snakefile.write_text("rule test:\n    shell:\n        'echo hi'\n", encoding="utf-8")
            wdlfile = root / "demo.wdl"
            wdlfile.write_text(
                "version 1.0\n\ntask T {\n command <<<\n echo hi\n >>>\n}\n\nworkflow W { call T }\n",
                encoding="utf-8",
            )

            self.assertEqual(analyze_workflow(snakefile).workflow_type, "snakemake")
            self.assertEqual(analyze_workflow(wdlfile).workflow_type, "wdl")

    def test_openai_endpoint_normalization_supports_openai_compatible_hosts(self) -> None:
        self.assertEqual(
            normalize_openai_endpoint("https://api.openai.com/v1"),
            "https://api.openai.com/v1/chat/completions",
        )
        self.assertEqual(
            normalize_openai_endpoint("https://new.lemonapi.site/v1"),
            "https://new.lemonapi.site/v1/chat/completions",
        )
        self.assertEqual(
            normalize_openai_endpoint("https://example.test"),
            "https://example.test/v1/chat/completions",
        )
        self.assertEqual(
            normalize_openai_endpoint("https://example.test/v1/chat/completions"),
            "https://example.test/v1/chat/completions",
        )

    def write_json_payload(self, payload: dict[str, object]) -> str:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        with tmp:
            json.dump(payload, tmp)
        return tmp.name


if __name__ == "__main__":
    unittest.main()
