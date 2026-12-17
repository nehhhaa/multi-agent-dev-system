"""Code Review Agent: audits generated Python code for bugs, security, and quality."""

from __future__ import annotations

import json
from typing import Any

from app.config import settings
from app.llm.gemini_client import GeminiClientError, GeminiStructuredClient
from app.state import DevTeamState, ReviewReport, make_log_entry

REVIEWER_SYSTEM_INSTRUCTION = """You are a Principal Python Code Reviewer on an automated software engineering team.
Inspect the generated codebase against the user's requirement and architecture plan.

Check strictly for:
1. Logical bugs, unhandled edge cases, off-by-one errors, and type mismatches.
2. Broken imports or missing module references across files.
3. Security issues (hardcoded keys/passwords, unsafe eval/exec, shell=True, path traversal).
4. Code quality (PEP 8 compliance, missing docstrings/type hints, overly coupled functions that cannot be unit-tested).

Approval rules:
- Set severity to 'critical' for anything that causes crashes, wrong behavior, broken imports, or security risks.
- Set severity to 'warning' or 'suggestion' for style, readability, or minor refactoring improvements.
- Set `approved` to false if ANY 'critical' issue exists; otherwise set `approved` to true.
"""


def run_reviewer_node(state: DevTeamState) -> dict[str, Any]:
    """LangGraph node for the Code Review Agent."""
    statuses = dict(state.get("agent_statuses", {}))
    statuses["reviewer"] = "running"

    code_files = state.get("code_files") or {}
    if not code_files:
        statuses["reviewer"] = "failed"
        return {
            "current_stage": "review_failed",
            "agent_statuses": statuses,
            "error": "No generated code files available for review.",
            "logs": [make_log_entry("reviewer", "failed", "Skipped review: no code files present.")],
        }

    review_iteration = int(state.get("review_iterations", 0)) + 1
    debug_context = state.get("debug_summary", "").strip()

    prompt = (
        f"Review Pass #{review_iteration}.\n\n"
        f"User Requirement:\n{state['requirement']}\n\n"
        f"Development Plan:\n{json.dumps(state.get('plan') or {}, indent=2)}\n\n"
        + (f"Recent Debug Fix Summary:\n{debug_context}\n\n" if debug_context else "")
        + f"Code Files:\n{json.dumps(code_files, indent=2)}\n"
    )

    try:
        client = GeminiStructuredClient()
        report: ReviewReport = client.generate_structured(
            prompt=prompt,
            system_instruction=REVIEWER_SYSTEM_INSTRUCTION,
            response_schema=ReviewReport,
            model=settings.gemini_strong_model,
        )
    except GeminiClientError as exc:
        statuses["reviewer"] = "failed"
        return {
            "current_stage": "review_failed",
            "agent_statuses": statuses,
            "error": str(exc),
            "logs": [make_log_entry("reviewer", "failed", f"Code review failed: {exc}")],
        }

    report_dict = report.model_dump()
    has_critical = any(issue.severity == "critical" for issue in report.issues)
    if has_critical:
        report_dict["approved"] = False

    approved = bool(report_dict["approved"])
    statuses["reviewer"] = "completed" if approved else "needs_revision"
    log_status = "completed" if approved else "warning"

    return {
        "current_stage": "review_complete",
        "agent_statuses": statuses,
        "review_report": report_dict,
        "review_iterations": review_iteration,
        "error": None,
        "logs": [
            make_log_entry(
                "reviewer",
                log_status,
                f"Review #{review_iteration} finished — Score: {report.quality_score}/10, "
                f"Approved: {approved}, Issues: {len(report.issues)}",
            )
        ],
    }