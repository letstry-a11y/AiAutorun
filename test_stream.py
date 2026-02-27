"""诊断脚本：检查 claude stream-json 实际输出格式。"""

import sys
import shutil

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QApplication

CLAUDE_CMD = shutil.which("claude") or "claude"

def main():
    app = QApplication(sys.argv)
    proc = QProcess()

    line_count = 0

    def on_stdout():
        nonlocal line_count
        data = proc.readAllStandardOutput().data().decode("utf-8", errors="replace")
        for line in data.splitlines():
            line = line.strip()
            if line:
                line_count += 1
                print(f"[stdout #{line_count}] {line[:300]}")

    def on_stderr():
        data = proc.readAllStandardError().data().decode("utf-8", errors="replace")
        for line in data.splitlines():
            if line.strip():
                print(f"[stderr] {line.strip()[:200]}")

    def on_finished(exit_code, exit_status):
        print(f"\n[DONE] exit_code={exit_code}, lines_received={line_count}")
        app.quit()

    def on_error(error):
        error_names = {0: "FailedToStart", 1: "Crashed", 2: "Timedout", 3: "WriteError", 4: "ReadError", 5: "UnknownError"}
        print(f"[ERROR] {error_names.get(error, error)}")
        app.quit()

    def on_timeout():
        print("[TIMEOUT] 30s elapsed, killing process")
        proc.kill()

    proc.readyReadStandardOutput.connect(on_stdout)
    proc.readyReadStandardError.connect(on_stderr)
    proc.finished.connect(on_finished)
    proc.errorOccurred.connect(on_error)

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(on_timeout)
    timer.start(30000)

    args = ["-p", "Say hello in one sentence.", "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions"]
    print(f"[CMD] {CLAUDE_CMD} {' '.join(args)}\n")
    proc.start(CLAUDE_CMD, args)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
