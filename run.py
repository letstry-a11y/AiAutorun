"""Entry point for AiAutorun desktop application."""

import sys
import os

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QFile

from app.config import QSS_PATH
from app.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("AiAutorun")

    # Load QSS stylesheet
    if os.path.exists(QSS_PATH):
        qss_file = QFile(QSS_PATH)
        if qss_file.open(QFile.ReadOnly | QFile.Text):
            stylesheet = qss_file.readAll().data().decode("utf-8")
            app.setStyleSheet(stylesheet)
            qss_file.close()

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
