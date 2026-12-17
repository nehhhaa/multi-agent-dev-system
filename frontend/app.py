"""Streamlit dashboard for the Multi-Agent Software Development System."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
import streamlit as st
from dotenv import load_dotenv

from auth import render_login_page

load_dotenv()

BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")

AGENTS = [
    ("planner", "1. Planner", "Breaks requirement into tasks & architecture"),
    ("coder", "2. Coder", "Generates modular Python source files"),
    ("reviewer", "3. Reviewer", "Audits code for bugs, security & quality"),
    ("tester", "4. Tester", "Generates & runs pytest in isolated sandbox"),
    ("debugger", "5. Debugger", "Diagnoses failures & patches failing code"),
]

STATUS_STYLE = {
    "pending": ("#64748b", "Pending"),
    "idle": ("#64748b", "Idle"),
    "running": ("#2563eb", "Running"),
    "in_progress": ("#2563eb", "Running"),
    "completed": ("#16a34a", "Completed"),
    "done": ("#16a34a", "Completed"),
    "passed": ("#16a34a", "Passed"),
    "failed": ("#dc2626", "Failed"),
    "error": ("#dc2626", "Error"),
    "skipped": ("#94a3b8", "Skipped"),
}


def guess_language(file_path: str) -> str:
    ext = Path(file_path).suffix.lower()
    return {
        ".py": "python",
        ".json": "json",
        ".md": "markdown",
        ".yml": "yaml",
        ".yaml": "yaml",
        ".toml": "toml",
        ".txt": "text",
        ".sh": "bash",
        ".dockerfile": "dockerfile",
    }.get(ext, "python" if file_path.endswith(".py") else "text")


def normalize_files(raw: Any) -> dict[str, str]:
    """Normalize dict or list-of-dicts file structures into {path: content}."""
    if not raw:
        return {}
    if isinstance(raw, dict):
        result: dict[str, str] = {}
        for path, value in raw.items():
            if isinstance(value, dict):
                result[str(path)] = str(value.get("content", ""))
            else:
                result[str(path)] = str(value)
        return result
    if isinstance(raw, list):
        result = {}
        for idx, item in enumerate(raw):
            if isinstance(item, dict):
                path = str(item.get("path") or item.get("filename") or f"file_{idx}.py")
                result[path] = str(item.get("content", ""))
        return result
    return {}


def infer_agent_statuses(state: dict[str, Any], last_node: str, done: bool) -> dict[str, str]:
    """Read agent_statuses from state or infer them from node progress."""
    explicit = state.get("agent_statuses")
    if isinstance(explicit, dict) and explicit:
        return {k: str(v).lower() for k, v in explicit.items()}

    statuses = {key: "pending" for key, _, _ in AGENTS}
    node_lower = (last_node or "").lower()

    if state.get("plan"):
        statuses["planner"] = "completed"
    if state.get("code_files"):
        statuses["coder"] = "completed"
    if state.get("review_report") or state.get("review"):
        statuses["reviewer"] = "completed"
    test_obj = (
        state.get("test_result")
        or state.get("test_results")
        or state.get("test_report")
        or state.get("sandbox_result")
    )
    if test_obj:
        statuses["tester"] = "passed" if test_obj.get("passed") else "failed"
    if state.get("debug_history") or state.get("debug_fixes"):
        statuses["debugger"] = "completed"

    if not done and node_lower:
        for key, _, _ in AGENTS:
            if key in node_lower:
                statuses[key] = "running"

    if state.get("error") and node_lower:
        for key, _, _ in AGENTS:
            if key in node_lower:
                statuses[key] = "error"

    return statuses


def fetch_health() -> tuple[bool, dict[str, Any]]:
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{BACKEND_URL}/health")
            resp.raise_for_status()
            return True, resp.json()
    except Exception as exc:
        return False, {"error": str(exc)}


def start_run(requirement: str, max_review: int, max_debug: int) -> str:
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            f"{BACKEND_URL}/api/runs",
            json={
                "requirement": requirement,
                "max_review_iterations": max_review,
                "max_debug_iterations": max_debug,
            },
        )
        if resp.status_code >= 400:
            detail = resp.json().get("detail", resp.text)
            raise RuntimeError(detail)
        return resp.json()["run_id"]


def fetch_zip_bytes(run_id: str) -> tuple[str, bytes]:
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(f"{BACKEND_URL}/api/runs/{run_id}/download")
        if resp.status_code >= 400:
            detail = resp.json().get("detail", resp.text)
            raise RuntimeError(detail)
        cd = resp.headers.get("Content-Disposition", "")
        match = re.search(r'filename="([^"]+)"', cd)
        filename = match.group(1) if match else f"project_{run_id}.zip"
        return filename, resp.content


def push_to_github(run_id: str, repo_name: str, private: bool, commit_msg: str) -> dict[str, Any]:
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            f"{BACKEND_URL}/api/runs/{run_id}/github",
            json={
                "repo_name": repo_name,
                "private": private,
                "commit_message": commit_msg,
            },
        )
        if resp.status_code >= 400:
            detail = resp.json().get("detail", resp.text)
            raise RuntimeError(detail)
        return resp.json()


def render_workflow_pipeline(statuses: dict[str, str], last_node: str, done: bool) -> None:
    cols = st.columns(len(AGENTS))
    for col, (key, title, subtitle) in zip(cols, AGENTS):
        raw_status = statuses.get(key, "pending").lower()
        color, label = STATUS_STYLE.get(raw_status, ("#64748b", raw_status.title()))
        is_active = (not done) and (key in (last_node or "").lower())
        border = f"2px solid {color}" if is_active else "1px solid #334155"

        with col:
            st.markdown(
                f"""
                <div style="
                    border: {border};
                    border-radius: 10px;
                    padding: 12px;
                    background-color: #0f172a;
                    min-height: 125px;
                ">
                    <div style="font-weight: 700; font-size: 0.95rem; color: #f8fafc;">{title}</div>
                    <div style="font-size: 0.78rem; color: #94a3b8; margin: 6px 0 10px 0;">{subtitle}</div>
                    <span style="
                        display: inline-block;
                        padding: 2px 10px;
                        border-radius: 999px;
                        font-size: 0.75rem;
                        font-weight: 600;
                        color: #ffffff;
                        background-color: {color};
                    ">{label}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_dashboard_results(run_id: str, state: dict[str, Any], last_node: str, done: bool) -> None:
    st.subheader("Agent Pipeline & Live Status")
    statuses = infer_agent_statuses(state, last_node, done)
    render_workflow_pipeline(statuses, last_node, done)

    if state.get("error"):
        st.error(f"Workflow Error: {state['error']}")

    code_files = normalize_files(state.get("code_files"))
    test_files = normalize_files(state.get("test_files"))
    plan = state.get("plan") or {}
    review = state.get("review_report") or state.get("review") or {}
    test_result = (
        state.get("test_result")
        or state.get("test_results")
        or state.get("test_report")
        or state.get("sandbox_result")
        or {}
    )
    debug_history = state.get("debug_history") or state.get("debug_fixes") or []
    logs = state.get("logs") or state.get("events") or []

    if code_files:
        action_col1, _ = st.columns([1, 3])
        with action_col1:
            cache_key = f"zip_{run_id}_{len(code_files)}_{len(test_files)}_{done}"
            if st.session_state.get("zip_cache_key") != cache_key:
                try:
                    fname, zbytes = fetch_zip_bytes(run_id)
                    st.session_state["zip_cache_key"] = cache_key
                    st.session_state["zip_filename"] = fname
                    st.session_state["zip_bytes"] = zbytes
                except Exception as exc:
                    st.warning(f"ZIP not ready: {exc}")

            if st.session_state.get("zip_bytes"):
                st.download_button(
                    label="Download Project (.zip)",
                    data=st.session_state["zip_bytes"],
                    file_name=st.session_state["zip_filename"],
                    mime="application/zip",
                    use_container_width=True,
                    type="primary",
                    key=f"download_zip_{run_id}",
                )

    tabs = st.tabs([
        "Development Plan",
        f"Generated Code ({len(code_files)})",
        "Code Review Report",
        "Test Results & Debug",
        "Execution Logs",
    ])

    with tabs[0]:
        if not plan:
            st.info("Waiting for Planner Agent output...")
        else:
            st.markdown(f"### {plan.get('project_name', 'Project Plan')}")
            if plan.get("summary"):
                st.write(plan["summary"])
            if plan.get("architecture_notes"):
                st.markdown("**Architecture Notes**")
                st.info(plan["architecture_notes"])
            if plan.get("dependencies"):
                st.markdown("**Dependencies:** " + ", ".join(f"`{d}`" for d in plan["dependencies"]))
            tasks = plan.get("tasks") or []
            if tasks:
                st.markdown("**Implementation Tasks**")
                for idx, task in enumerate(tasks, start=1):
                    if isinstance(task, dict):
                        title = task.get("title", f"Task {idx}")
                        desc = task.get("description", "")
                        files = task.get("target_files") or []
                        with st.expander(f"Task {task.get('id', idx)}: {title}", expanded=True):
                            st.write(desc)
                            if files:
                                st.caption("Target files: " + ", ".join(f"`{f}`" for f in files))
                    else:
                        st.markdown(f"- {task}")

    with tabs[1]:
        all_files = {**code_files, **test_files}
        if not all_files:
            st.info("Waiting for Coding Agent to generate source files...")
        else:
            selected_file = st.selectbox(
                "Select a file to inspect",
                options=sorted(all_files.keys()),
                key=f"file_select_{run_id}",
            )
            if selected_file:
                st.code(all_files[selected_file], language=guess_language(selected_file))

    with tabs[2]:
        if not review:
            st.info("Waiting for Code Review Agent output...")
        else:
            m1, m2 = st.columns(2)
            approved = review.get("approved", False)
            m1.metric("Review Status", "Approved" if approved else "Changes Requested")
            m2.metric("Quality Score", f"{review.get('quality_score', 'N/A')} / 10")
            if review.get("summary"):
                st.write(review["summary"])

            issues = review.get("issues") or []
            if issues:
                st.markdown("**Identified Issues**")
                for issue in issues:
                    if isinstance(issue, dict):
                        sev = str(issue.get("severity", "info")).upper()
                        fpath = issue.get("file_path", "")
                        desc = issue.get("description", "")
                        sug = issue.get("suggestion", "")
                        st.warning(f"**[{sev}] `{fpath}`** — {desc}\n\n*Suggestion:* {sug}")
                    else:
                        st.write(issue)
            else:
                st.success("No issues reported.")

    with tabs[3]:
        if not test_result:
            st.info("Waiting for Testing Agent sandbox results...")
        else:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Result", "PASSED" if test_result.get("passed") else "FAILED")
            c2.metric("Total Tests", test_result.get("total_tests", 0))
            c3.metric("Passed", test_result.get("passed_tests", 0))
            c4.metric("Failed", test_result.get("failed_tests", 0))

            if test_result.get("stdout"):
                st.markdown("**Pytest Output (`stdout`)**")
                st.code(test_result["stdout"], language="text")
            if test_result.get("stderr"):
                st.markdown("**Errors (`stderr`)**")
                st.code(test_result["stderr"], language="text")

        if debug_history:
            st.markdown("### Debugging History")
            for idx, entry in enumerate(debug_history, start=1):
                with st.expander(f"Debug Cycle #{idx}", expanded=False):
                    st.json(entry)

    with tabs[4]:
        if logs:
            st.code("\n".join(str(line) for line in logs), language="text")
        else:
            st.caption("Raw Run State")
            st.json(state)


