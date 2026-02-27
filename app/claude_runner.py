"""ClaudeRunner: QProcess-based Claude CLI executor with stream-json parsing."""

import json
import os
import time
from datetime import datetime

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from .config import (
    CLAUDE_CMD,
    CLAUDE_ARGS,
    LOG_DIR,
    MAX_TASK_TIMEOUT_SEC,
    PAUSE_BETWEEN_TASKS_SEC,
    ROOT_DIR,
)
from .database import Database
from .models import Task


class ClaudeRunner(QObject):
    """Manages Claude CLI subprocess via QProcess with stream-json parsing."""

    # Signals
    turn_started = Signal(int, int, int)          # turn_number, input_tokens, output_tokens
    text_received = Signal(str)                    # text fragment
    tool_called = Signal(str, str)                 # tool_name, detail
    task_started = Signal(int)                     # task_id
    task_completed = Signal(int, dict)             # task_id, result_info
    task_failed = Signal(int, str)                 # task_id, error
    status_changed = Signal(str)                   # idle / running / stopping
    loop_waiting = Signal(int)                     # seconds until next task

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process: QProcess | None = None
        self._current_task: Task | None = None
        self._db = Database()
        self._status = "idle"
        self._loop_mode = False
        self._stop_requested = False
        self._work_dir: str = self._db.get_setting("work_dir", ROOT_DIR)

        # Stream parsing state
        self._buffer = ""
        self._current_tool = ""
        self._tool_input_json = ""
        self._turn_count = 0
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        self._result_text = ""
        self._start_time = 0.0

        # Timeout timer
        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

        # Loop pause timer
        self._loop_timer = QTimer(self)
        self._loop_timer.setSingleShot(True)
        self._loop_timer.timeout.connect(self._run_next_in_loop)

        # Ensure log directory exists
        os.makedirs(LOG_DIR, exist_ok=True)

    @property
    def status(self) -> str:
        return self._status

    @property
    def is_running(self) -> bool:
        return self._status == "running"

    @property
    def current_task(self) -> Task | None:
        return self._current_task

    @property
    def work_dir(self) -> str:
        return self._work_dir

    def set_work_dir(self, path: str):
        self._work_dir = path
        self._db.set_setting("work_dir", path)

    def _set_status(self, status: str):
        self._status = status
        self.status_changed.emit(status)

    # ── Public API ──

    def start_task(self, task: Task):
        """Start executing a single task."""
        if self.is_running:
            return
        self._stop_requested = False
        self._launch_task(task)

    def start_loop(self):
        """Start auto-loop mode: run pending tasks one by one."""
        if self.is_running:
            return
        self._loop_mode = True
        self._stop_requested = False
        self._run_next_in_loop()

    def stop(self):
        """Request stop. Kills current process if running."""
        self._stop_requested = True
        self._loop_mode = False
        self._loop_timer.stop()
        if self._process and self._process.state() != QProcess.NotRunning:
            self._set_status("stopping")
            self._process.kill()
        else:
            self._set_status("idle")

    # ── Internal: launch ──

    def _launch_task(self, task: Task):
        self._current_task = task
        self._reset_parse_state()
        self._set_status("running")

        # Update DB
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._db.update_task(task.id, status="running", started_at=now)
        self.task_started.emit(task.id)

        # Build command
        prompt = task.prompt
        args = ["-p", prompt] + CLAUDE_ARGS

        # Setup QProcess
        self._process = QProcess(self)
        self._process.setWorkingDirectory(self._work_dir)

        # Remove CLAUDECODE env var to avoid nested session detection
        env = QProcess.systemEnvironment()
        env = [e for e in env if not e.startswith("CLAUDECODE=")]
        self._process.setEnvironment(env)

        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)

        self._start_time = time.time()
        self._timeout_timer.start(MAX_TASK_TIMEOUT_SEC * 1000)

        self._process.start(CLAUDE_CMD, args)

    def _reset_parse_state(self):
        self._buffer = ""
        self._current_tool = ""
        self._tool_input_json = ""
        self._turn_count = 0
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        self._result_text = ""

    # ── Stream parsing ──

    def _on_stdout(self):
        if not self._process:
            return
        data = self._process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        self._buffer += data

        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            self._parse_line(line)

    def _on_stderr(self):
        if not self._process:
            return
        data = self._process.readAllStandardError().data().decode("utf-8", errors="replace")
        # Stderr is informational, emit as text
        if data.strip():
            self.text_received.emit(f"[stderr] {data.strip()}")

    def _parse_line(self, line: str):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            self.text_received.emit(line)
            return

        etype = event.get("type", "")

        if etype == "assistant" and "message" in event:
            self._turn_count += 1
            usage = event.get("message", {}).get("usage", {})
            input_tok = usage.get("input_tokens", 0)
            output_tok = usage.get("output_tokens", 0)
            self._total_input_tokens += input_tok
            self._total_output_tokens += output_tok
            self.turn_started.emit(self._turn_count, input_tok, output_tok)

        elif etype == "content_block_start":
            cb = event.get("content_block", {})
            if cb.get("type") == "tool_use":
                self._current_tool = cb.get("name", "?")
                self._tool_input_json = ""
            elif cb.get("type") == "text":
                self._current_tool = ""

        elif etype == "content_block_delta":
            delta = event.get("delta", {})
            dtype = delta.get("type", "")

            if dtype == "text_delta":
                text = delta.get("text", "")
                self._result_text += text
                self.text_received.emit(text)

            elif dtype == "input_json_delta":
                self._tool_input_json += delta.get("partial_json", "")

        elif etype == "content_block_stop":
            if self._current_tool and self._tool_input_json:
                self._emit_tool_info()
                self._current_tool = ""
                self._tool_input_json = ""

        elif etype == "result":
            self._handle_result_event(event)

    def _emit_tool_info(self):
        name = self._current_tool
        try:
            inp = json.loads(self._tool_input_json)
        except json.JSONDecodeError:
            self.tool_called.emit(name, "")
            return

        if name in ("Read", "read_file"):
            detail = inp.get("file_path", inp.get("path", "?"))
        elif name in ("Write", "write_file"):
            fp = inp.get("file_path", inp.get("path", "?"))
            content = inp.get("content", "")
            detail = f"{fp} ({len(content)} chars)"
        elif name == "Edit":
            detail = inp.get("file_path", "?")
        elif name in ("Bash", "run_command"):
            detail = inp.get("command", "")[:120]
        elif name == "Glob":
            detail = inp.get("pattern", "?")
        elif name == "Grep":
            detail = inp.get("pattern", "?")
        else:
            detail = ""

        self.tool_called.emit(name, detail)

    def _handle_result_event(self, event: dict):
        self._result_text = event.get("result", self._result_text)
        cost = event.get("cost_usd", 0)
        duration = event.get("duration_ms", 0)
        turns = event.get("num_turns", self._turn_count)

        usage = event.get("usage", {})
        if usage:
            self._total_input_tokens = usage.get("input_tokens", self._total_input_tokens)
            self._total_output_tokens = usage.get("output_tokens", self._total_output_tokens)

        # Store for _on_finished
        self._last_result = {
            "result": self._result_text[:5000],
            "cost_usd": cost,
            "duration_ms": duration,
            "num_turns": turns,
            "input_tokens": self._total_input_tokens,
            "output_tokens": self._total_output_tokens,
        }

    # ── Process lifecycle ──

    def _on_finished(self, exit_code: int, exit_status):
        self._timeout_timer.stop()
        task = self._current_task
        if not task:
            self._set_status("idle")
            return

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        result_info = getattr(self, "_last_result", None)

        if self._stop_requested:
            # User cancelled
            self._db.update_task(task.id, status="cancelled", completed_at=now)
            self._set_status("idle")
            self._current_task = None
            return

        if exit_code == 0 and result_info:
            self._db.update_task(
                task.id,
                status="done",
                completed_at=now,
                result=result_info.get("result"),
                cost_usd=result_info.get("cost_usd"),
                input_tokens=result_info.get("input_tokens"),
                output_tokens=result_info.get("output_tokens"),
                num_turns=result_info.get("num_turns"),
                duration_ms=result_info.get("duration_ms"),
            )
            self._save_log(task)
            self.task_completed.emit(task.id, result_info)
        else:
            error = self._result_text[:2000] if self._result_text else f"Exit code: {exit_code}"
            self._db.update_task(
                task.id, status="failed", completed_at=now, error=error
            )
            self._save_log(task)
            self.task_failed.emit(task.id, error)

        self._current_task = None
        self._last_result = None

        # Continue loop if enabled
        if self._loop_mode and not self._stop_requested:
            self._set_status("idle")
            self.loop_waiting.emit(PAUSE_BETWEEN_TASKS_SEC)
            self._loop_timer.start(PAUSE_BETWEEN_TASKS_SEC * 1000)
        else:
            self._set_status("idle")

    def _on_error(self, error):
        if error == QProcess.FailedToStart:
            task = self._current_task
            if task:
                err_msg = "Failed to start claude command. Is Claude CLI installed?"
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self._db.update_task(task.id, status="failed", completed_at=now, error=err_msg)
                self.task_failed.emit(task.id, err_msg)
                self._current_task = None
            self._set_status("idle")

    def _on_timeout(self):
        if self._process and self._process.state() != QProcess.NotRunning:
            task = self._current_task
            self._process.kill()
            if task:
                err_msg = f"Task timed out after {MAX_TASK_TIMEOUT_SEC}s"
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self._db.update_task(task.id, status="failed", completed_at=now, error=err_msg)
                self.task_failed.emit(task.id, err_msg)

    def _run_next_in_loop(self):
        if self._stop_requested:
            self._loop_mode = False
            self._set_status("idle")
            return

        task = self._db.get_next_pending()
        if task:
            self._launch_task(task)
        else:
            self._loop_mode = False
            self._set_status("idle")

    # ── Logging ──

    def _save_log(self, task: Task):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_title = "".join(c if c.isalnum() or c in "._-" else "_" for c in task.title)
        log_file = os.path.join(LOG_DIR, f"task_{task.id}_{safe_title}_{timestamp}.txt")
        try:
            with open(log_file, "w", encoding="utf-8") as f:
                f.write(f"=== Task #{task.id}: {task.title} ===\n")
                f.write(f"Time: {timestamp}\n")
                f.write(f"Prompt:\n{task.prompt}\n")
                f.write(f"\n{'=' * 60}\n\n")
                f.write(self._result_text or "(no output)")
        except OSError:
            pass
