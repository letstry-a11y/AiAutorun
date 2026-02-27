"""Task detail panel - shows selected task info with action buttons."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextBrowser,
)

from ..database import Database
from ..models import Task


class TaskDetailWidget(QWidget):
    """Bottom-left panel: task details and action buttons."""

    edit_requested = Signal(int)    # task_id
    delete_requested = Signal(int)  # task_id
    run_requested = Signal(int)     # task_id

    def __init__(self, parent=None):
        super().__init__(parent)
        self._db = Database()
        self._current_task_id: int | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        header = QLabel("\u4efb\u52a1\u8be6\u60c5")
        header.setObjectName("panelHeader")
        layout.addWidget(header)

        self._info = QTextBrowser()
        self._info.setOpenExternalLinks(False)
        layout.addWidget(self._info)

        # Action buttons
        btn_layout = QHBoxLayout()
        self._btn_edit = QPushButton("\u7f16\u8f91")
        self._btn_delete = QPushButton("\u5220\u9664")
        self._btn_run = QPushButton("\u8fd0\u884c")

        self._btn_edit.clicked.connect(lambda: self._emit_if_selected(self.edit_requested))
        self._btn_delete.clicked.connect(lambda: self._emit_if_selected(self.delete_requested))
        self._btn_run.clicked.connect(lambda: self._emit_if_selected(self.run_requested))

        self._btn_run.setObjectName("runButton")

        btn_layout.addWidget(self._btn_edit)
        btn_layout.addWidget(self._btn_delete)
        btn_layout.addStretch()
        btn_layout.addWidget(self._btn_run)
        layout.addLayout(btn_layout)

        self._set_buttons_enabled(False)

    def show_task(self, task_id: int):
        self._current_task_id = task_id
        task = self._db.get_task(task_id)
        if not task:
            self._info.setHtml("<i>\u4efb\u52a1\u4e0d\u5b58\u5728</i>")
            self._set_buttons_enabled(False)
            return

        self._set_buttons_enabled(True)
        can_run = task.status in ("pending", "failed", "cancelled")
        can_edit = task.status != "running"
        self._btn_run.setEnabled(can_run)
        self._btn_edit.setEnabled(can_edit)
        self._btn_delete.setEnabled(can_edit)

        html = f"""
        <b>\u6807\u9898:</b> {_esc(task.title)}<br>
        <b>\u72b6\u6001:</b> {task.status_icon} {task.status_label}<br>
        <b>\u4f18\u5148\u7ea7:</b> {task.priority}<br>
        <b>\u521b\u5efa\u65f6\u95f4:</b> {task.created_at}<br>
        """
        if task.started_at:
            html += f"<b>\u5f00\u59cb\u65f6\u95f4:</b> {task.started_at}<br>"
        if task.completed_at:
            html += f"<b>\u5b8c\u6210\u65f6\u95f4:</b> {task.completed_at}<br>"
        html += f"<hr><b>Prompt:</b><br><pre>{_esc(task.prompt)}</pre>"

        if task.error:
            html += f"<hr><b>\u9519\u8bef:</b><br><pre style='color:red'>{_esc(task.error[:500])}</pre>"

        self._info.setHtml(html)

    def clear(self):
        self._current_task_id = None
        self._info.setHtml("")
        self._set_buttons_enabled(False)

    def _set_buttons_enabled(self, enabled: bool):
        self._btn_edit.setEnabled(enabled)
        self._btn_delete.setEnabled(enabled)
        self._btn_run.setEnabled(enabled)

    def _emit_if_selected(self, signal):
        if self._current_task_id is not None:
            signal.emit(self._current_task_id)


def _esc(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
