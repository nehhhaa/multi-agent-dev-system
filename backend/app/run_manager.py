"""Thread-safe manager tracking background LangGraph development runs."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.graph.workflow import stream_dev_workflow
from app.state import create_initial_state, make_log_entry


@dataclass
class RunRecord:
    run_id: str
    state: dict[str, Any]
    last_node: str = "system"
    version: int = 0
    done: bool = False
    condition: threading.Condition = field(default_factory=threading.Condition)


class RunManager:
    """Stores active and completed workflow runs in memory for REST & SSE clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runs: dict[str, RunRecord] = {}

    def start_run(
        self,
        *,
        requirement: str,
        max_review_iterations: int | None = None,
        max_debug_iterations: int | None = None,
    ) -> RunRecord:
        run_id = uuid.uuid4().hex[:12]
        initial = dict(
            create_initial_state(
                requirement=requirement,
                max_review_iterations=max_review_iterations if max_review_iterations is not None else 2,
                max_debug_iterations=max_debug_iterations if max_debug_iterations is not None else 3,
            )
        )
        record = RunRecord(run_id=run_id, state=initial, last_node="system", version=0, done=False)

        with self._lock:
            self._runs[run_id] = record

        worker = threading.Thread(
            target=self._execute_run,
            args=(record, requirement, max_review_iterations, max_debug_iterations),
            daemon=True,
        )
        worker.start()
        return record

    def get_run(self, run_id: str) -> RunRecord | None:
        with self._lock:
            return self._runs.get(run_id)

    def _execute_run(
        self,
        record: RunRecord,
        requirement: str,
        max_review_iterations: int | None,
        max_debug_iterations: int | None,
    ) -> None:
        try:
            for node_name, snapshot in stream_dev_workflow(
                requirement=requirement,
                max_review_iterations=max_review_iterations,
                max_debug_iterations=max_debug_iterations,
            ):
                with record.condition:
                    record.last_node = node_name
                    record.state = dict(snapshot)
                    record.version += 1
                    record.condition.notify_all()
        except Exception as exc:  # noqa: BLE001
            with record.condition:
                record.state["current_stage"] = "failed"
                record.state["error"] = str(exc)
                record.state["logs"] = record.state.get("logs", []) + [
                    make_log_entry("system", "failed", f"Unexpected workflow error: {exc}")
                ]
                record.last_node = "error"
                record.version += 1
                record.condition.notify_all()
        finally:
            with record.condition:
                record.done = True
                record.version += 1
                record.condition.notify_all()


run_manager = RunManager()