"""Task form dialog - add/edit tasks."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QTextEdit, QSpinBox, QPushButton, QDialogButtonBox,
)

from ..models import Task


class TaskFormDialog(QDialog):
    """Dialog to add or edit a task."""

    def __init__(self, parent=None, task: Task | None = None):
        super().__init__(parent)
        self._task = task
        self._editing = task is not None

        self.setWindowTitle("\u7f16\u8f91\u4efb\u52a1" if self._editing else "\u6dfb\u52a0\u4efb\u52a1")
        self.setMinimumWidth(500)
        self.setMinimumHeight(400)

        layout = QVBoxLayout(self)

        # Title
        layout.addWidget(QLabel("\u4efb\u52a1\u6807\u9898:"))
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("\u4f8b\u5982\uff1a\u5b9e\u73b0\u7528\u6237\u8ba4\u8bc1\u6a21\u5757")
        layout.addWidget(self._title_edit)

        # Prompt
        layout.addWidget(QLabel("Prompt:"))
        self._prompt_edit = QTextEdit()
        self._prompt_edit.setPlaceholderText("\u8be6\u7ec6\u63cf\u8ff0\u4efb\u52a1\u5185\u5bb9...")
        layout.addWidget(self._prompt_edit)

        # Priority
        prio_layout = QHBoxLayout()
        prio_layout.addWidget(QLabel("\u4f18\u5148\u7ea7:"))
        self._priority_spin = QSpinBox()
        self._priority_spin.setRange(0, 100)
        self._priority_spin.setValue(0)
        prio_layout.addWidget(self._priority_spin)
        prio_layout.addStretch()
        layout.addLayout(prio_layout)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # Fill existing data
        if self._editing and task:
            self._title_edit.setText(task.title)
            self._prompt_edit.setPlainText(task.prompt)
            self._priority_spin.setValue(task.priority)

    def _validate_and_accept(self):
        if not self._title_edit.text().strip():
            self._title_edit.setFocus()
            return
        if not self._prompt_edit.toPlainText().strip():
            self._prompt_edit.setFocus()
            return
        self.accept()

    def get_data(self) -> dict:
        return {
            "title": self._title_edit.text().strip(),
            "prompt": self._prompt_edit.toPlainText().strip(),
            "priority": self._priority_spin.value(),
        }
