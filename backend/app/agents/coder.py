"""Coding Agent: generates modular Python code from the plan or review feedback."""

from __future__ import annotations

import json
from pathlib import PurePosixPath
from typing import Any

from app.config import settings
from app.llm.gemini_client import GeminiClientError, GeminiStructuredClient
from app.state import CodeBundle, DevTeamState, make_log_entry

CODER_SYSTEM_INSTRUCTION = """You are a Senior Python Software Engineer on an automated development team.
Your job is to write clean, production-grade, executable Python 3.11+ code following the Architect's plan.

Rules:
1. Generate complete, runnable code for EVERY file. Never use placeholders, ellipses (...), 'TODO', or pass stubs.
2. Follow PEP 8, use type annotations, clear docstrings, and proper exception handling.
3. Ensure all imports match the exact relative file paths in your bundle (e.g., if a file is 'pkg/service.py', import via 'from pkg.service import ...').
4. Keep business logic cleanly separated from CLI/UI entrypoints (guard CLI execution with `if __name__ == "__main__":`) so pytest can import and test all functions/classes safely.
5. Never hardcode API keys, secrets, or unsafe shell calls.
6. If Code Review feedback is provided, fix ALL critical issues and warnings while keeping working functionality intact.
"""


def _normalize_path(path: str) -> str:
    return path.strip().replace("\\", "/").lstrip("/")


def _ensure_package_inits(files: dict[str, str]) -> dict[str, str]:
    """Ensure every Python subpackage directory contains an __init__.py for clean imports."""
    updated = dict(files)
    for file_path in list(updated.keys()):
        if not file_path.endswith(".py"):
            continue
        parent = PurePosixPath(file_path).parent
        while str(parent) not in ("", "."):
            init_path = f"{parent}/__init__.py"
            if init_path not in updated:
                updated[init_path] = '"""Package initialization."""\n'
            parent = parent.parent
    return updated


def run_coder_node(state: DevTeamState) -> dict[str, Any]:
    """LangGraph node for the Coding Agent."""
    statuses = dict(state.get("agent_statuses", {}))
    statuses["coder"] = "running"

    plan = state.get("plan") or {}
    existing_code = state.get("code_files") or {}
    review_report = state.get("review_report")

    if review_report and not review_report.get("approved", True) and existing_code:
        mode = "revision"
        prompt = (
            "Revise the existing Python codebase to resolve ALL issues raised by the Code Review Agent.\n\n"
            f"Original Requirement:\n{state['requirement']}\n\n"
            f"Development Plan:\n{json.dumps(plan, indent=2)}\n\n"
            f"Code Review Report:\n{json.dumps(review_report, indent=2)}\n\n"
            f"Current Code Files:\n{json.dumps(existing_code, indent=2)}\n\n"
            "Return the complete updated CodeBundle with full contents for every file."
        )
    else:
        mode = "initial"
        prompt = (
            "Implement the following software project completely in Python according to the development plan.\n\n"
            f"Original Requirement:\n{state['requirement']}\n\n"
            f"Development Plan:\n{json.dumps(plan, indent=2)}\n\n"
            "Return all required project files in CodeBundle."
        )

    try:
        client = GeminiStructuredClient()
        bundle: CodeBundle = client.generate_structured(
            prompt=prompt,
            system_instruction=CODER_SYSTEM_INSTRUCTION,
            response_schema=CodeBundle,
            model=settings.gemini_strong_model,
        )
    except GeminiClientError as exc:
        statuses["coder"] = "failed"
        return {
            "current_stage": "coder_failed",
            "agent_statuses": statuses,
            "error": str(exc),
            "logs": [make_log_entry("coder", "failed", f"Code generation failed: {exc}")],
        }

    generated_files: dict[str, str] = {}
    for item in bundle.files:
        clean_path = _normalize_path(item.path)
        if clean_path:
            generated_files[clean_path] = item.content

    generated_files = _ensure_package_inits(generated_files)
    statuses["coder"] = "completed"

    action_label = "Revised" if mode == "revision" else "Generated"
    return {
        "current_stage": "coding_complete",
        "agent_statuses": statuses,
        "code_files": generated_files,
        "error": None,
        "logs": [
            make_log_entry(
                "coder",
                "completed",
                f"{action_label} {len(generated_files)} file(s): {', '.join(sorted(generated_files.keys()))}",
            )
        ],
    }