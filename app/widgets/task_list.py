"""Task list widget - left panel showing all tasks."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QVBoxLayout, QWidget, QLabel

from ..database import Database
from ..models import Task


class TaskListWidget(QWidget):
    """Left panel: scrollable task list with status icons."""

    task_selected = Signal(int)  # task_id

    def __init__(self, parent=None):
        super().__init__(parent)
        self._db = Database()
        self._task_ids: list[int] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        header = QLabel("\u4efb\u52a1\u5217\u8868")
        header.setObjectName("panelHeader")
        layout.addWidget(header)

        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_row_changed)
        layout.addWidget(self._list)

    def refresh(self):
        """Reload tasks from DB and repopulate the list."""
        self._list.blockSignals(True)
        current_id = self.selected_task_id()
        self._list.clear()
        self._task_ids.clear()

        tasks = self._db.get_all_tasks()
        restore_row = -1
        for i, task in enumerate(tasks):
            item = QListWidgetItem(f"{task.status_icon}  #{task.id}  {task.title}")
            item.setData(256, task.id)  # Qt.UserRole = 256
            self._apply_status_style(item, task.status)
            self._list.addItem(item)
            self._task_ids.append(task.id)
            if task.id == current_id:
                restore_row = i

        self._list.blockSignals(False)
        if restore_row >= 0:
            self._list.setCurrentRow(restore_row)

    def select_task(self, task_id: int):
        """Programmatically select a task by ID."""
        for i, tid in enumerate(self._task_ids):
            if tid == task_id:
                self._list.setCurrentRow(i)
                return

    def selected_task_id(self) -> int | None:
        row = self._list.currentRow()
        if 0 <= row < len(self._task_ids):
            return self._task_ids[row]
        return None

    def _on_row_changed(self, row: int):
        if 0 <= row < len(self._task_ids):
            self.task_selected.emit(self._task_ids[row])

    def _apply_status_style(self, item: QListWidgetItem, status: str):
        from PySide6.QtGui import QColor
        colors = {
            "pending": QColor("#888888"),
            "running": QColor("#4A9EFF"),
            "done": QColor("#4CAF50"),
            "failed": QColor("#F44336"),
            "cancelled": QColor("#FF9800"),
        }
        color = colors.get(status, QColor("#888888"))
        item.setForeground(color)
