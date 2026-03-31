Workflow Clinic

Workflow Clinic is a repository-native Python CLI and GitHub automation prototype** for the GA4GH Workflow Clinic idea. It reviews scientific workflow files for cloud-readiness gaps, turns deterministic findings into structured reports, and can optionally use an AI agent team to prepare GitHub issues, maintainer-facing remediation plans, and fix pull-request drafts.

This repository is designed to show a realistic GSoC MVP shape:

- a Python CLI that can analyze local workflow files or repositories
- deterministic analyzers for Nextflow, Snakemake, and WDL
- structured workflow and repository reports with cloud-readiness scoring
- a repository-native GitHub bundle for PR comments, issues, and doctor handoff artifacts
- optional AI agents for Critic, Issue Agent, Workflow Doctor, and bounded fix drafting
- a GitHub Action that runs on pull requests
- a lightweight local HTML preview for the generated GitHub bundle

---

1. What problem this project solves

Public scientific workflows are often discoverable, but not truly portable. A workflow may run for its original author and still be difficult to reuse elsewhere because it has one or more of these issues:

- no containerization
- hard-coded local file paths
- incomplete or implicit inputs and outputs
- output publication that only assumes local storage
- weak portability across repositories, runners, or cloud environments

Workflow Clinic focuses on this gap. The project does not try to reinterpret the biology itself. Instead, it asks a narrower engineering question:

> How close is this workflow to being portable, shareable, and cloud-ready, and what should a maintainer change first?**

---

2. Current scope

### Implemented now

- deterministic analysis of Nextflow, Snakemake, and WDL workflow files
- JSON, summary, and Markdown reporting
- repository-level aggregation and scoring
- GitHub bundle generation for repository workflows
- optional AI-generated:
  - workflow critic reviews
  - GitHub issue drafts
  - Workflow Doctor handoff plans
  - fix drafts for Nextflow workflows
- GitHub issue synchronization
- GitHub pull request synchronization for available fix drafts
- GitHub Actions automation
- local HTML preview of the generated GitHub bundle
- test suite for the core components

Important limitations

This is still an MVP / prototype. In particular:

- deterministic checks are richer for Nextflow than for the other workflow types
- automatic fix drafting currently targets Nextflow only
- the project focuses on repository-native review and remediation artifacts, not a standalone web product
- this prototype does not claim complete GA4GH standards coverage yet

---

3. How the system works

The end-to-end flow is:

```text
workflow file(s)
    -> deterministic analyzer(s)
    -> structured report objects
    -> reporting layer
    -> optional AI agent team
    -> GitHub bundle artifacts
    -> issue / PR sync into a repository
```

In practice, that means:

1. Workflow Clinic detects supported workflow files.
2. It runs deterministic rules to identify portability gaps.
3. It creates a structured `WorkflowReport` or `RepositoryReport`.
4. It renders summaries, issue Markdown, and doctor plans.
5. If AI mode is enabled and credentials are available, an agent team turns the same report into:
   - a reviewer-style summary
   - issue drafts
   - doctor handoff drafts
   - bounded fix drafts for supported workflow types
6. The GitHub integration layer packages everything into a bundle that can be previewed locally or synced to GitHub.

---

4. Architecture

4.1 High-level architecture

```text
CLI
 ├─ analyze / analyze-repo
 ├─ github-bundle
 ├─ preview-github-bundle
 ├─ sync-github-issues
 └─ sync-github-prs

Deterministic analysis layer
 ├─ Nextflow analyzer
 ├─ Snakemake analyzer
 └─ WDL analyzer

Data model layer
 ├─ Evidence
 ├─ GapFinding
 ├─ WorkflowReport
 └─ RepositoryReport

Rendering layer
 ├─ summary output
 ├─ JSON output
 ├─ issue Markdown
 └─ doctor plan Markdown

Optional AI agent layer
 ├─ Workflow Critic
 ├─ Issue Agent
 ├─ Workflow Doctor
 └─ Fix Agent

GitHub integration layer
 ├─ GitHub bundle builder
 ├─ issue sync
 ├─ PR sync
 └─ local HTML preview
```

4.2 What each core module does

`workflow_clinic/cli.py`
Command-line entry point. This is the main interface for local use, GitHub bundle generation, bundle preview, and GitHub synchronization.

`workflow_clinic/analyzers/`
Deterministic inspection logic for supported workflow types.

- `nextflow.py`: strongest rule coverage in the current MVP
- `snakemake.py`: supported workflow identification and basic structured reporting
- `wdl.py`: supported workflow identification and basic structured reporting

 `workflow_clinic/models.py`
Defines the canonical structured data objects used throughout the repository.

- `Evidence`
- `GapFinding`
- `WorkflowReport`
- `RepositoryReport`

