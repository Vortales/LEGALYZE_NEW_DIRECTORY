"""Local, application-driven lifecycle audit for AI responses.

Only the response text selected by the chat reader is written to an answer file.
Lifecycle records contain a response id, a bounded step label and a status; they
never contain prompts, cookies, page text, user data or parser input arguments.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import queue
import re
import threading
import uuid


_STEP_RE = re.compile(r"[^a-zA-Z0-9_.-]+")
_TERMINAL_RESULTS = {"handled", "parsed", "unrecognized"}


class ResponseAudit:
    """Queue local response snapshots and app-side lifecycle transitions."""

    def __init__(self, root, *, on_event=None, stable_polls: int = 3):
        self.root = Path(root) if root else None
        self.on_event = on_event
        self.stable_polls = max(1, int(stable_polls))
        self._lock = threading.RLock()
        self._queue = queue.Queue()
        self._closed = False
        self._step = ""
        self._current = None
        self._writer = None
        if self.root is not None:
            self._writer = threading.Thread(
                target=self._write_loop, name="ResponseAuditWriter", daemon=True)
            self._writer.start()

    @staticmethod
    def _step_name(step):
        value = _STEP_RE.sub("_", str(step or "unknown")).strip("_.-")
        return (value or "unknown")[:80]

    def _emit(self, step, status, response_id=""):
        row = {
            "time": datetime.now(timezone.utc).isoformat(),
            "step": self._step_name(step),
            "status": str(status),
        }
        if response_id:
            row["response_id"] = str(response_id)
        callback = self.on_event
        if callable(callback):
            try:
                callback(row["step"], row["status"])
            except Exception:
                pass
        if self.root is not None and not self._closed:
            self._queue.put(("event", row))
        return row

    def begin_watch(self, step):
        """Start tracking one sent application request without storing its text."""
        with self._lock:
            if self._current and not self._current["terminal"]:
                old = self._current
                self._emit(old["step"], "superseded", old["id"])
            self._step = self._step_name(step)
            self._current = None
            self._emit(self._step, "watch_started")

    def observe(self, step, raw_text):
        """Record a response snapshot and infer completion from stable app polls."""
        text = str(raw_text or "")
        if not text.strip():
            return ""
        with self._lock:
            step = self._step_name(step or self._step)
            current = self._current
            if current is None or current["step"] != step or current["terminal"]:
                response_id = uuid.uuid4().hex
                current = {
                    "id": response_id, "step": step, "digest": "",
                    "stable": 0, "completed": False, "terminal": False,
                    "parse_result": "",
                }
                self._current = current
                self._emit(step, "started", response_id)
            digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
            if digest == current["digest"]:
                current["stable"] += 1
            else:
                had_snapshot = bool(current["digest"])
                current["digest"] = digest
                current["stable"] = 1
                if self.root is not None and not self._closed:
                    self._queue.put(("raw", current["id"], text))
                if had_snapshot:
                    self._emit(step, "updated", current["id"])
            if current["stable"] >= self.stable_polls and not current["completed"]:
                current["completed"] = True
                self._emit(step, "completed", current["id"])
            return current["id"]

    @property
    def current_completed(self):
        with self._lock:
            return bool(self._current and self._current["completed"])

    @property
    def current_parsed(self):
        with self._lock:
            return bool(self._current and self._current.get("parse_result")
                        in {"handled", "parsed"})

    def mark_parse_result(self, result="handled", step=""):
        """Record only a finite parser outcome, never parser diagnostics or text."""
        value = str(result or "handled")
        if value not in _TERMINAL_RESULTS:
            value = "handled"
        with self._lock:
            current = self._current
            label = self._step_name(step or (current or {}).get("step") or self._step)
            if current is None:
                return False
            if current.get("parse_result") == value:
                return True
            current["parse_result"] = value
            self._emit(label, value, current["id"])
            if value == "unrecognized":
                current["terminal"] = True
            return True

    def timeout(self, step=""):
        """Close a watch at its hard deadline, retaining any partial snapshot."""
        with self._lock:
            current = self._current
            label = self._step_name(step or (current or {}).get("step") or self._step)
            if current is None:
                self._emit(label, "timeout_no_response")
                return
            if not current["completed"]:
                self._emit(label, "partial_timeout", current["id"])
            else:
                self._emit(label, "watch_timeout", current["id"])
            current["terminal"] = True

    def _write_loop(self):
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                return
            try:
                kind = item[0]
                self.root.mkdir(parents=True, exist_ok=True)
                if kind == "event":
                    with (self.root / "response_lifecycle.jsonl").open(
                            "a", encoding="utf-8") as stream:
                        stream.write(json.dumps(item[1], ensure_ascii=False) + "\n")
                        stream.flush()
                elif kind == "raw":
                    _, response_id, text = item
                    target = self.root / f"response_{response_id}.txt"
                    temp = target.with_suffix(".txt.tmp")
                    temp.write_text(text.replace("\r\n", "\n"), encoding="utf-8")
                    temp.replace(target)
                elif kind == "barrier":
                    item[1].set()
            except Exception:
                # Diagnostics must never interfere with handling a response.
                pass
            finally:
                self._queue.task_done()

    def flush(self, timeout: float = 5.0):
        """Wait briefly for queued snapshots/events; useful at app shutdown/tests."""
        if self._writer is None or self._closed:
            return
        done = threading.Event()
        self._queue.put(("barrier", done))
        # Barrier is an in-order sentinel handled by the writer loop.
        if not done.wait(max(0.0, float(timeout))):
            return

    def close(self, timeout: float = 5.0):
        if self._writer is None or self._closed:
            return
        self.flush(timeout)
        self._closed = True
        self._queue.put(None)
        self._writer.join(max(0.0, float(timeout)))
