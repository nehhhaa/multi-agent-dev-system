"""ZIP archive builder for generated software projects."""

from __future__ import annotations

import io
import zipfile
from typing import Any

from app.state import DevTeamState


def build_generated_readme(state: DevTeamState | dict[str, Any]) -> str:
    """Create a clean README.md summarizing the generated project."""
    plan = state.get("plan") or {}
    project_name = plan.get("project_name") or "generated_project"
    summary = plan.get("summary") or state.get("requirement", "")
    arch = plan.get("architecture_notes") or ""
    packages = plan.get("packages") or []
    test_report = state.get("test_report") or {}

    lines = [
        f"# {project_name}",
        "",
        "## Overview",
        summary,
        "",
    ]
    if arch:
        lines.extend(["## Architecture", arch, ""])

    if packages:
        lines.extend(["## Dependencies", *[f"- `{pkg}`" for pkg in packages], ""])

    lines.extend(
        [
            "## Running Tests",
            "```bash",
            "pip install pytest",
            "pytest -v",
            "```",
            "",
        ]
    )

    if test_report:
        lines.extend(
            [
                "## Automated Test Summary",
                f"- Passed: {test_report.get('passed_count', 0)} / {test_report.get('total', 0)}",
                f"- Failed: {test_report.get('failed_count', 0)}",
                "",
            ]
        )

    return "\n".join(lines)


def collect_export_files(state: DevTeamState | dict[str, Any]) -> dict[str, str]:
    """Combine generated source files, test files, README.md, and requirements.txt."""
    files: dict[str, str] = {}

    for path, content in (state.get("code_files") or {}).items():
        clean = path.strip().replace("\\", "/").lstrip("/")
        if clean and ".." not in clean.split("/"):
            files[clean] = content

    for path, content in (state.get("test_files") or {}).items():
        clean = path.strip().replace("\\", "/").lstrip("/")
        if clean and ".." not in clean.split("/"):
            files[clean] = content

    if "README.md" not in files:
        files["README.md"] = build_generated_readme(state)

    plan = state.get("plan") or {}
    packages = [
        pkg.strip()
        for pkg in (plan.get("packages") or [])
        if isinstance(pkg, str) and pkg.strip()
    ]
    if "requirements.txt" not in files:
        req_lines = ["pytest>=8.0.0", *packages]
        files["requirements.txt"] = "\n".join(dict.fromkeys(req_lines)) + "\n"

    return files


def create_project_zip(state: DevTeamState | dict[str, Any]) -> tuple[str, bytes]:
    """Build an in-memory ZIP archive and return (filename, zip_bytes)."""
    plan = state.get("plan") or {}
    raw_name = str(plan.get("project_name") or "generated_project")
    safe_name = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in raw_name).strip("_")
    safe_name = safe_name or "generated_project"

    export_files = collect_export_files(state)
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in sorted(export_files.items()):
            zf.writestr(f"{safe_name}/{rel_path}", content)

    buffer.seek(0)
    return f"{safe_name}.zip", buffer.read()