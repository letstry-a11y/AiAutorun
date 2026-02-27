"""验证 claude 命令是否能被 QProcess 正常启动的测试脚本。"""

import shutil
import sys

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QApplication

def main():
    # 1. 检查 shutil.which 解析结果
    resolved = shutil.which("claude")
    if resolved:
        print(f"[OK] shutil.which('claude') => {resolved}")
    else:
        print("[FAIL] shutil.which('claude') 返回 None，请确认 claude CLI 已安装并在 PATH 中")
        sys.exit(1)

    # 2. 用 QProcess 实际启动 claude --version
    app = QApplication(sys.argv)
    proc = QProcess()
    timed_out = False

    def on_finished(exit_code, exit_status):
        stdout = proc.readAllStandardOutput().data().decode().strip()
        stderr = proc.readAllStandardError().data().decode().strip()
        if exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0:
            print(f"[OK] QProcess 启动成功，claude 版本: {stdout or stderr}")
        else:
            print(f"[FAIL] 进程退出异常 code={exit_code}")
            if stderr:
                print(f"  stderr: {stderr}")
        app.quit()

    def on_error(error):
        nonlocal timed_out
        if timed_out:
            return
        error_map = {
            QProcess.ProcessError.FailedToStart: "FailedToStart — 找不到可执行文件",
            QProcess.ProcessError.Crashed: "Crashed",
            QProcess.ProcessError.Timedout: "Timedout",
            QProcess.ProcessError.WriteError: "WriteError",
            QProcess.ProcessError.ReadError: "ReadError",
            QProcess.ProcessError.UnknownError: "UnknownError",
        }
        print(f"[FAIL] QProcess 错误: {error_map.get(error, error)}")
        app.quit()

    def on_timeout():
        nonlocal timed_out
        timed_out = True
        print("[FAIL] 超时 10 秒，强制终止")
        proc.kill()
        app.quit()

    proc.finished.connect(on_finished)
    proc.errorOccurred.connect(on_error)

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(on_timeout)
    timer.start(10000)

    print(f"[..] 正在用 QProcess 启动: {resolved} --version")
    proc.start(resolved, ["--version"])

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
