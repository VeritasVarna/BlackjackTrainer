"""Separate persistent per-spot statistics for strategy flashcard drills."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from stats_store import resolve_stats_home


class DrillStatsStore:
    """Atomic drill-only store; never reads or writes play statistics."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else resolve_stats_home() / "drill_stats.json"
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            self.data: dict[str, Any] = value if isinstance(value, dict) else {"spots": {}}
            if not isinstance(self.data.get("spots"), dict):
                self.data["spots"] = {}
        except FileNotFoundError:
            self.data = {"spots": {}}

    def spot(self, label: str) -> dict[str, Any]:
        return self.data["spots"].get(label, {
            "attempts": 0, "correct": 0, "streak": 0, "last_seen": None,
        })

    def record(self, label: str, correct: bool, *, elapsed: float | None = None,
               mode: str = "strategy") -> None:
        item = self.data["spots"].setdefault(label, {
            "attempts": 0, "correct": 0, "streak": 0, "last_seen": None,
        })
        item["attempts"] += 1
        item["correct"] += int(correct)
        item["streak"] = item["streak"] + 1 if correct else 0
        item["last_seen"] = datetime.now(timezone.utc).isoformat()
        skill = self.data.setdefault("skills", {}).setdefault(
            f"{mode} | {label}", {"attempts": 0, "correct": 0, "streak": 0,
                                  "timed_attempts": 0, "seconds": 0.0})
        skill["attempts"] += 1
        skill["correct"] += int(correct)
        skill["streak"] = skill["streak"] + 1 if correct else 0
        skill["last_seen"] = item["last_seen"]
        if elapsed is not None:
            skill["timed_attempts"] += 1
            skill["seconds"] += max(0.0, elapsed)
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp",
                                         dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.data, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
