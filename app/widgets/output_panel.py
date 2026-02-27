"""Output panel - real-time streaming output display."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QTextBrowser


class OutputPanel(QWidget):
    """Right panel: real-time Claude output with rich formatting."""

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        header = QLabel("\u5b9e\u65f6\u8f93\u51fa")
        header.setObjectName("panelHeader")
        layout.addWidget(header)

        self._browser = QTextBrowser()
        self._browser.setOpenExternalLinks(False)
        self._browser.setObjectName("outputBrowser")
        layout.addWidget(self._browser)

        self._html_parts: list[str] = []

    def clear(self):
        self._html_parts.clear()
        self._browser.clear()

    def append_turn(self, turn: int, input_tokens: int, output_tokens: int):
        tok_info = ""
        if input_tokens or output_tokens:
            tok_info = f"&nbsp;&nbsp;(input: {input_tokens:,} / output: {output_tokens:,} tokens)"
        html = (
            f'<div style="color:#4A9EFF; margin-top:8px; font-weight:bold;">'
            f'\u2500\u2500 \u7b2c {turn} \u8f6e \u2500\u2500{tok_info}</div>'
        )
        self._append_html(html)

    def append_text(self, text: str):
        escaped = _esc(text)
        # Preserve newlines
        escaped = escaped.replace("\n", "<br>")
        self._append_html(f'<span style="color:#D4D4D4;">{escaped}</span>')

    def append_tool(self, name: str, detail: str):
        color = _tool_color(name)
        detail_esc = _esc(detail)
        html = (
            f'<div style="margin:2px 0;">'
            f'<span style="color:{color}; font-weight:bold;">[{_esc(name)}]</span>'
            f'&nbsp;<span style="color:#AAAAAA;">{detail_esc}</span>'
            f'</div>'
        )
        self._append_html(html)

    def append_error(self, text: str):
        html = f'<div style="color:#F44336; font-weight:bold;">{_esc(text)}</div>'
        self._append_html(html)

    def append_info(self, text: str):
        html = f'<div style="color:#888888;">{_esc(text)}</div>'
        self._append_html(html)

    def _append_html(self, html: str):
        self._browser.moveCursor(QTextCursor.MoveOperation.End)
        self._browser.insertHtml(html)
        # Auto-scroll to bottom
        scrollbar = self._browser.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _tool_color(name: str) -> str:
    colors = {
        "Read": "#81C784",
        "read_file": "#81C784",
        "Write": "#FFB74D",
        "write_file": "#FFB74D",
        "Edit": "#FFB74D",
        "Bash": "#CE93D8",
        "run_command": "#CE93D8",
        "Glob": "#4FC3F7",
        "Grep": "#4FC3F7",
    }
    return colors.get(name, "#90A4AE")
