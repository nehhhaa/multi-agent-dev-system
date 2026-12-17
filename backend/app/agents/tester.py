"""Testing Agent: generates pytest unit/integration tests and runs them in the sandbox."""

from __future__ import annotations

import json
from typing import Any

from app.agents.coder import _normalize_path
from app.config import settings
from app.llm.gemini_client import GeminiClientError, GeminiStructuredClient
from app.sandbox.runner import run_tests_in_sandbox
from app.state import DevTeamState, TestSuiteOutput, make_log_entry

TESTER_SYSTEM_INSTRUCTION = """You are a Senior QA Automation Engineer writing automated pytest suites.
Given the user's requirement, architecture plan, and Python source files, write thorough, deterministic pytest tests.

Rules:
1. Place test files under 'tests/' with filenames starting with 'test_' (e.g., 'tests/test_core.py').
2. Test happy paths, edge cases, invalid inputs, and error handling.
3. Keep tests completely deterministic and self-contained (use tmp_path, monkeypatch, or unittest.mock for I/O or network calls).
4. Import modules using their exact relative paths from the project root (e.g., 'from pkg.core import ...').
5. Do not rewrite or include application source files in `test_files`—only return pytest test files.
"""


def _ensure_test_path(path: str) -> str:
    cleaned = _normalize_path(path)
    if not cleaned:
        return "tests/test_generated.py"
    parts = cleaned.split("/")
    filename = parts[-1]
    if not filename.startswith("test_"):
        filename = f"test_{filename}"
    if not filename.endswith(".py"):
        filename = f"{filename}.py"
    if parts[0] != "tests":
        return f"tests/{filename}"
    parts[-1] = filename
    return "/".join(parts)


def run_tester_node(state: DevTeamState) -> dict[str, Any]:
    """LangGraph node for the Testing Agent."""
    statuses = dict(state.get("agent_statuses", {}))
    statuses["tester"] = "running"

    code_files = state.get("code_files") or {}
    if not code_files:
        statuses["tester"] = "failed"
        return {
            "current_stage": "testing_failed",
            "agent_statuses": statuses,
            "error": "No code files available to test.",
            "logs": [make_log_entry("tester", "failed", "Skipped testing: no code files present.")],
        }

    previous_tests = state.get("test_files") or {}
    previous_report = state.get("test_report")

    prompt = (
        "Generate a complete pytest test suite for the following Python codebase.\n\n"
        f"User Requirement:\n{state['requirement']}\n\n"
        f"Development Plan:\n{json.dumps(state.get('plan') or {}, indent=2)}\n\n"
        f"Code Files:\n{json.dumps(code_files, indent=2)}\n\n"
    )
    if previous_tests and previous_report:
        prompt += (
            "A previous test run occurred and code may have been patched by the Debugging Agent.\n"
            "Preserve valid regression tests and fix any outdated test imports if module signatures changed.\n"
            f"Previous Test Files:\n{json.dumps(previous_tests, indent=2)}\n"
        )

    try:
        client = GeminiStructuredClient()
        suite: TestSuiteOutput = client.generate_structured(
            prompt=prompt,
            system_instruction=TESTER_SYSTEM_INSTRUCTION,
            response_schema=TestSuiteOutput,
            model=settings.gemini_strong_model,
        )
    except GeminiClientError as exc:
        statuses["tester"] = "failed"
        return {
            "current_stage": "testing_failed",
            "agent_statuses": statuses,
            "error": str(exc),
            "logs": [make_log_entry("tester", "failed", f"Test generation failed: {exc}")],
        }

    test_files: dict[str, str] = {"tests/__init__.py": '"""Automated test suite."""\n'}
    for tf in suite.test_files:
        safe_path = _ensure_test_path(tf.path)
        if safe_path not in code_files:
            test_files[safe_path] = tf.content

    execution_report = run_tests_in_sandbox(
        code_files=code_files,
        test_files=test_files,
    )
    report_dict = execution_report.model_dump()

    if execution_report.passed:
        statuses["tester"] = "completed"
        stage = "testing_passed"
        log_status = "completed"
        msg = (
            f"All {execution_report.passed_count}/{execution_report.total} tests passed "
            f"in {execution_report.duration_seconds}s."
        )
    else:
        statuses["tester"] = "needs_revision"
        stage = "testing_failed"
        log_status = "warning"
        msg = (
            f"Tests failed (exit code {execution_report.exit_code}): "
            f"{execution_report.passed_count} passed, {execution_report.failed_count} failed, "
            f"{execution_report.error_count} errors."
        )

    return {
        "current_stage": stage,
        "agent_statuses": statuses,
        "test_files": test_files,
        "test_report": report_dict,
        "error": None,
        "logs": [make_log_entry("tester", log_status, msg)],
    }