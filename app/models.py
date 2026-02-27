"""Data models for AiAutorun."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Task:
    id: int = 0
    title: str = ""
    prompt: str = ""
    status: str = "pending"  # pending, running, done, failed, cancelled
    priority: int = 0
    max_iterations: int = 1
    result: Optional[str] = None
    cost_usd: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    num_turns: Optional[int] = None
    duration_ms: Optional[int] = None
    error: Optional[str] = None
    created_at: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    @property
    def total_tokens(self) -> int:
        return (self.input_tokens or 0) + (self.output_tokens or 0)

    @property
    def duration_sec(self) -> float:
        if self.duration_ms:
            return self.duration_ms / 1000.0
        return 0.0

    @property
    def status_icon(self) -> str:
        icons = {
            "pending": "\u23f3",
            "running": "\U0001f504",
            "done": "\u2705",
            "failed": "\u274c",
            "cancelled": "\u23f8",
        }
        return icons.get(self.status, "?")

    @property
    def status_label(self) -> str:
        labels = {
            "pending": "\u7b49\u5f85",
            "running": "\u6267\u884c\u4e2d",
            "done": "\u5b8c\u6210",
            "failed": "\u5931\u8d25",
            "cancelled": "\u5df2\u53d6\u6d88",
        }
        return labels.get(self.status, self.status)
