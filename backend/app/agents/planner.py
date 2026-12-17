"""Planner Agent: transforms user requirements into a structured development plan."""

from __future__ import annotations

import json
from typing import Any

from app.config import settings
from app.llm.gemini_client import GeminiClientError, GeminiStructuredClient
from app.state import DevelopmentPlan, DevTeamState, make_log_entry

PLANNER_SYSTEM_INSTRUCTION = """You are a Senior Software Architect leading an automated Python engineering team.
Given a user's software requirement, produce a clear, realistic, modular Python development plan.

Rules:
1. Design clean, decoupled Python modules with clear responsibilities and relative POSIX paths (e.g., 'project_pkg/core.py', 'main.py').
2. Prefer Python's standard library whenever possible so automated tests can execute cleanly in an isolated sandbox without missing third-party packages. Only list external packages if strictly required.
3. Break the work into concrete, ordered engineering tasks.
4. Keep functions and classes easily unit-testable (avoid burying core logic inside top-level scripts or infinite input loops).
5. Ensure every file has a clear purpose and accurate internal/external dependency list.
"""


def run_planner_node(state: DevTeamState) -> dict[str, Any]:
    """LangGraph node for the Planner Agent."""
    statuses = dict(state.get("agent_statuses", {}))
    statuses["planner"] = "running"

    requirement = state["requirement"]
    prompt = (
        "Create a complete Python software development plan for the following requirement.\n\n"
        f"Requirement:\n{requirement}\n"
    )

    try:
        client = GeminiStructuredClient()
        plan: DevelopmentPlan = client.generate_structured(
            prompt=prompt,
            system_instruction=PLANNER_SYSTEM_INSTRUCTION,
            response_schema=DevelopmentPlan,
            model=settings.gemini_model,
        )
    except GeminiClientError as exc:
        statuses["planner"] = "failed"
        return {
            "current_stage": "planner_failed",
            "agent_statuses": statuses,
            "error": str(exc),
            "logs": [make_log_entry("planner", "failed", f"Planning failed: {exc}")],
        }

    plan_dict = plan.model_dump()
    statuses["planner"] = "completed"

    return {
        "current_stage": "planning_complete",
        "agent_statuses": statuses,
        "plan": plan_dict,
        "error": None,
        "logs": [
            make_log_entry(
                "planner",
                "completed",
                f"Created plan '{plan.project_name}' with {len(plan.tasks)} tasks and {len(plan.files)} planned files.\n"
                f"Files: {json.dumps([f.path for f in plan.files])}",
            )
        ],
    }