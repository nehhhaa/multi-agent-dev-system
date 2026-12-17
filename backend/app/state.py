"""Shared LangGraph state and Pydantic schemas for inter-agent and API communication."""

from __future__ import annotations

import operator
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field


class PlannedFile(BaseModel):
    path: str = Field(..., description="Relative POSIX path, e.g. 'app/calculator.py'")
    purpose: str = Field(..., description="Responsibility of this module")
    dependencies: list[str] = Field(
        default_factory=list,
        description="Internal files or third-party packages this file imports",
    )


class DevelopmentPlan(BaseModel):
    project_name: str = Field(..., description="Short snake_case project identifier")
    summary: str = Field(..., description="High-level architectural summary")
    architecture_notes: str = Field(..., description="Design decisions and data flow")
    tasks: list[str] = Field(..., min_length=1, description="Ordered implementation steps")
    files: list[PlannedFile] = Field(..., min_length=1, description="Source files to create")
    packages: list[str] = Field(
        default_factory=list,
        description="Standard library or external Python packages needed",
    )


class GeneratedFile(BaseModel):
    path: str = Field(..., description="Relative POSIX file path")
    content: str = Field(..., description="Complete executable Python source code")
    description: str = Field(default="", description="Brief explanation of the file")


class CodeBundle(BaseModel):
    files: list[GeneratedFile] = Field(..., min_length=1)
    entrypoint: str = Field(default="main.py", description="Primary entry file")
    notes: str = Field(default="", description="Implementation notes")


class ReviewIssue(BaseModel):
    file_path: str = Field(..., description="File where the issue was found")
    severity: Literal["critical", "warning", "suggestion"]
    line_hint: str = Field(default="", description="Function/class name or approximate line")
    description: str = Field(..., description="Detailed explanation of the bug or quality issue")
    suggested_fix: str = Field(..., description="Concrete action to resolve the issue")


class ReviewReport(BaseModel):
    approved: bool = Field(..., description="True only if no critical issues remain")
    quality_score: int = Field(..., ge=1, le=10, description="Code quality score from 1 to 10")
    summary: str = Field(..., description="Overall code review assessment")
    issues: list[ReviewIssue] = Field(default_factory=list)


class TestSuiteOutput(BaseModel):
    test_files: list[GeneratedFile] = Field(..., min_length=1)
    testing_notes: str = Field(default="", description="Scope and strategy of the test suite")


class DebugPatch(BaseModel):
    root_cause: str = Field(..., description="Diagnosis of why tests or review failed")
    files: list[GeneratedFile] = Field(
        ...,
        min_length=1,
        description="Full updated contents for each modified file",
    )
    fix_summary: str = Field(..., description="Summary of corrections applied")


class TestCaseResult(BaseModel):
    nodeid: str
    outcome: Literal["passed", "failed", "error", "skipped"]
    duration: float = 0.0
    message: str = ""


class TestExecutionReport(BaseModel):
    passed: bool
    total: int = 0
    passed_count: int = 0
    failed_count: int = 0
    error_count: int = 0
    skipped_count: int = 0
    exit_code: int = 0
    duration_seconds: float = 0.0
    stdout: str = ""
    stderr: str = ""
    test_cases: list[TestCaseResult] = Field(default_factory=list)


AGENT_NAMES = ("planner", "coder", "reviewer", "tester", "debugger")


class DevTeamState(TypedDict):
    """State passed and updated across all nodes in the LangGraph workflow."""

    requirement: str
    current_stage: str
    agent_statuses: dict[str, str]
    plan: dict[str, Any] | None
    code_files: dict[str, str]
    test_files: dict[str, str]
    review_report: dict[str, Any] | None
    test_report: dict[str, Any] | None
    debug_summary: str
    review_iterations: int
    debug_iterations: int
    max_review_iterations: int
    max_debug_iterations: int
    logs: Annotated[list[dict[str, Any]], operator.add]
    error: str | None


def make_log_entry(
    agent: str,
    status: Literal["started", "completed", "warning", "failed"],
    message: str,
) -> dict[str, Any]:
    return {
        "agent": agent,
        "status": status,
        "message": message,
        "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
    }


def create_initial_state(
    requirement: str,
    max_review_iterations: int = 2,
    max_debug_iterations: int = 3,
) -> DevTeamState:
    return {
        "requirement": requirement.strip(),
        "current_stage": "initialized",
        "agent_statuses": {name: "idle" for name in AGENT_NAMES},
        "plan": None,
        "code_files": {},
        "test_files": {},
        "review_report": None,
        "test_report": None,
        "debug_summary": "",
        "review_iterations": 0,
        "debug_iterations": 0,
        "max_review_iterations": max_review_iterations,
        "max_debug_iterations": max_debug_iterations,
        "logs": [make_log_entry("system", "started", "Development workflow initialized.")],
        "error": None,
    }