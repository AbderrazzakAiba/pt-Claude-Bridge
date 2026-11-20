"""Background lab builds: run planned steps one job each, keep a report, allow cancel.

Never retries a step: a timed-out job may already have changed the lab.
"""
import threading
import time
import uuid
from typing import Callable

from ptbridge.planner import Step

Run = Callable[[str, float], dict]
MAX_STEP_TIMEOUT_S = 300


def step_timeout(step: Step) -> float:
    return min(MAX_STEP_TIMEOUT_S, 20 + 2 * len(step.items))


class BuildRunner:
    def __init__(self, run: Run):
        self._run = run
        self._lock = threading.Lock()
        self._reports: dict[str, dict] = {}
        self._done: dict[str, threading.Event] = {}
        self._cancel: dict[str, threading.Event] = {}

    def start(self, lab: str, steps: list[Step], mode: str, device_count: int) -> str:
        build_id = uuid.uuid4().hex[:12]
        report = {"build_id": build_id, "lab": lab, "state": "running", "steps": [],
                  "started": time.strftime("%H:%M:%S"), "finished": None}
        done, cancel = threading.Event(), threading.Event()
        with self._lock:
            self._reports[build_id], self._done[build_id], self._cancel[build_id] = report, done, cancel
        if mode == "new" and device_count > 0:
            self._finish(build_id, "refused",
                         reason=f"canvas is not empty ({device_count} devices): open a new empty PT file, "
                                "or use mode: apply to add to this lab")
            return build_id
        threading.Thread(target=self._work, args=(build_id, steps), daemon=True).start()
        return build_id

    def _work(self, build_id: str, steps: list[Step]) -> None:
        state = "done"
        for step in steps:
            if self._cancel[build_id].is_set():
                state = "cancelled"
                break
            result = self._run(step.js, step_timeout(step))
            entry = {"name": step.name, "count": len(step.items)}
            if not result.get("ok"):
                entry.update(ok=False, error=result.get("error", "unknown error"))
                self._append(build_id, entry)
                state = "failed"
                break
            items = result.get("value") or []
            entry.update(ok=all(i.get("ok") for i in items), items=items)
            self._append(build_id, entry)
            if not entry["ok"]:
                state = "done_with_errors"
        self._finish(build_id, state)

    def _append(self, build_id: str, entry: dict) -> None:
        with self._lock:
            self._reports[build_id]["steps"].append(entry)

    def _finish(self, build_id: str, state: str, **extra) -> None:
        with self._lock:
            self._reports[build_id].update(state=state, finished=time.strftime("%H:%M:%S"), **extra)
        self._done[build_id].set()

    def status(self, build_id: str) -> dict:
        with self._lock:
            rep = self._reports.get(build_id)
            if rep is None:
                return {"build_id": build_id, "state": "unknown"}
            return {**rep, "steps": [dict(s) for s in rep["steps"]]}

    def wait(self, build_id: str, seconds: float) -> dict:
        ev = self._done.get(build_id)
        if ev:
            ev.wait(seconds)
        return self.status(build_id)

    def cancel(self, build_id: str) -> dict:
        ev = self._cancel.get(build_id)
        if ev:
            ev.set()
        return self.status(build_id)
