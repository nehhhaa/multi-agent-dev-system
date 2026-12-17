"""Debugging Agent: diagnoses pytest/review failures and patches code for re-review."""

from __future__ import annotations

import json
from typing import Any

from app.agents.coder import _ensure_package_inits, _normalize_path
from app.config import settings
from app.llm.gemini_client import GeminiClientError, GeminiStructuredClient
from app.state import DebugPatch, DevTeamState, make_log_entry

DEBUGGER_SYSTEM_INSTRUCTION = """You are a Senior Python Debugging Specialist.
Analyze failed pytest tracebacks, stderr output, and code review findings to pinpoint the exact root cause.

Rules:
1. Return the COMPLETE corrected source code for every file you modify (never partial diffs or placeholders).
2. Fix bugs in the application source files so they satisfy the user's requirements and pass tests cleanly.
3. Only modify a test file inside 'tests/' if the test itself contains a clear syntax error, wrong import path, or invalid assumption contradicting the user's requirement.
4. Keep fixes minimal, clean, and PEP 8 compliant so the Code Review Agent approves them on the next pass.
"""


def run_debugger_node(state: DevTeamState) -> dict[str, Any]:
    """LangGraph node for the Debugging Agent."""
    statuses = dict(state.get("agent_statuses", {}))
    statuses["debugger"] = "running"

    debug_iteration = int(state.get("debug_iterations", 0)) + 1
    code_files = dict(state.get("code_files") or {})
    test_files = dict(state.get("test_files") or {})
    test_report = state.get("test_report") or {}
    review_report = state.get("review_report") or {}

    failing_cases = [
        tc for tc in test_report.get("test_cases", [])
        if tc.get("outcome") in ("failed", "error")
    ]

    diagnostics = {
        "exit_code": test_report.get("exit_code"),
        "passed_count": test_report.get("passed_count"),
        "failed_count": test_report.get("failed_count"),
        "error_count": test_report.get("error_count"),
        "stderr": test_report.get("stderr", ""),
        "stdout": test_report.get("stdout", ""),
        "failing_cases": failing_cases,
    }

    prompt = (
        f"Debug Attempt #{debug_iteration}.\n\n"
        f"User Requirement:\n{state['requirement']}\n\n"
        f"Test Failure Diagnostics:\n{json.dumps(diagnostics, indent=2)}\n\n"
        f"Latest Review Report:\n{json.dumps(review_report, indent=2)}\n\n"
        f"Current Source Files:\n{json.dumps(code_files, indent=2)}\n\n"
        f"Current Test Files:\n{json.dumps(test_files, indent=2)}\n"
    )

    try:
        client = GeminiStructuredClient()
        patch: DebugPatch = client.generate_structured(
            prompt=prompt,
            system_instruction=DEBUGGER_SYSTEM_INSTRUCTION,
            response_schema=DebugPatch,
            model=settings.gemini_strong_model,
        )
    except GeminiClientError as exc:
        statuses["debugger"] = "failed"
        return {
            "current_stage": "debugging_failed",
            "agent_statuses": statuses,
            "error": str(exc),
            "logs": [make_log_entry("debugger", "failed", f"Debugging failed: {exc}")],
        }

    patched_paths: list[str] = []
    for item in patch.files:
        clean_path = _normalize_path(item.path)
        if not clean_path:
            continue
        if clean_path.startswith("tests/") or clean_path.startswith("test_"):
            test_files[clean_path] = item.content
        else:
            code_files[clean_path] = item.content
        patched_paths.append(clean_path)

    code_files = _ensure_package_inits(code_files)
    statuses["debugger"] = "completed"

    return {
        "current_stage": "debugging_complete",
        "agent_statuses": statuses,
        "code_files": code_files,
        "test_files": test_files,
        "debug_summary": f"Root cause: {patch.root_cause}\nFix: {patch.fix_summary}",
        "debug_iterations": debug_iteration,
        "error": None,
        "logs": [
            make_log_entry(
                "debugger",
                "completed",
                f"Debug #{debug_iteration} patched {', '.join(patched_paths) or 'files'}. "
                f"Summary: {patch.fix_summary}",
            )
        ],
    }