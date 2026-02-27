"""Configuration constants for AiAutorun desktop app."""

import os
import shutil

# Paths
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
DB_PATH = os.path.join(ROOT_DIR, "aiAutorun.db")
LOG_DIR = os.path.join(ROOT_DIR, "logs")
QSS_PATH = os.path.join(APP_DIR, "resources", "style.qss")

# Claude CLI
CLAUDE_CMD = shutil.which("claude") or "claude"
CLAUDE_ARGS = ["--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
               "--context-window-percentage", "90"]
MAX_TASK_TIMEOUT_SEC = 1800  # 30 minutes
PAUSE_BETWEEN_TASKS_SEC = 3

# UI
APP_NAME = "AiAutorun"
WINDOW_MIN_WIDTH = 1100
WINDOW_MIN_HEIGHT = 700
LEFT_PANEL_RATIO = 35
RIGHT_PANEL_RATIO = 65