These objects make the output consistent across deterministic rendering, agent prompts, and GitHub packaging.

 `workflow_clinic/reporting.py`
Converts structured reports into the user-facing forms used by the CLI and GitHub workflows:

- JSON reports
- text summaries
- issue Markdown
- doctor plan Markdown
- GitHub comment content

 `workflow_clinic/agent_team.py`
Contains the optional AI agent layer. The current agent roles are:

- Workflow Critic: turns deterministic findings into a concise workflow review
- Issue Agent: drafts actionable GitHub issues for maintainers
- Workflow Doctor: prepares a remediation handoff plan
- Fix Agent: drafts a bounded patch and PR materials for Nextflow workflows

 `workflow_clinic/llm.py`
Minimal OpenAI-compatible JSON-generation client. It uses structured JSON output where possible and falls back to strict JSON parsing when needed.

 `workflow_clinic/github_integration.py`
Packages deterministic output and optional agent output into a single GitHub-oriented artifact bundle.

 `workflow_clinic/github_api.py`
Pushes issue drafts and fix drafts into a live GitHub repository.

 `workflow_clinic/preview.py`
Renders the generated GitHub bundle into a local `index.html` file so the repository-native output can be demoed before pushing to GitHub.

---

 5. Repository layout

```text
workflowclinic/
├─ .github/
│  └─ workflows/
│     └─ workflow-clinic.yml
├─ samples/
│  └─ nextflow/
│     ├─ cloud_ready_rnaseq.nf
│     └─ problematic_rnaseq.nf
├─ scripts/
│  ├─ configure_claude_provider.cmd
│  ├─ configure_claude_provider.ps1
│  ├─ package_submission.cmd
│  ├─ package_submission.ps1
│  ├─ run_workflow_clinic.cmd
│  └─ run_workflow_clinic.ps1
├─ tests/
├─ workflow_clinic/
│  ├─ analyzers/
│  ├─ agent_team.py
│  ├─ cli.py
│  ├─ github_api.py
│  ├─ github_integration.py
│  ├─ llm.py
│  ├─ models.py
│  ├─ preview.py
│  └─ reporting.py
├─ GA4GH Projects for GSoC 2026.docx
├─ pyproject.toml
└─ README.md
```

---

6. Supported workflow types

 Nextflow
Current MVP rule coverage is strongest here. The analyzer can flag portability-oriented issues such as:

- missing `container` directives or missing repository-level `process.container`
- local-only path assumptions such as `./results` or `/data/*.fastq.gz`
- missing explicit `input:` blocks
- missing explicit `output:` blocks
- missing publication or output publication that only points to local storage
- common `fromPath(...)`-based input handling and `nextflow.config` defaults for `params.*`

Snakemake
Supported for workflow detection and report generation in the current MVP.

WDL
Supported for workflow detection and report generation in the current MVP.

---

7. Installation

 Requirements

- Python 3.10+
- no third-party Python runtime dependency is required for deterministic mode
- an OpenAI-compatible API key is required only if you want to enable the agent team

Install locally

From the repository root:

```bash
python -m pip install .
```

You can then use either:

```bash
workflow-clinic --help
```

or:

```bash
python -m workflow_clinic --help
```

---

8. Quick start

8.1 Analyze one workflow

```bash
python -m workflow_clinic analyze samples/nextflow/problematic_rnaseq.nf --format summary
```

Useful output formats:

- `json`
- `summary`
- `markdown`

Example with file output:

```bash
python -m workflow_clinic analyze samples/nextflow/problematic_rnaseq.nf --format json --output artifacts/report.json
```

8.2 Analyze a repository

```bash
python -m workflow_clinic analyze-repo samples --format summary
```

 8.3 Render deterministic issue and doctor artifacts

```bash
python -m workflow_clinic analyze samples/nextflow/problematic_rnaseq.nf --output artifacts/report.json
python -m workflow_clinic render-issue artifacts/report.json --output artifacts/issue.md
python -m workflow_clinic doctor-plan artifacts/report.json --output artifacts/doctor_plan.md
```

---

9. AI agent mode

The agent layer is optional. If no API key is configured:

- deterministic analysis still works
- report rendering still works
- GitHub bundle generation still works in deterministic mode

If AI mode is enabled, Workflow Clinic can create richer repository-native artifacts.

Required environment variable

- `OPENAI_API_KEY`

Optional environment variables

- `OPENAI_MODEL` (default: `gpt-4o-mini`)
- `OPENAI_BASE_URL`
- `OPENAI_TIMEOUT_SECONDS` (default: `180`)

Example: standard OpenAI-compatible setup

```powershell
$env:OPENAI_API_KEY="your-key"
$env:OPENAI_MODEL="gpt-4o-mini"
$env:OPENAI_TIMEOUT_SECONDS="180"
```

