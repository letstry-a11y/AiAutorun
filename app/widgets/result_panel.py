"""Result panel - completion summary display."""

from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QTextBrowser


class ResultPanel(QWidget):
    """Bottom-right panel: task completion summary."""

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        header = QLabel("\u5b8c\u6210\u6458\u8981")
        header.setObjectName("panelHeader")
        layout.addWidget(header)

        self._browser = QTextBrowser()
        self._browser.setObjectName("resultBrowser")
        layout.addWidget(self._browser)

    def clear(self):
        self._browser.clear()

    def show_result(self, result_info: dict):
        turns = result_info.get("num_turns", 0)
        input_tok = result_info.get("input_tokens", 0)
        output_tok = result_info.get("output_tokens", 0)
        total_tok = input_tok + output_tok
        cost = result_info.get("cost_usd", 0)
        duration_ms = result_info.get("duration_ms", 0)
        duration_s = duration_ms / 1000.0 if duration_ms else 0

        html = f"""
        <table style="width:100%; color:#D4D4D4;">
            <tr>
                <td style="padding:4px;"><b>\u8f6e\u6570:</b></td>
                <td style="padding:4px;">{turns}</td>
                <td style="padding:4px;"><b>Tokens:</b></td>
                <td style="padding:4px;">{total_tok:,}</td>
            </tr>
            <tr>
                <td style="padding:4px;"><b>\u8d39\u7528:</b></td>
                <td style="padding:4px; color:#4CAF50;">${cost:.4f}</td>
                <td style="padding:4px;"><b>\u8017\u65f6:</b></td>
                <td style="padding:4px;">{duration_s:.1f}s</td>
            </tr>
            <tr>
                <td style="padding:4px;"><b>Input:</b></td>
                <td style="padding:4px;">{input_tok:,}</td>
                <td style="padding:4px;"><b>Output:</b></td>
                <td style="padding:4px;">{output_tok:,}</td>
            </tr>
        </table>
        """
        self._browser.setHtml(html)

    def show_error(self, error: str):
        escaped = (
            error.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        html = f"""
        <div style="color:#F44336; padding:8px;">
            <b>\u4efb\u52a1\u5931\u8d25</b><br><br>
            <pre>{escaped[:1000]}</pre>
        </div>
        """
        self._browser.setHtml(html)
