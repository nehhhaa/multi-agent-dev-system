"""FastAPI backend entrypoint exposing REST and SSE endpoints for the Streamlit UI."""

from __future__ import annotations

import asyncio
import io
import json
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.config import settings
from app.integrations.github_client import GitHubIntegrationError, push_project_to_github
from app.run_manager import run_manager
from app.utils.exporter import collect_export_files, create_project_zip

app = FastAPI(
    title="Multi-Agent Software Development System API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:8501", "http://127.0.0.1:8501"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CreateRunRequest(BaseModel):
    requirement: str = Field(..., min_length=10, description="Software project requirement")
    max_review_iterations: int = Field(default=settings.max_review_retries, ge=0, le=5)
    max_debug_iterations: int = Field(default=settings.max_debug_retries, ge=0, le=5)


class GitHubPushRequest(BaseModel):
    repo_name: str = Field(..., min_length=1, max_length=100)
    private: bool = True
    commit_message: str = "Add generated project from Multi-Agent Dev System"


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Readiness probe indicating whether Gemini and GitHub credentials are present."""
    gemini_ok = bool(
        settings.gemini_api_key and settings.gemini_api_key != "your_gemini_api_key_here"
    )
    return {
        "status": "ok",
        "gemini_configured": gemini_ok,
        "github_configured": bool(settings.github_token),
        "model": settings.gemini_model,
        "strong_model": settings.gemini_strong_model,
    }


@app.post("/api/runs", status_code=202)
def create_run(payload: CreateRunRequest) -> dict[str, str]:
    """Start a new multi-agent workflow run asynchronously."""
    try:
        settings.validate_gemini_key()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record = run_manager.start_run(
        requirement=payload.requirement,
        max_review_iterations=payload.max_review_iterations,
        max_debug_iterations=payload.max_debug_iterations,
    )
    return {"run_id": record.run_id, "status": "started"}


@app.get("/api/runs/{run_id}")
def get_run_state(run_id: str) -> dict[str, Any]:
    """Fetch the latest state snapshot for a run."""
    record = run_manager.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    with record.condition:
        return {
            "run_id": record.run_id,
            "done": record.done,
            "last_node": record.last_node,
            "state": record.state,
        }


@app.get("/api/runs/{run_id}/stream")
async def stream_run_events(run_id: str) -> EventSourceResponse:
    """Stream real-time LangGraph node updates to the frontend via SSE."""
    record = run_manager.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    def _wait_for_next(last_version: int) -> tuple[int, str, dict[str, Any], bool]:
        with record.condition:
            while record.version == last_version and not record.done:
                record.condition.wait(timeout=1.0)
            return record.version, record.last_node, dict(record.state), record.done

    async def event_generator():
        last_version = -1
        while True:
            version, node, state, done = await asyncio.to_thread(_wait_for_next, last_version)
            if version != last_version:
                last_version = version
                yield {
                    "event": "state_update",
                    "data": json.dumps({"node": node, "done": done, "state": state}),
                }
            if done and version == last_version:
                yield {
                    "event": "done",
                    "data": json.dumps({"node": node, "done": True, "state": state}),
                }
                break

    return EventSourceResponse(event_generator())


@app.get("/api/runs/{run_id}/download")
def download_project_zip(run_id: str) -> StreamingResponse:
    """Download the generated project files and tests as a ZIP archive."""
    record = run_manager.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    with record.condition:
        state_copy = dict(record.state)

    if not state_copy.get("code_files"):
        raise HTTPException(status_code=400, detail="No generated code files are available yet.")

    filename, zip_bytes = create_project_zip(state_copy)
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/runs/{run_id}/github")
def push_run_to_github(run_id: str, payload: GitHubPushRequest) -> dict[str, Any]:
    """Push the generated project files to GitHub using the backend's GITHUB_TOKEN."""
    record = run_manager.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")

    with record.condition:
        state_copy = dict(record.state)

    export_files = collect_export_files(state_copy)
    if not state_copy.get("code_files"):
        raise HTTPException(status_code=400, detail="No generated code files available to push.")

    plan = state_copy.get("plan") or {}
    description = str(plan.get("summary") or "Generated by Multi-Agent Software Development System")

    try:
        result = push_project_to_github(
            repo_name=payload.repo_name,
            files=export_files,
            description=description,
            private=payload.private,
            commit_message=payload.commit_message,
        )
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return result