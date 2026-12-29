"""JSON persistence for trainer statistics and prompted decisions."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


def default_stats_home() -> Path:
    """Return the per-user data directory, ignoring BJ_STATS_HOME overrides."""
    xdg_home = os.environ.get("XDG_DATA_HOME")
    data_home = Path(xdg_home).expanduser() if xdg_home else Path.home() / ".local" / "share"
    return (data_home / "bj-trainer").resolve()


def resolve_stats_home() -> Path:
    """Resolve persistent storage without ever falling back to the working directory."""
    override = os.environ.get("BJ_STATS_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if "unittest" in sys.modules:
        raise RuntimeError(
            "StatsStore refused the default user data directory inside unittest; "
            "set BJ_STATS_HOME to a per-test temporary directory"
        )
    return default_stats_home()


def normalize_rank(rank: str) -> str:
    """Normalize ten-valued face cards to T for stable spot labels."""
    return "T" if rank in {"10", "J", "Q", "K"} else rank


class StatsStore:
    """Write-through lifetime/session stats and append-only decision records."""

    def __init__(self, stats_path: str | Path | None = None,
                 decisions_path: str | Path | None = None) -> None:
        default_store = stats_path is None and decisions_path is None
        if default_store:
            home = resolve_stats_home()
            stats_path = home / "stats.json"
            decisions_path = home / "decisions.jsonl"
            legacy_files = ([Path.cwd() / name for name in ("stats.json", "decisions.jsonl")
                             if (Path.cwd() / name).is_file()]
                            if not os.environ.get("BJ_STATS_HOME") else [])
            if legacy_files:
                names = ", ".join(path.name for path in legacy_files)
                print(
                    f"Legacy stats found in the current directory ({names}); they were not "
                    f"imported. Current stats are stored in {home}.",
                    file=sys.stderr,
                )
        elif stats_path is None:
            stats_path = Path(decisions_path).parent / "stats.json"
        elif decisions_path is None:
            decisions_path = Path(stats_path).parent / "decisions.jsonl"
        self.stats_path = Path(stats_path)
        self.decisions_path = Path(decisions_path)
        self.session_id = str(uuid4())
        self.session_started = datetime.now(timezone.utc).isoformat()
        self.data = self._load()
        self.session: dict[str, Any] = {
            "session_id": self.session_id, "started_at": self.session_started,
            "decisions": 0, "correct": 0, "accuracy": 0.0,
            "misses_by_category": {"hard": 0, "soft": 0, "pair": 0},
            "spot_misses": {},
        }
        self.data.setdefault("sessions", []).append(self.session)
        self.data.setdefault("lifetime", {
            "decisions": 0, "correct": 0,
            "misses_by_category": {"hard": 0, "soft": 0, "pair": 0},
            "spot_misses": {},
        })
        self.save()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.stats_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("stats root must be an object")
            return data
        except FileNotFoundError:
            return {"lifetime": {"decisions": 0, "correct": 0,
                    "misses_by_category": {"hard": 0, "soft": 0, "pair": 0},
                    "spot_misses": {}}, "sessions": []}

    def save(self) -> None:
        """Atomically replace stats.json using a temporary file in its directory."""
        self.stats_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=self.stats_path.name + ".",
                                         suffix=".tmp", dir=self.stats_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.data, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.stats_path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def record_decision(self, record: dict[str, Any], category: str,
                        spot: str, correct: bool) -> None:
        now = datetime.now(timezone.utc).isoformat()
        event = {"timestamp": now, "session_id": self.session_id, **record,
                 "spot": spot, "hand_type": category, "was_correct": correct}
        self.decisions_path.parent.mkdir(parents=True, exist_ok=True)
        with self.decisions_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        self._add_to_totals(category, spot, correct)

    def record_deviation_decision(self, record: dict[str, Any], spot: str,
                                  correct: bool) -> None:
        """Append an index-play event without changing basic-strategy totals."""
        now = datetime.now(timezone.utc).isoformat()
        event = {"timestamp": now, "session_id": self.session_id,
                 **record, "spot": spot, "deviations": True,
                 "was_correct": correct}
        self.decisions_path.parent.mkdir(parents=True, exist_ok=True)
        with self.decisions_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def record_automatic_result(self, category: str, spot: str, correct: bool) -> None:
        """Mirror an existing Stats event that did not prompt for a player action."""
        self._add_to_totals(category, spot, correct)

    def _add_to_totals(self, category: str, spot: str, correct: bool) -> None:
        lifetime = self.data["lifetime"]
        for target in (lifetime, self.session):
            target["decisions"] += 1
            target["correct"] += int(correct)
            target["accuracy"] = 100 * target["correct"] / target["decisions"]
            if not correct:
                target["misses_by_category"][category] += 1
                spots = target["spot_misses"]
                spots[spot] = spots.get(spot, 0) + 1
        self.save()