def main() -> None:
    st.set_page_config(
        page_title="Multi-Agent Dev System",
        page_icon="🤖",
        layout="wide",
    )

    if not st.session_state.get("authenticated"):
        render_login_page()
        return

    st.title("Multi-Agent Software Development System")
    st.caption("Planner • Coder • Reviewer • Sandbox Tester • Debugger (LangGraph + Gemini)")

    with st.sidebar:
        user = st.session_state.get("current_user") or {}
        st.markdown(f"**User:** {user.get('full_name', 'Developer')} (`@{user.get('username', '')}`)")
        if st.button("Logout", use_container_width=True):
            st.session_state["authenticated"] = False
            st.session_state.pop("current_user", None)
            st.rerun()
        st.divider()

        st.header("System Status")
        healthy, health_data = fetch_health()
        if healthy:
            st.success("Backend Connected")
            st.write(f"**Gemini Key:** {'Configured' if health_data.get('gemini_configured') else 'Missing'}")
            st.write(f"**GitHub Token:** {'Configured' if health_data.get('github_configured') else 'Not Set'}")
            st.caption(f"Model: `{health_data.get('model', 'unknown')}`")
        else:
            st.error("Backend Unreachable")
            st.caption(f"URL: `{BACKEND_URL}`")
            st.caption(health_data.get("error", ""))

        st.divider()
        st.header("Workflow Settings")
        max_review = st.slider("Max Review Retries", min_value=0, max_value=5, value=2)
        max_debug = st.slider("Max Debug Retries", min_value=0, max_value=5, value=3)

        st.divider()
        st.header("GitHub Export")
        active_run_id = st.session_state.get("run_id")
        active_state = st.session_state.get("run_state") or {}
        has_code = bool(normalize_files(active_state.get("code_files")))

        repo_name = st.text_input("Repository Name", placeholder="my-generated-project")
        private_repo = st.checkbox("Private Repository", value=True)
        commit_msg = st.text_input(
            "Commit Message",
            value="Add generated project from Multi-Agent Dev System",
        )
        if st.button(
            "Push to GitHub",
            disabled=not (healthy and health_data.get("github_configured") and active_run_id and has_code and repo_name.strip()),
            use_container_width=True,
        ):
            try:
                with st.spinner("Pushing generated files to GitHub..."):
                    res = push_to_github(active_run_id, repo_name.strip(), private_repo, commit_msg)
                st.success(f"Pushed! {res.get('repo_url', res)}")
            except Exception as exc:
                st.error(f"GitHub push failed: {exc}")

    requirement = st.text_area(
        "Describe the software you want the AI dev team to build",
        height=130,
        placeholder="Example: Build a Python CLI task manager with JSON persistence, priority levels, due dates, and comprehensive pytest unit tests.",
    )

    col_btn, _ = st.columns([1, 4])
    with col_btn:
        start_clicked = st.button(
            "Start Development",
            type="primary",
            use_container_width=True,
            disabled=not healthy,
        )

    if start_clicked:
        if len(requirement.strip()) < 10:
            st.warning("Please enter a requirement with at least 10 characters.")
        else:
            try:
                run_id = start_run(requirement.strip(), max_review, max_debug)
                st.session_state["run_id"] = run_id
                st.session_state["run_done"] = False
                st.session_state["last_node"] = "planner"
                st.session_state["run_state"] = {}
                st.session_state.pop("zip_bytes", None)
                st.session_state.pop("zip_cache_key", None)

                live_placeholder = st.empty()
                status_box = st.status("Running multi-agent development workflow...", expanded=True)

                with httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0)) as client:
                    with client.stream("GET", f"{BACKEND_URL}/api/runs/{run_id}/stream") as response:
                        response.raise_for_status()
                        current_event = "message"
                        for line in response.iter_lines():
                            if not line:
                                continue
                            if line.startswith("event:"):
                                current_event = line.split(":", 1)[1].strip()
                            elif line.startswith("data:"):
                                raw_data = line.split(":", 1)[1].strip()
                                try:
                                    payload = json.loads(raw_data)
                                except json.JSONDecodeError:
                                    continue

                                node = payload.get("node", "")
                                done = bool(payload.get("done", False))
                                state = payload.get("state") or {}

                                st.session_state["last_node"] = node
                                st.session_state["run_done"] = done
                                st.session_state["run_state"] = state

                                if node:
                                    status_box.write(f"Completed step: **{node}**")

                                with live_placeholder.container():
                                    st.subheader("Agent Pipeline & Live Status")
                                    statuses = infer_agent_statuses(state, node, done)
                                    render_workflow_pipeline(statuses, node, done)
                                    code_count = len(normalize_files(state.get("code_files")))
                                    if code_count:
                                        st.caption(f"Generated {code_count} source file(s) so far...")

                                if current_event == "done" or done:
                                    status_box.update(label="Development workflow finished!", state="complete")
                                    st.rerun()

            except Exception as exc:
                st.error(f"Failed to run workflow: {exc}")

    elif st.session_state.get("run_id"):
        render_dashboard_results(
            run_id=st.session_state["run_id"],
            state=st.session_state.get("run_state") or {},
            last_node=st.session_state.get("last_node", ""),
            done=bool(st.session_state.get("run_done", False)),
        )


if __name__ == "__main__":
    main()