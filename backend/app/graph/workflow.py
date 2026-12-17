"""LangGraph StateGraph orchestrating the 5-agent software development workflow."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph

from app.agents.coder import run_coder_node
from app.agents.debugger import run_debugger_node
from app.agents.planner import run_planner_node
from app.agents.reviewer import run_reviewer_node
from app.agents.tester import run_tester_node
from app.config import settings
from app.state import DevTeamState, create_initial_state, make_log_entry


# ---------------------------------------------------------------------------
# Conditional Routing Functions
# ---------------------------------------------------------------------------


def route_after_planner(state: DevTeamState) -> Literal["coder", "__end__"]:
    if state.get("error"):
        return END
    return "coder"


def route_after_coder(state: DevTeamState) -> Literal["reviewer", "__end__"]:
    if state.get("error"):
        return END
    return "reviewer"


def route_after_reviewer(state: DevTeamState) -> Literal["coder", "tester", "__end__"]:
    if state.get("error"):
        return END

    review = state.get("review_report") or {}
    approved = bool(review.get("approved", False))
    review_iterations = int(state.get("review_iterations", 0))
    max_review = int(state.get("max_review_iterations", settings.max_review_retries))

    if approved:
        return "tester"

    if review_iterations < max_review:
        return "coder"

    # Retry budget reached: proceed to Testing Agent so actual pytest results decide
    return "tester"


def route_after_tester(state: DevTeamState) -> Literal["debugger", "__end__"]:
    if state.get("error"):
        return END

    test_report = state.get("test_report") or {}
    if bool(test_report.get("passed", False)):
        return END

    debug_iterations = int(state.get("debug_iterations", 0))
    max_debug = int(state.get("max_debug_iterations", settings.max_debug_retries))

    if debug_iterations < max_debug:
        return "debugger"

    return END


def route_after_debugger(state: DevTeamState) -> Literal["reviewer", "__end__"]:
    if state.get("error"):
        return END
    return "reviewer"


# ---------------------------------------------------------------------------
# Graph Builder & Execution Helpers
# ---------------------------------------------------------------------------


def build_dev_workflow():
    """Compile and return the multi-agent LangGraph StateGraph."""
    builder = StateGraph(DevTeamState)

    builder.add_node("planner", run_planner_node)
    builder.add_node("coder", run_coder_node)
    builder.add_node("reviewer", run_reviewer_node)
    builder.add_node("tester", run_tester_node)
    builder.add_node("debugger", run_debugger_node)

    builder.add_edge(START, "planner")

    builder.add_conditional_edges(
        "planner",
        route_after_planner,
        {"coder": "coder", END: END},
    )
    builder.add_conditional_edges(
        "coder",
        route_after_coder,
        {"reviewer": "reviewer", END: END},
    )
    builder.add_conditional_edges(
        "reviewer",
        route_after_reviewer,
        {"coder": "coder", "tester": "tester", END: END},
    )
    builder.add_conditional_edges(
        "tester",
        route_after_tester,
        {"debugger": "debugger", END: END},
    )
    builder.add_conditional_edges(
        "debugger",
        route_after_debugger,
        {"reviewer": "reviewer", END: END},
    )

    return builder.compile()


def stream_dev_workflow(
    requirement: str,
    max_review_iterations: int | None = None,
    max_debug_iterations: int | None = None,
) -> Iterator[tuple[str, DevTeamState]]:
    """Execute the workflow and yield (node_name, merged_state) after each node."""
    review_limit = (
        settings.max_review_retries
        if max_review_iterations is None
        else max_review_iterations
    )
    debug_limit = (
        settings.max_debug_retries
        if max_debug_iterations is None
        else max_debug_iterations
    )

    initial_state = create_initial_state(
        requirement=requirement,
        max_review_iterations=review_limit,
        max_debug_iterations=debug_limit,
    )
    merged_state: dict[str, Any] = dict(initial_state)

    graph = build_dev_workflow()
    yield "system", dict(merged_state)  # initial state snapshot

    for update in graph.stream(
        initial_state,
        config={"recursion_limit": 40},
        stream_mode="updates",
    ):
        for node_name, delta in update.items():
            for key, value in delta.items():
                if key == "logs":
                    merged_state["logs"] = merged_state.get("logs", []) + list(value)
                else:
                    merged_state[key] = value
            yield node_name, dict(merged_state)

    # Finalize status summary log
    test_passed = bool((merged_state.get("test_report") or {}).get("passed", False))
    if merged_state.get("error"):
        merged_state["current_stage"] = "failed"
    elif test_passed:
        merged_state["current_stage"] = "completed_success"
        merged_state["logs"] = merged_state.get("logs", []) + [
            make_log_entry("system", "completed", "Workflow completed: all tests passed.")
        ]
    else:
        merged_state["current_stage"] = "completed_with_warnings"
        merged_state["logs"] = merged_state.get("logs", []) + [
            make_log_entry(
                "system",
                "warning",
                "Workflow ended before all tests passed (max debug retries reached).",
            )
        ]

    yield "final", dict(merged_state)