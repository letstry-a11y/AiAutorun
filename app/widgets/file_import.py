"""File import dialog - parse .txt/.md files into tasks."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QTableWidget, QTableWidgetItem, QDialogButtonBox,
    QHeaderView, QMessageBox,
)


class FileImportDialog(QDialog):
    """Dialog to import tasks from .txt or .md files."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("\u5bfc\u5165\u4efb\u52a1\u6587\u4ef6")
        self.setMinimumWidth(700)
        self.setMinimumHeight(500)

        self._tasks: list[tuple[str, str]] = []  # (title, prompt)

        layout = QVBoxLayout(self)

        # File selection
        file_layout = QHBoxLayout()
        self._file_label = QLabel("\u672a\u9009\u62e9\u6587\u4ef6")
        btn_browse = QPushButton("\u6d4f\u89c8...")
        btn_browse.clicked.connect(self._browse_file)
        file_layout.addWidget(self._file_label, 1)
        file_layout.addWidget(btn_browse)
        layout.addLayout(file_layout)

        # Preview table
        layout.addWidget(QLabel("\u89e3\u6790\u9884\u89c8:"))
        self._table = QTableWidget()
        self._table.setColumnCount(2)
        self._table.setHorizontalHeaderLabels(["\u6807\u9898", "Prompt (\u622a\u53d6)"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self._table)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        self._ok_button = buttons.button(QDialogButtonBox.Ok)
        self._ok_button.setText(f"\u5bfc\u5165 (0)")
        self._ok_button.setEnabled(False)
        layout.addWidget(buttons)

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "\u9009\u62e9\u4efb\u52a1\u6587\u4ef6", "",
            "\u6587\u672c\u6587\u4ef6 (*.txt *.md);;All Files (*)"
        )
        if not path:
            return

        self._file_label.setText(path)
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            QMessageBox.warning(self, "\u8bfb\u53d6\u5931\u8d25", str(e))
            return

        if path.endswith(".md"):
            self._tasks = self._parse_markdown(content)
        else:
            self._tasks = self._parse_text(content)

        self._populate_table()

    def _parse_markdown(self, content: str) -> list[tuple[str, str]]:
        """Split markdown by # headings. Each heading + body = one task."""
        tasks = []
        sections = re.split(r'^(#{1,3}\s+.+)$', content, flags=re.MULTILINE)

        title = None
        body_parts = []

        for part in sections:
            if re.match(r'^#{1,3}\s+', part):
                # Save previous section
                if title and body_parts:
                    tasks.append((title, "\n".join(body_parts).strip()))
                title = re.sub(r'^#{1,3}\s+', '', part).strip()
                body_parts = []
            else:
                if title is not None:
                    body_parts.append(part)

        # Last section
        if title and body_parts:
            tasks.append((title, "\n".join(body_parts).strip()))

        # If no headings found, treat entire file as one task
        if not tasks and content.strip():
            first_line = content.strip().split("\n")[0][:60]
            tasks.append((first_line, content.strip()))

        return tasks

    def _parse_text(self, content: str) -> list[tuple[str, str]]:
        """Split text by === or --- separators, or by double newlines."""
        # Try separator-based splitting first
        if "===" in content or "---" in content:
            parts = re.split(r'\n\s*(?:={3,}|-{3,})\s*\n', content)
        else:
            # Split by double newlines
            parts = re.split(r'\n\s*\n', content)

        tasks = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            lines = part.split("\n")
            title = lines[0].strip()[:80]
            prompt = part
            tasks.append((title, prompt))

        return tasks

    def _populate_table(self):
        self._table.setRowCount(len(self._tasks))
        for i, (title, prompt) in enumerate(self._tasks):
            self._table.setItem(i, 0, QTableWidgetItem(title))
            preview = prompt[:200].replace("\n", " ")
            self._table.setItem(i, 1, QTableWidgetItem(preview))

        count = len(self._tasks)
        self._ok_button.setText(f"\u5bfc\u5165 ({count})")
        self._ok_button.setEnabled(count > 0)

    def _on_accept(self):
        if self._tasks:
            self.accept()

    def get_tasks(self) -> list[tuple[str, str]]:
        """Return parsed tasks as [(title, prompt), ...]."""
        return self._tasks
