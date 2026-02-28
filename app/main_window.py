"""Main window for AiAutorun desktop application."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QMainWindow, QSplitter, QWidget, QVBoxLayout,
    QToolBar, QStatusBar, QMessageBox, QLabel, QFileDialog,
)

from .config import APP_NAME, WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT
from .database import Database
from .claude_runner import ClaudeRunner
from .widgets.task_list import TaskListWidget
from .widgets.task_form import TaskFormDialog
from .widgets.task_detail import TaskDetailWidget
from .widgets.output_panel import OutputPanel
from .widgets.result_panel import ResultPanel
from .widgets.file_import import FileImportDialog


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._db = Database()
        self._db.connect()
        self._runner = ClaudeRunner(self)

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        self._setup_ui()
        self._setup_menubar()
        self._setup_toolbar()
        self._setup_statusbar()
        self._connect_signals()

        self._task_list.refresh()
        self._update_statusbar()

    # ── UI Setup ──

    def _setup_ui(self):
        # Main splitter: left | right
        main_splitter = QSplitter(Qt.Horizontal)
        self.setCentralWidget(main_splitter)

        # Left panel: task list + task detail
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(4, 4, 4, 4)

        left_splitter = QSplitter(Qt.Vertical)
        self._task_list = TaskListWidget()
        self._task_detail = TaskDetailWidget()
        left_splitter.addWidget(self._task_list)
        left_splitter.addWidget(self._task_detail)
        left_splitter.setStretchFactor(0, 6)
        left_splitter.setStretchFactor(1, 4)
        left_layout.addWidget(left_splitter)

        # Right panel: output + result
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(4, 4, 4, 4)

        right_splitter = QSplitter(Qt.Vertical)
        self._output_panel = OutputPanel()
        self._result_panel = ResultPanel()
        right_splitter.addWidget(self._output_panel)
        right_splitter.addWidget(self._result_panel)
        right_splitter.setStretchFactor(0, 7)
        right_splitter.setStretchFactor(1, 3)
        right_layout.addWidget(right_splitter)

        main_splitter.addWidget(left_widget)
        main_splitter.addWidget(right_widget)
        main_splitter.setStretchFactor(0, 35)
        main_splitter.setStretchFactor(1, 65)

    def _setup_menubar(self):
        menubar = self.menuBar()

        # File menu
        file_menu = menubar.addMenu("\u6587\u4ef6(&F)")

        workdir_action = QAction("\u8bbe\u7f6e\u5de5\u4f5c\u76ee\u5f55(&W)...", self)
        workdir_action.triggered.connect(self._on_set_workdir)
        file_menu.addAction(workdir_action)

        import_action = QAction("\u5bfc\u5165\u6587\u4ef6(&I)...", self)
        import_action.triggered.connect(self._on_import_file)
        file_menu.addAction(import_action)

        file_menu.addSeparator()

        clear_action = QAction("清除所有任务(&C)", self)
        clear_action.triggered.connect(self._on_clear_all_tasks)
        file_menu.addAction(clear_action)

        file_menu.addSeparator()

        exit_action = QAction("\u9000\u51fa(&Q)", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # Run menu
        run_menu = menubar.addMenu("\u8fd0\u884c(&R)")

        self._start_action = QAction("\u542f\u52a8\u5faa\u73af(&S)", self)
        self._start_action.triggered.connect(self._on_start_loop)
        run_menu.addAction(self._start_action)

        self._stop_action = QAction("\u505c\u6b62(&T)", self)
        self._stop_action.setEnabled(False)
        self._stop_action.triggered.connect(self._on_stop)
        run_menu.addAction(self._stop_action)

        # Help menu
        help_menu = menubar.addMenu("\u5e2e\u52a9(&H)")
        about_action = QAction("\u5173\u4e8e(&A)", self)
        about_action.triggered.connect(self._on_about)
        help_menu.addAction(about_action)

    def _setup_toolbar(self):
        toolbar = QToolBar("\u5de5\u5177\u680f")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        self._btn_add = QAction("+ \u6dfb\u52a0", self)
        self._btn_add.triggered.connect(self._on_add_task)
        toolbar.addAction(self._btn_add)

        self._btn_import = QAction("\u5bfc\u5165", self)
        self._btn_import.triggered.connect(self._on_import_file)
        toolbar.addAction(self._btn_import)

        toolbar.addSeparator()

        self._btn_start = QAction("\u25b6 \u542f\u52a8", self)
        self._btn_start.triggered.connect(self._on_start_loop)
        toolbar.addAction(self._btn_start)

        self._btn_stop = QAction("\u23f9 \u505c\u6b62", self)
        self._btn_stop.setEnabled(False)
        self._btn_stop.triggered.connect(self._on_stop)
        toolbar.addAction(self._btn_stop)

        toolbar.addSeparator()

        # Work directory display
        self._btn_workdir = QAction("\u7f16\u8f91\u8def\u5f84", self)
        self._btn_workdir.triggered.connect(self._on_set_workdir)
        toolbar.addAction(self._btn_workdir)

        self._workdir_label = QLabel()
        self._workdir_label.setObjectName("workdirLabel")
        self._workdir_label.setToolTip("Claude CLI \u5de5\u4f5c\u76ee\u5f55\uff08\u4ee3\u7801\u8f93\u51fa\u4f4d\u7f6e\uff09")
        self._update_workdir_label()
        toolbar.addWidget(self._workdir_label)

        toolbar.addSeparator()

        # Iteration progress label (hidden when not iterating)
        self._iter_label = QLabel("")
        self._iter_label.setObjectName("workdirLabel")
        self._iter_label.setVisible(False)
        toolbar.addWidget(self._iter_label)

        # Status indicator
        self._status_indicator = QLabel("  \u25cf \u5c31\u7eea")
        self._status_indicator.setObjectName("statusIndicator")
        toolbar.addWidget(self._status_indicator)

    def _setup_statusbar(self):
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)
        self._status_label = QLabel("\u5c31\u7eea")
        self._stats_label = QLabel("")
        self._statusbar.addWidget(self._status_label, 1)
        self._statusbar.addPermanentWidget(self._stats_label)

    # ── Signal connections ──

    def _connect_signals(self):
        # Task list
        self._task_list.task_selected.connect(self._on_task_selected)

        # Task detail actions
        self._task_detail.edit_requested.connect(self._on_edit_task)
        self._task_detail.delete_requested.connect(self._on_delete_task)
        self._task_detail.run_requested.connect(self._on_run_single_task)

        # Runner signals
        self._runner.turn_started.connect(self._on_turn_started)
        self._runner.text_received.connect(self._on_text_received)
        self._runner.tool_called.connect(self._on_tool_called)
        self._runner.task_started.connect(self._on_task_started)
        self._runner.task_completed.connect(self._on_task_completed)
        self._runner.task_failed.connect(self._on_task_failed)
        self._runner.status_changed.connect(self._on_status_changed)
        self._runner.loop_waiting.connect(self._on_loop_waiting)
        self._runner.iteration_progress.connect(self._on_iteration_progress)

    # ── Slots: Task management ──

    def _on_task_selected(self, task_id: int):
        self._task_detail.show_task(task_id)

    def _on_add_task(self):
        dlg = TaskFormDialog(self)
        if dlg.exec() == TaskFormDialog.Accepted:
            data = dlg.get_data()
            self._db.add_task(data["title"], data["prompt"], data["priority"],
                             data.get("max_iterations", 1))
            self._task_list.refresh()
            self._update_statusbar()

    def _on_edit_task(self, task_id: int):
        task = self._db.get_task(task_id)
        if not task:
            return
        dlg = TaskFormDialog(self, task)
        if dlg.exec() == TaskFormDialog.Accepted:
            data = dlg.get_data()
            self._db.update_task(task_id, **data)
            self._task_list.refresh()
            self._task_detail.show_task(task_id)
            self._update_statusbar()

    def _on_delete_task(self, task_id: int):
        reply = QMessageBox.question(
            self, "\u786e\u8ba4\u5220\u9664",
            f"\u786e\u5b9a\u8981\u5220\u9664\u4efb\u52a1 #{task_id} \u5417\uff1f",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self._db.delete_task(task_id)
            self._task_detail.clear()
            self._task_list.refresh()
            self._update_statusbar()

    def _on_run_single_task(self, task_id: int):
        if self._runner.is_running:
            QMessageBox.warning(self, "\u63d0\u793a", "\u5df2\u6709\u4efb\u52a1\u5728\u8fd0\u884c\u4e2d")
            return
        task = self._db.get_task(task_id)
        if not task:
            return
        # Reset status to pending if needed
        if task.status in ("failed", "cancelled"):
            self._db.update_task(task_id, status="pending", error=None)
            task = self._db.get_task(task_id)
        self._output_panel.clear()
        self._result_panel.clear()
        self._runner.start_task(task)

    def _on_import_file(self):
        dlg = FileImportDialog(self)
        if dlg.exec() == FileImportDialog.Accepted:
            tasks = dlg.get_tasks()
            batch = [(title, prompt, 0) for title, prompt in tasks]
            self._db.add_tasks_batch(batch)
            self._task_list.refresh()
            self._update_statusbar()
            self._status_label.setText(f"\u5df2\u5bfc\u5165 {len(batch)} \u4e2a\u4efb\u52a1")

    def _on_clear_all_tasks(self):
        """Clear all tasks from the database."""
        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self,
            "确认清除",
            "确定要清除所有任务吗？此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._db.clear_all_tasks()
            self._task_list.refresh()
            self._task_detail.clear()
            self._output_panel.clear()
            self._result_panel.clear()
            self._update_statusbar()
            self._status_label.setText("已清除所有任务")

    # ── Slots: Work directory ──

    def _on_set_workdir(self):
        current = self._runner.work_dir
        path = QFileDialog.getExistingDirectory(
            self, "\u9009\u62e9\u5de5\u4f5c\u76ee\u5f55\uff08\u4ee3\u7801\u8f93\u51fa\u4f4d\u7f6e\uff09", current
        )
        if path:
            self._runner.set_work_dir(path)
            self._update_workdir_label()
            self._status_label.setText(f"\u5de5\u4f5c\u76ee\u5f55\u5df2\u8bbe\u7f6e\u4e3a: {path}")

    def _update_workdir_label(self):
        path = self._runner.work_dir
        # Truncate display if too long
        display = path
        if len(display) > 50:
            display = "..." + display[-47:]
        self._workdir_label.setText(f"  \u5de5\u4f5c\u76ee\u5f55: {display}  ")
        self._workdir_label.setToolTip(f"Claude CLI \u5de5\u4f5c\u76ee\u5f55: {path}")

    # ── Slots: Run control ──

    def _on_start_loop(self):
        if self._runner.is_running:
            return
        self._output_panel.clear()
        self._result_panel.clear()
        self._runner.start_loop()

    def _on_stop(self):
        self._runner.stop()

    # ── Slots: Runner signals ──

    def _on_task_started(self, task_id: int):
        self._output_panel.clear()
        self._result_panel.clear()
        self._output_panel.append_info(f"\u5f00\u59cb\u6267\u884c\u4efb\u52a1 #{task_id}...")
        self._task_list.refresh()
        self._task_list.select_task(task_id)
        self._task_detail.show_task(task_id)

    def _on_turn_started(self, turn: int, input_tok: int, output_tok: int):
        self._output_panel.append_turn(turn, input_tok, output_tok)

    def _on_text_received(self, text: str):
        self._output_panel.append_text(text)

    def _on_tool_called(self, name: str, detail: str):
        self._output_panel.append_tool(name, detail)

    def _on_iteration_progress(self, current: int, max_iter: int):
        self._iter_label.setText(f"  \u8fed\u4ee3 {current}/{max_iter}  ")
        self._iter_label.setVisible(True)

    def _on_task_completed(self, task_id: int, result_info: dict):
        self._iter_label.setVisible(False)
        self._result_panel.show_result(result_info)
        self._output_panel.append_info(f"\n\u4efb\u52a1 #{task_id} \u5b8c\u6210!")
        self._task_list.refresh()
        self._task_detail.show_task(task_id)
        self._update_statusbar()

    def _on_task_failed(self, task_id: int, error: str):
        self._iter_label.setVisible(False)
        self._result_panel.show_error(error)
        self._output_panel.append_error(f"\u4efb\u52a1 #{task_id} \u5931\u8d25: {error[:200]}")
        self._task_list.refresh()
        self._task_detail.show_task(task_id)
        self._update_statusbar()

    def _on_status_changed(self, status: str):
        labels = {
            "idle": ("  \u25cf \u5c31\u7eea", "color: #4CAF50;"),
            "running": ("  \u25cf \u8fd0\u884c\u4e2d", "color: #4A9EFF;"),
            "stopping": ("  \u25cf \u505c\u6b62\u4e2d...", "color: #FF9800;"),
        }
        text, style = labels.get(status, ("  \u25cf ?", ""))
        self._status_indicator.setText(text)
        self._status_indicator.setStyleSheet(style)

        is_running = status == "running"
        self._btn_start.setEnabled(not is_running)
        self._start_action.setEnabled(not is_running)
        self._btn_stop.setEnabled(is_running)
        self._stop_action.setEnabled(is_running)

        self._status_label.setText(text.strip())

    def _on_loop_waiting(self, seconds: int):
        self._status_label.setText(f"{seconds}\u79d2\u540e\u5f00\u59cb\u4e0b\u4e00\u4e2a\u4efb\u52a1...")

    # ── Status bar ──

    def _update_statusbar(self):
        stats = self._db.get_stats()
        pending = stats.get("pending", 0)
        done = stats.get("done", 0)
        failed = stats.get("failed", 0)
        running = stats.get("running", 0)
        total = stats.get("total", 0)
        self._stats_label.setText(
            f"\u4efb\u52a1: {total} \u603b\u8ba1 | {pending} \u5f85\u5904\u7406 | {running} \u8fd0\u884c\u4e2d | "
            f"{done} \u5b8c\u6210 | {failed} \u5931\u8d25"
        )

    # ── Help ──

    def _on_about(self):
        QMessageBox.about(
            self, f"\u5173\u4e8e {APP_NAME}",
            f"<h2>{APP_NAME}</h2>"
            "<p>Claude CLI \u81ea\u52a8\u5316\u4efb\u52a1\u5faa\u73af\u5668 - \u684c\u9762\u7248</p>"
            "<p>\u4f7f\u7528 PySide6 (Qt 6) + SQLite \u6784\u5efa</p>"
        )

    def closeEvent(self, event):
        if self._runner.is_running:
            reply = QMessageBox.question(
                self, "\u786e\u8ba4\u9000\u51fa",
                "\u6709\u4efb\u52a1\u6b63\u5728\u8fd0\u884c\uff0c\u786e\u5b9a\u8981\u9000\u51fa\u5417\uff1f",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.No:
                event.ignore()
                return
            self._runner.stop()
        self._db.close()
        event.accept()
