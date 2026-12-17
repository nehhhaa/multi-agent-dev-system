"""Isolated sandbox runner for executing pytest safely on generated code."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.config import settings
from app.state import TestCaseResult, TestExecutionReport

MAX_OUTPUT_CHARS = 12_000


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


def _safe_write_files(root: Path, files: dict[str, str]) -> None:
    """Write generated files into the temp workspace while blocking path traversal."""
    resolved_root = root.resolve()
    for rel_path, content in files.items():
        cleaned = rel_path.strip().replace("\\", "/").lstrip("/")
        if not cleaned or cleaned in (".", ".."):
            raise ValueError(f"Invalid relative file path: '{rel_path}'")

        target = (resolved_root / cleaned).resolve()
        try:
            target.relative_to(resolved_root)
        except ValueError as exc:
            raise ValueError(f"Unsafe path traversal blocked: '{rel_path}'") from exc

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _build_sanitized_env(sandbox_root: Path) -> dict[str, str]:
    """Strip host secrets (GEMINI_API_KEY, GITHUB_TOKEN, etc.) from subprocess env."""
    allowed_keys = (
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "TEMP",
        "TMP",
        "HOME",
        "LANG",
        "LC_ALL",
    )
    env: dict[str, str] = {}
    for key in allowed_keys:
        if key in os.environ:
            env[key] = os.environ[key]

    env["PYTHONPATH"] = str(sandbox_root.resolve())
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _posix_resource_limiter(memory_mb: int, cpu_seconds: int):
    """Return a preexec_fn that caps memory and CPU on Linux/macOS."""
    if os.name != "posix":
        return None

    import resource  # POSIX-only stdlib module

    def _apply_limits() -> None:
        mem_bytes = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))

    return _apply_limits


def run_tests_in_sandbox(
    code_files: dict[str, str],
    test_files: dict[str, str],
    timeout_seconds: int | None = None,
    max_memory_mb: int | None = None,
) -> TestExecutionReport:
    """Materialize files in an ephemeral directory and run pytest in isolation."""
    if not test_files:
        return TestExecutionReport(
            passed=False,
            exit_code=5,
            stderr="No test files were generated.",
        )

    timeout = timeout_seconds or settings.sandbox_timeout_seconds
    memory_limit = max_memory_mb or settings.sandbox_max_memory_mb
    start_time = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="mad_sandbox_") as tmp_dir:
        sandbox_root = Path(tmp_dir)
        report_path = sandbox_root / ".pytest_report.json"

        try:
            _safe_write_files(sandbox_root, code_files)
            _safe_write_files(sandbox_root, test_files)
        except ValueError as exc:
            return TestExecutionReport(
                passed=False,
                exit_code=2,
                duration_seconds=round(time.perf_counter() - start_time, 3),
                stderr=f"Sandbox security check failed: {exc}",
            )

        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-v",
            "--tb=short",
            "--no-header",
            "--json-report",
            f"--json-report-file={report_path}",
        ]

        env = _build_sanitized_env(sandbox_root)
        preexec_fn = _posix_resource_limiter(memory_limit, timeout)

        try:
            completed = subprocess.run(
                cmd,
                cwd=str(sandbox_root),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                preexec_fn=preexec_fn,
                check=False,
            )
            duration = round(time.perf_counter() - start_time, 3)
            stdout = _truncate(completed.stdout or "")
            stderr = _truncate(completed.stderr or "")
            exit_code = completed.returncode

        except subprocess.TimeoutExpired as exc:
            duration = round(time.perf_counter() - start_time, 3)
            out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return TestExecutionReport(
                passed=False,
                exit_code=124,
                duration_seconds=duration,
                stdout=_truncate(out),
                stderr=_truncate(f"Test execution timed out after {timeout}s.\n{err}"),
            )

        return _parse_pytest_report(
            report_path=report_path,
            exit_code=exit_code,
            duration=duration,
            stdout=stdout,
            stderr=stderr,
        )


def _parse_pytest_report(
    *,
    report_path: Path,
    exit_code: int,
    duration: float,
    stdout: str,
    stderr: str,
) -> TestExecutionReport:
    """Parse pytest-json-report output into a normalized TestExecutionReport."""
    test_cases: list[TestCaseResult] = []
    passed_count = 0
    failed_count = 0
    error_count = 0
    skipped_count = 0

    if report_path.exists():
        try:
            raw = json.loads(report_path.read_text(encoding="utf-8"))
            for item in raw.get("tests", []):
                outcome = item.get("outcome", "error")
                if outcome not in ("passed", "failed", "error", "skipped"):
                    outcome = "error"

                if outcome == "passed":
                    passed_count += 1
                elif outcome == "failed":
                    failed_count += 1
                elif outcome == "skipped":
                    skipped_count += 1
                else:
                    error_count += 1

                call_info = item.get("call") or item.get("setup") or {}
                crash_msg = ""
                if isinstance(call_info, dict):
                    crash_msg = (
                        call_info.get("longrepr")
                        or (call_info.get("crash") or {}).get("message", "")
                        or ""
                    )

                test_cases.append(
                    TestCaseResult(
                        nodeid=item.get("nodeid", "unknown"),
                        outcome=outcome,
                        duration=round(float(call_info.get("duration", 0.0) or 0.0), 4),
                        message=_truncate(str(crash_msg), limit=2000),
                    )
                )
        except (json.JSONDecodeError, OSError):
            pass

    total = len(test_cases)
    all_passed = exit_code == 0 and total > 0 and failed_count == 0 and error_count == 0

    return TestExecutionReport(
        passed=all_passed,
        total=total,
        passed_count=passed_count,
        failed_count=failed_count,
        error_count=error_count,
        skipped_count=skipped_count,
        exit_code=exit_code,
        duration_seconds=duration,
        stdout=stdout,
        stderr=stderr,
        test_cases=test_cases,
    )