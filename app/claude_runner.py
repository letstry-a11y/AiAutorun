"""ClaudeRunner: subprocess-based Claude CLI executor with stream-json parsing."""

import json
import os
import queue
import subprocess
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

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
    """Manages Claude CLI subprocess via subprocess + thread with stream-json parsing."""

    # Signals
    turn_started = Signal(int, int, int)      # turn_number, input_tokens, output_tokens
    text_received = Signal(str)               # text fragment
    tool_called = Signal(str, str)            # tool_name, detail
    task_started = Signal(int)               # task_id
    task_completed = Signal(int, dict)        # task_id, result_info
    task_failed = Signal(int, str)            # task_id, error
    task_skipped = Signal(int)                # task_id
    status_changed = Signal(str)              # idle / running / stopping
    loop_waiting = Signal(int)               # seconds until next task
    iteration_progress = Signal(int, int)    # current_iter, max_iter

    _MAX_CONTEXT_RETRIES = 3   # 上下文超限最多自动恢复次数

    _CONTEXT_COMPACT_PROMPT = (
        "上一次执行因上下文超出限制而中断。以下是中断前已完成的部分输出：\n\n"
        "{partial_result}\n\n"
        "---\n"
        "请继续完成剩余任务。只需处理尚未完成的部分，不要重复已完成的工作。\n"
        "如果所有工作均已完成，请在回复末尾单独一行输出 [DONE]。"
    )

    _CONTEXT_LIMIT_KEYWORDS = [
        "context window",
        "context limit",
        "context_window",
        "maximum context",
        "token limit",
        "too many tokens",
        "prompt is too long",
        "exceeds the maximum",
    ]

    _ITERATION_PROMPT = (
        "以下是你上一轮的输出结果：\n\n"
        "{last_result}\n\n"
        "---\n"
        "请按以下步骤继续工作：\n\n"
        "1. **审查代码**：检查当前工作目录中的代码，找出可以改进的地方（性能、可读性、健壮性、边界情况等）。\n"
        "2. **优化代码**：如有改进空间，直接修改代码文件，并在回复中输出修改后的完整代码。\n"
        "3. **运行测试**：执行项目中所有测试用例，确保修改后代码仍然正确。若测试失败，修复问题直到全部通过。\n"
        "4. **给出结论**：\n"
        "   - 如果做了改进，输出完整的最终代码，并简要说明改进了什么、测试结果如何。\n"
        "   - 如果代码已经足够好、无需进一步优化，输出当前完整代码，并在回复末尾单独一行输出 [DONE]。"
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._proc: subprocess.Popen | None = None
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
        self._last_result: dict | None = None

        # Iteration state
        self._current_iteration: int = 1
        self._max_iterations: int = 1

        # Context limit recovery state
        self._context_limit_hit: bool = False
        self._context_retries: int = 0

        # Thread-safe queue: reader thread → main thread
        self._line_queue: queue.Queue = queue.Queue()

        # Timer to drain queue in main (Qt) thread
        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(50)
        self._drain_timer.timeout.connect(self._drain_queue)

        # Timeout timer
        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

        # Loop pause timer
        self._loop_timer = QTimer(self)
        self._loop_timer.setSingleShot(True)
        self._loop_timer.timeout.connect(self._run_next_in_loop)

        os.makedirs(LOG_DIR, exist_ok=True)

    # ── Properties ──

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
        if self.is_running:
            return
        self._stop_requested = False
        self._launch_task(task)

    def start_loop(self):
        if self.is_running:
            return
        self._loop_mode = True
        self._stop_requested = False
        self._run_next_in_loop()

    def stop(self):
        self._stop_requested = True
        self._loop_mode = False
        self._loop_timer.stop()
        if self._proc and self._proc.poll() is None:
            self._set_status("stopping")
            self._proc.kill()
        else:
            self._set_status("idle")

    # ── Internal: launch ──

    def _launch_task(self, task: Task):
        # Check if prompt is empty
        if not task.prompt or not task.prompt.strip():
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._db.update_task(task.id, status="cancelled", completed_at=now)
            self.task_skipped.emit(task.id)
            if self._loop_mode:
                self._run_next_in_loop()
            return

        self._current_task = task
        self._current_iteration = 1
        self._max_iterations = task.max_iterations
        self._context_retries = 0   # 新任务重置恢复计数
        self._reset_parse_state()
        self._set_status("running")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._db.update_task(task.id, status="running", started_at=now)
        self.task_started.emit(task.id)
        if self._max_iterations > 1:
            self.iteration_progress.emit(1, self._max_iterations)

        work_dir = self._work_dir if os.path.isdir(self._work_dir) else ROOT_DIR

        # Process prompt: escape lines starting with dash to avoid CLI argument parsing issues
        processed_prompt = task.prompt
        lines = processed_prompt.split('\n')
        escaped_lines = []
        for line in lines:
            # If line starts with dash (option-like), add a leading space
            if line.strip().startswith('-'):
                escaped_lines.append(' ' + line)
            else:
                escaped_lines.append(line)
        processed_prompt = '\n'.join(escaped_lines)

        cmd = [CLAUDE_CMD, "-p", processed_prompt] + CLAUDE_ARGS

        # Build clean env: remove Claude Code nested-session markers
        env = os.environ.copy()
        # Remove all CLAUDE_CODE related environment variables
        for key in list(env.keys()):
            if key.startswith("CLAUDE_CODE") or key.startswith("CLAUDECODE"):
                env.pop(key, None)

        try:
            self._proc = subprocess.Popen(
                cmd,
                cwd=work_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,   # merge stderr → stdout
                env=env,
                text=False,                 # binary mode — decode manually
            )
        except FileNotFoundError:
            err = "Failed to start claude command. Is Claude CLI installed?"
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._db.update_task(task.id, status="failed", completed_at=now, error=err)
            self.task_failed.emit(task.id, err)
            self._current_task = None
            self._set_status("idle")
            return

        self._start_time = time.time()
        self._timeout_timer.start(MAX_TASK_TIMEOUT_SEC * 1000)
        self._drain_timer.start()

        # Start background reader thread
        t = threading.Thread(target=self._reader_thread, daemon=True)
        t.start()

    def _reset_parse_state(self):
        self._buffer = ""
        self._current_tool = ""
        self._tool_input_json = ""
        self._turn_count = 0
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        self._result_text = ""
        self._last_result = None
        self._context_limit_hit = False  # 每次子进程重置检测标志

    # ── Reader thread (background) ──

    def _reader_thread(self):
        """Runs in a background thread. Reads lines and puts them in queue."""
        proc = self._proc
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                self._line_queue.put(("line", line))
        except Exception as e:
            self._line_queue.put(("error", str(e)))
        finally:
            proc.wait()
            self._line_queue.put(("done", proc.returncode))

    def _launch_iteration(self, task: Task, prompt: str):
        """Start a new subprocess for an iteration (no DB status change)."""
        self._reset_parse_state()
        work_dir = self._work_dir if os.path.isdir(self._work_dir) else ROOT_DIR

        # Process prompt: escape lines starting with dash to avoid CLI argument parsing issues
        lines = prompt.split('\n')
        escaped_lines = []
        for line in lines:
            if line.strip().startswith('-'):
                escaped_lines.append(' ' + line)
            else:
                escaped_lines.append(line)
        processed_prompt = '\n'.join(escaped_lines)

        cmd = [CLAUDE_CMD, "-p", processed_prompt] + CLAUDE_ARGS

        env = os.environ.copy()
        # Remove all CLAUDE_CODE related environment variables
        for key in list(env.keys()):
            if key.startswith("CLAUDE_CODE") or key.startswith("CLAUDECODE"):
                env.pop(key, None)

        try:
            self._proc = subprocess.Popen(
                cmd, cwd=work_dir,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=env, text=False,
            )
        except FileNotFoundError:
            err = "Failed to start claude command. Is Claude CLI installed?"
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._db.update_task(task.id, status="failed", completed_at=now, error=err)
            self.task_failed.emit(task.id, err)
            self._current_task = None
            self._set_status("idle")
            return

        self._start_time = time.time()
        self._timeout_timer.start(MAX_TASK_TIMEOUT_SEC * 1000)
        self._drain_timer.start()
        t = threading.Thread(target=self._reader_thread, daemon=True)
        t.start()

    @staticmethod
    def _is_done_signal(text: str) -> bool:
        """Return True if Claude's reply contains a [DONE] sentinel line."""
        for line in text.splitlines():
            if line.strip() == "[DONE]":
                return True
        return False

    # ── Queue drain (main Qt thread, every 50 ms) ──

    def _drain_queue(self):
        try:
            while True:
                kind, data = self._line_queue.get_nowait()
                if kind == "line":
                    if data:
                        self._parse_line(data)
                elif kind == "error":
                    self.text_received.emit(f"[读取错误] {data}")
                elif kind == "done":
                    self._drain_timer.stop()
                    self._timeout_timer.stop()
                    self._on_process_done(int(data))
                    return
        except queue.Empty:
            pass

    # ── Stream parsing ──

    def _parse_line(self, line: str):

        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            self.text_received.emit(line)
            return

        etype = event.get("type", "")

        if etype == "system":
            subtype = event.get("subtype", "")
            subtype_lower = subtype.lower()
            if "context" in subtype_lower:
                if "compressed" in subtype_lower or "compact" in subtype_lower:
                    # Claude 主动压缩了上下文，正常继续
                    self.text_received.emit(f"\n[上下文已自动压缩: {subtype}]\n")
                else:
                    # 上下文超限
                    self._context_limit_hit = True
                    self.text_received.emit(f"\n[⚠ 上下文达到限制: {subtype}]\n")
            return

        if etype == "assistant" and "message" in event:
            self._turn_count += 1
            # Extract text and tool_use directly from message content blocks
            content = event.get("message", {}).get("content", [])
            for block in content:
                btype = block.get("type", "")
                if btype == "text":
                    text = block.get("text", "")
                    if text:
                        self._result_text += text
                        self.text_received.emit(text)
                elif btype == "tool_use":
                    self._current_tool = block.get("name", "?")
                    try:
                        self._tool_input_json = json.dumps(block.get("input", {}))
                    except (TypeError, ValueError):
                        self._tool_input_json = ""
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

    @classmethod
    def _is_context_limit_text(cls, text: str) -> bool:
        """检查文本是否包含上下文超限关键词。"""
        text_lower = text.lower()
        return any(kw in text_lower for kw in cls._CONTEXT_LIMIT_KEYWORDS)

    def _handle_result_event(self, event: dict):
        result_text = event.get("result", "")
        if result_text:
            self._result_text = result_text

        # 检测 result 事件中的上下文超限
        is_error = event.get("is_error", False)
        subtype = event.get("subtype", "")
        if is_error or "context" in subtype.lower():
            if "context" in subtype.lower() or self._is_context_limit_text(result_text):
                self._context_limit_hit = True

        cost = event.get("total_cost_usd") or event.get("cost_usd", 0)
        duration = event.get("duration_ms", 0)
        turns = event.get("num_turns", self._turn_count)
        usage = event.get("usage", {})
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)
        # Emit final summary as a dedicated signal reuse (turns=0 signals it's a summary)
        # Don't emit turn_started here — result summary is shown via task_completed
        self._last_result = {
            "result": self._result_text[:5000],
            "cost_usd": cost,
            "duration_ms": duration,
            "num_turns": turns,
            "input_tokens": input_tokens + cache_read,
            "output_tokens": output_tokens,
        }

    # ── Process completion ──

    def _on_process_done(self, exit_code: int):
        task = self._current_task
        if not task:
            self._set_status("idle")
            return

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if self._stop_requested:
            self._db.update_task(task.id, status="cancelled", completed_at=now)
            self._set_status("idle")
            self._current_task = None
            return

        # ── 上下文超限：晚期检测（result_text 中的关键词） ──
        if not self._context_limit_hit and self._result_text:
            if self._is_context_limit_text(self._result_text):
                self._context_limit_hit = True

        # ── 上下文超限自动恢复 ──
        if self._context_limit_hit:
            self._context_limit_hit = False
            if self._context_retries < self._MAX_CONTEXT_RETRIES:
                self._context_retries += 1
                self.text_received.emit(
                    f"\n\n--- [上下文自动清理] 第 {self._context_retries}/{self._MAX_CONTEXT_RETRIES} 次，继续执行 ---\n"
                )
                partial = self._result_text[:3000] if self._result_text else "(无输出)"
                compact_prompt = self._CONTEXT_COMPACT_PROMPT.format(partial_result=partial)
                self._launch_iteration(task, compact_prompt)
                return
            else:
                err = f"上下文超限，已自动清理 {self._MAX_CONTEXT_RETRIES} 次仍无法完成，任务终止"
                self.text_received.emit(f"\n[⚠ {err}]\n")
                self._db.update_task(task.id, status="failed", completed_at=now, error=err)
                self._save_log(task)
                self.task_failed.emit(task.id, err)
                self._current_task = None
                self._last_result = None
                if self._loop_mode and not self._stop_requested:
                    self._set_status("idle")
                    self.loop_waiting.emit(PAUSE_BETWEEN_TASKS_SEC)
                    self._loop_timer.start(PAUSE_BETWEEN_TASKS_SEC * 1000)
                else:
                    self._set_status("idle")
                return

        if exit_code == 0 and self._last_result:
            current_result = self._last_result.get("result", "")
            done_early = self._is_done_signal(current_result)
            can_iterate = (
                self._current_iteration < self._max_iterations
                and not done_early
                and not self._stop_requested
            )

            if can_iterate:
                self._current_iteration += 1
                self.iteration_progress.emit(self._current_iteration, self._max_iterations)
                self.text_received.emit(
                    f"\n\n--- 开始第 {self._current_iteration}/{self._max_iterations} 次迭代 ---\n"
                )
                iter_prompt = self._ITERATION_PROMPT.format(
                    last_result=current_result[:4000]
                )
                self._launch_iteration(task, iter_prompt)
                return  # don't finalize yet

            if done_early:
                self.text_received.emit(
                    f"\n[Claude 认为已无需优化，第 {self._current_iteration} 轮提前结束]\n"
                )

            self._db.update_task(
                task.id,
                status="done",
                completed_at=now,
                result=self._last_result.get("result"),
                cost_usd=self._last_result.get("cost_usd"),
                input_tokens=self._last_result.get("input_tokens"),
                output_tokens=self._last_result.get("output_tokens"),
                num_turns=self._last_result.get("num_turns"),
                duration_ms=self._last_result.get("duration_ms"),
            )
            self._save_log(task)
            self.task_completed.emit(task.id, self._last_result)
        else:
            error = self._result_text[:2000] if self._result_text else f"Exit code: {exit_code}"
            self._db.update_task(task.id, status="failed", completed_at=now, error=error)
            self._save_log(task)
            self.task_failed.emit(task.id, error)

        self._current_task = None
        self._last_result = None

        if self._loop_mode and not self._stop_requested:
            self._set_status("idle")
            self.loop_waiting.emit(PAUSE_BETWEEN_TASKS_SEC)
            self._loop_timer.start(PAUSE_BETWEEN_TASKS_SEC * 1000)
        else:
            self._set_status("idle")

    def _on_timeout(self):
        if self._proc and self._proc.poll() is None:
            task = self._current_task
            self._proc.kill()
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