Example: custom OpenAI-compatible endpoint

```powershell
$env:OPENAI_API_KEY="your-provider-key"
$env:OPENAI_BASE_URL="your-url"
$env:OPENAI_MODEL="your-model"
$env:OPENAI_TIMEOUT_SECONDS=""
```

Windows helper scripts

This repository includes helper scripts for a Windows-based local demo flow:

```powershell
.\scripts\configure_claude_provider.cmd -Persist
```

and then:

```powershell
.\scripts\run_workflow_clinic.cmd analyze .\samples\nextflow\problematic_rnaseq.nf --format summary
```

---

10. GitHub bundle workflow

The `github-bundle` command is the main repository-native packaging step.

Generate a GitHub bundle

```bash
python -m workflow_clinic github-bundle . --output-dir artifacts/github --agent-mode required
```

Agent mode options

- `auto`: use the agent team if credentials are available
- `required`: fail if the agent team cannot be created
- `off`: deterministic bundle only

Generated bundle contents

The bundle contains the files used by the GitHub automation flow:

- `report.json`
- `summary.txt`
- `pr_comment.md`
- `issue_bundle.md`
- `doctor_plan.md`
- `changed_workflows.txt`
- `agent_outputs.json` (when agent mode is enabled)

Preview the bundle locally

```bash
python -m workflow_clinic preview-github-bundle artifacts/github --repository owner/repo
```

This writes:

```text
artifacts/github/index.html
```

The preview is useful when you want to demonstrate the repository-native UX before posting to a live GitHub repository.

---

11. Syncing to GitHub

Environment variables

To sync issues or PRs to GitHub you need:

- `GITHUB_TOKEN`
- `GITHUB_REPOSITORY`

Create or update issues from a bundle

```bash
python -m workflow_clinic sync-github-issues artifacts/github --repository owner/repo
```

Create or update pull requests from a bundle

```bash
python -m workflow_clinic sync-github-prs artifacts/github --repository owner/repo
```

Current behavior

- issue synchronization requires agent-generated issue drafts
- PR synchronization requires agent-generated fix drafts
- concrete fix drafting is currently implemented for **Nextflow** workflows

---

12. GitHub Actions integration

The repository includes:

```text
.github/workflows/workflow-clinic.yml
```

This workflow currently does the following:

1. checks out the repository
2. installs the package
3. detects changed workflow files in the PR
4. runs `github-bundle`
5. syncs repository issues on pull requests
6. syncs Workflow Doctor PRs on manual dispatch
7. publishes a job summary
8. uploads the generated artifacts
9. posts or updates a bot PR comment

The action triggers on:

- `pull_request` when supported workflow files or `nextflow.config` change
- `workflow_dispatch`

---

13. Example local demo flow

A simple deterministic-only demo:

```bash
python -m workflow_clinic analyze samples/nextflow/problematic_rnaseq.nf --format summary
```

A full AI-backed demo:

```bash
python -m workflow_clinic github-bundle . --output-dir artifacts/github --agent-mode required
python -m workflow_clinic preview-github-bundle artifacts/github --repository demo/workflowclinic
```

A live repository demo:

```bash
python -m workflow_clinic sync-github-issues artifacts/github --repository owner/repo
python -m workflow_clinic sync-github-prs artifacts/github --repository owner/repo
```

---

14. Testing

Run the test suite from the repository root:

```bash
pytest
```

The merged submission package was validated with the included tests after integration.

---

---

15. Requirement mapping to the GSoC brief

This repository demonstrates the following brief-aligned pieces:

- Python CLI tool: implemented in `workflow_clinic/cli.py`
- **AI agent integration**: optional OpenAI-compatible agent team in `agent_team.py` and `llm.py`
- **Structured gap reports**: implemented through `models.py`, `reporting.py`, and analyzer output
- **Gap report issues in workflow repositories**: implemented through `github_integration.py` and `github_api.py`
- Additional workflow types: support included for Nextflow, Snakemake, and WDL
- Workflow Doctor direction: remediation plans and bounded fix drafts included, with current concrete fix drafting focused on Nextflow

---

17. Known gaps and next steps

The most important next steps for this prototype are:

1. expand deterministic checks for Snakemake and WDL
2. extend bounded fix drafting beyond Nextflow
3. add more end-to-end examples against real public workflow repositories
4. broaden standards-aware rule coverage
5. improve issue / PR deduplication and maintainer controls

---

18. Submission packaging

The project root that should be treated as the final submission is:

```text
workflowclinic/
```

To rebuild a clean submission archive from the repository root on Windows:

```powershell
.\scripts\package_submission.cmd
```

This creates:

```text
workflowclinic_submission.zip
```

The packaging script keeps a single clean top-level project folder and removes cache artifacts.

---

19. Author

Yiwei Wang

