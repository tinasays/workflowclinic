from __future__ import annotations

import json
import os
from html import escape
from pathlib import Path
from typing import Any


def render_bundle_preview(
    bundle_dir: Path,
    output_path: Path | None = None,
    repository: str | None = None,
) -> str:
    bundle_dir = bundle_dir.resolve()
    report = json.loads((bundle_dir / "report.json").read_text(encoding="utf-8"))
    summary = report.get("summary", {})
    workflows = report.get("workflow_reports", [])
    repo_label = repository or report.get("repo_path", bundle_dir.name)
    agent_payload = load_agent_payload(bundle_dir / "agent_outputs.json")

    output_path = output_path or (bundle_dir / "index.html")
    artifact_links = render_artifact_links(bundle_dir, output_path)
    workflow_rows = "\n".join(render_workflow_row(item) for item in workflows)
    if not workflow_rows:
        workflow_rows = (
            "<tr><td colspan='5' class='empty'>No supported workflows were selected for this run.</td></tr>"
        )

    issue_count = len(agent_payload.get("issue_drafts", []))
    doctor_count = len(agent_payload.get("doctor_drafts", []))
    fix_count = len(agent_payload.get("fix_drafts", []))
    agent_enabled = "Yes" if agent_payload else "No"

    cards = [
        ("Repository", str(repo_label)),
        ("Workflows", str(summary.get("workflow_count", 0))),
        ("Findings", str(summary.get("total_findings", 0))),
        ("Average Score", f"{summary.get('average_cloud_ready_score', 0)}/100"),
        ("Agent Enabled", agent_enabled),
        ("Issue Drafts", str(issue_count)),
        ("Doctor Drafts", str(doctor_count)),
        ("Fix Drafts", str(fix_count)),
    ]
    card_html = "\n".join(
        f"<div class='card'><div class='card-label'>{escape(label)}</div><div class='card-value'>{escape(value)}</div></div>"
        for label, value in cards
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Workflow Clinic GitHub Addon Preview</title>
  <style>
    :root {{
      --bg: #f3efe7;
      --panel: #fffdf8;
      --ink: #10231b;
      --muted: #587062;
      --line: #d7d0c5;
      --accent: #0f766e;
      --accent-soft: #d6f0eb;
      --warn: #92400e;
      --warn-soft: #fff3c4;
      --shadow: 0 18px 45px rgba(16, 35, 27, 0.08);
      --mono: "Cascadia Code", "SFMono-Regular", Consolas, monospace;
      --sans: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: var(--sans);
      color: var(--ink);
      background:
        radial-gradient(circle at top right, rgba(15, 118, 110, 0.12), transparent 28%),
        linear-gradient(180deg, #f7f1e4 0%, var(--bg) 100%);
    }}
    .shell {{
      max-width: 1240px;
      margin: 0 auto;
      padding: 40px 24px 64px;
    }}
    .hero {{
      background: linear-gradient(140deg, #12372b 0%, #1d4d3d 58%, #245b65 100%);
      color: #f6f8f2;
      border-radius: 28px;
      padding: 28px 30px;
      box-shadow: var(--shadow);
    }}
    .eyebrow {{
      font-size: 12px;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      opacity: 0.72;
      margin-bottom: 10px;
    }}
    h1 {{
      margin: 0 0 12px;
      font-size: clamp(28px, 4vw, 46px);
      line-height: 1.05;
    }}
    .hero p {{
      margin: 0;
      max-width: 860px;
      line-height: 1.55;
      color: rgba(246, 248, 242, 0.92);
    }}
    .layout {{
      display: grid;
      grid-template-columns: 1.15fr 0.85fr;
      gap: 22px;
      margin-top: 22px;
    }}
    .panel {{
      background: var(--panel);
      border: 1px solid rgba(16, 35, 27, 0.08);
      border-radius: 22px;
      box-shadow: var(--shadow);
      padding: 22px;
    }}
    .cards {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
      margin-top: 22px;
    }}
    .card {{
      background: linear-gradient(180deg, #fffef9 0%, #f8f5ec 100%);
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 16px;
      min-height: 98px;
    }}
    .card-label {{
      font-size: 12px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 10px;
    }}
    .card-value {{
      font-size: 28px;
      font-weight: 700;
      line-height: 1.1;
    }}
    h2 {{
      margin: 0 0 12px;
      font-size: 20px;
    }}
    h3 {{
      margin: 0 0 10px;
      font-size: 16px;
    }}
    .muted {{
      color: var(--muted);
      line-height: 1.5;
    }}
    .chips {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 14px;
    }}
    .chip {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 10px 12px;
      border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
      font-size: 13px;
      font-weight: 600;
    }}
    .chip.warn {{
      background: var(--warn-soft);
      color: var(--warn);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin-top: 8px;
    }}
    th, td {{
      text-align: left;
      padding: 12px 10px;
      border-bottom: 1px solid #ece5d8;
      vertical-align: top;
    }}
    th {{
      color: var(--muted);
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }}
    td code, .artifact-list code {{
      font-family: var(--mono);
      font-size: 12px;
    }}
    .empty {{
      color: var(--muted);
      font-style: italic;
    }}
    .artifact-list {{
      display: grid;
      gap: 10px;
      margin-top: 12px;
    }}
    .artifact-list a {{
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
    }}
    .artifact-list a:hover {{
      text-decoration: underline;
    }}
    .surface-list {{
      margin: 0;
      padding-left: 18px;
      line-height: 1.7;
    }}
    .surface-list strong {{
      color: var(--ink);
    }}
    .preview-block {{
      border: 1px solid #eadfca;
      background: linear-gradient(180deg, #fffefb 0%, #f7f2e8 100%);
      border-radius: 18px;
      overflow: hidden;
      margin-top: 14px;
    }}
    .preview-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 12px 16px;
      border-bottom: 1px solid #eadfca;
      font-size: 13px;
      color: var(--muted);
      background: rgba(255,255,255,0.78);
    }}
    pre {{
      margin: 0;
      padding: 18px;
      white-space: pre-wrap;
      word-break: break-word;
      font-family: var(--mono);
      font-size: 12px;
      line-height: 1.6;
      color: #163126;
      max-height: 520px;
      overflow: auto;
    }}
    @media (max-width: 980px) {{
      .layout {{ grid-template-columns: 1fr; }}
      .cards {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    }}
    @media (max-width: 640px) {{
      .shell {{ padding: 20px 14px 36px; }}
      .hero {{ padding: 22px 18px; border-radius: 22px; }}
      .panel {{ padding: 16px; border-radius: 18px; }}
      .cards {{ grid-template-columns: 1fr 1fr; gap: 10px; }}
      .card {{ padding: 14px; min-height: 88px; }}
      .card-value {{ font-size: 22px; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero">
      <div class="eyebrow">Repository-native Workflow Clinic</div>
      <h1>Workflow Clinic GitHub Addon Preview</h1>
      <p>This local page previews the same surfaces users see in GitHub: an Actions summary, a PR comment, repository issue drafts, and Workflow Doctor handoff or PR proposals. The actual production interface is GitHub itself, not a separate standalone app.</p>
    </section>

    <section class="cards">
      {card_html}
    </section>

    <section class="layout">
      <div class="panel">
        <h2>GitHub Native UX</h2>
        <p class="muted">In real usage, maintainers usually do not run a standalone UI. They see Workflow Clinic through their existing repository workflow.</p>
        <ul class="surface-list">
          <li><strong>Actions tab:</strong> run logs, uploaded artifacts, and the job summary.</li>
          <li><strong>Pull request thread:</strong> the PR bot comment with score, findings, and next steps.</li>
          <li><strong>Issues tab:</strong> issue drafts created or updated for affected workflows.</li>
          <li><strong>Pull requests:</strong> Workflow Doctor fix PRs for supported workflow types.</li>
        </ul>
        <div class="chips">
          <span class="chip">Repository: {escape(str(repo_label))}</span>
          <span class="chip">Changed workflows: {escape(str(count_changed_workflows(bundle_dir)))}</span>
          <span class="chip warn">LLM agent active: {escape(agent_enabled)}</span>
        </div>
      </div>

      <div class="panel">
        <h2>Artifacts</h2>
        <p class="muted">These are the files produced by <code>github-bundle</code>. They are uploaded by the GitHub Action and can also be inspected locally.</p>
        <div class="artifact-list">
          {artifact_links}
        </div>
      </div>
    </section>

    <section class="panel" style="margin-top: 22px;">
      <h2>Workflow Status</h2>
      <p class="muted">This table is the repository-level critic view. In a PR, the same information is summarized into the comment and job summary.</p>
      <table>
        <thead>
          <tr>
            <th>Workflow</th>
            <th>Type</th>
            <th>Score</th>
            <th>Findings</th>
            <th>Highest Severity</th>
          </tr>
        </thead>
        <tbody>
          {workflow_rows}
        </tbody>
      </table>
    </section>

    <section class="layout" style="margin-top: 22px;">
      <div class="panel">
        <h2>Pull Request Comment</h2>
        <p class="muted">This is the PR bot surface that developers see directly in the review thread.</p>
        {render_text_panel("PR comment preview", (bundle_dir / "pr_comment.md").read_text(encoding="utf-8"))}
      </div>

      <div class="panel">
        <h2>Workflow Doctor</h2>
        <p class="muted">This is the maintainer handoff. When fix drafts are available, they can be turned into repository pull requests.</p>
        {render_text_panel("Doctor plan preview", (bundle_dir / "doctor_plan.md").read_text(encoding="utf-8"))}
      </div>
    </section>

    <section class="layout" style="margin-top: 22px;">
      <div class="panel">
        <h2>Issue Draft Bundle</h2>
        <p class="muted">These drafts become GitHub issues when <code>sync-github-issues</code> runs with a token.</p>
        {render_text_panel("Issue bundle preview", (bundle_dir / "issue_bundle.md").read_text(encoding="utf-8"))}
      </div>

      <div class="panel">
        <h2>Actions Summary</h2>
        <p class="muted">This mirrors the short repository summary shown in the GitHub job summary.</p>
        {render_text_panel("Summary preview", (bundle_dir / "summary.txt").read_text(encoding="utf-8"))}
      </div>
    </section>
  </div>
</body>
</html>
"""


def load_agent_payload(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    payload = json.loads(raw)
    return payload if isinstance(payload, dict) else {}


def count_changed_workflows(bundle_dir: Path) -> int:
    path = bundle_dir / "changed_workflows.txt"
    if not path.exists():
        return 0
    return len([line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()])


def render_workflow_row(workflow: dict[str, Any]) -> str:
    findings = workflow.get("findings", [])
    return (
        "<tr>"
        f"<td><code>{escape(str(workflow.get('workflow_path', '')))}</code></td>"
        f"<td>{escape(str(workflow.get('workflow_type', '')))}</td>"
        f"<td>{escape(str(workflow.get('cloud_ready_score', 0)))}/100</td>"
        f"<td>{escape(str(workflow.get('summary', {}).get('finding_count', 0)))}</td>"
        f"<td>{escape(highest_severity(findings))}</td>"
        "</tr>"
    )


def highest_severity(findings: list[dict[str, Any]]) -> str:
    order = ["critical", "high", "medium", "low"]
    severities = {str(item.get("severity", "")) for item in findings}
    for level in order:
        if level in severities:
            return level
    return "none"


def render_text_panel(title: str, content: str) -> str:
    return (
        "<div class='preview-block'>"
        f"<div class='preview-head'><span>{escape(title)}</span><span>artifact preview</span></div>"
        f"<pre>{escape(content)}</pre>"
        "</div>"
    )


def render_artifact_links(bundle_dir: Path, output_path: Path) -> str:
    items = [
        ("report.json", "Structured repository report"),
        ("summary.txt", "Short Actions summary"),
        ("pr_comment.md", "PR bot comment body"),
        ("issue_bundle.md", "Repository issue drafts"),
        ("doctor_plan.md", "Workflow Doctor handoff"),
        ("agent_outputs.json", "Structured LLM agent outputs"),
    ]
    rendered: list[str] = []
    for filename, label in items:
        path = bundle_dir / filename
        if not path.exists():
            continue
        href = Path(os.path.relpath(path, output_path.parent)).as_posix()
        rendered.append(
            f"<a href='{escape(href)}'>{escape(label)}</a><code>{escape(filename)}</code>"
        )
    return "\n".join(rendered)
