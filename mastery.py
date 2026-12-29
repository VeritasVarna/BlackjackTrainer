"""Read-only mastery reports for drills and live index decisions."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from drill_stats import DrillStatsStore
from stats_store import resolve_stats_home


def is_mastered(item: dict[str, Any]) -> bool:
    attempts = item.get("attempts", 0)
    return (attempts >= 10 and item.get("correct", 0) / attempts >= 0.9
            and item.get("streak", 0) >= 5)


def review_bonus(item: dict[str, Any], now: datetime | None = None) -> int:
    """Increase review weight when a previously learned spot is due."""
    if not item.get("last_seen") or item.get("streak", 0) < 5:
        return 0
    try:
        seen = datetime.fromisoformat(item["last_seen"])
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
        age = ((now or datetime.now(timezone.utc)) - seen).total_seconds() / 86400
    except (TypeError, ValueError):
        return 0
    interval = min(30, 2 ** min(5, item["streak"] - 5))
    return 3 if age >= interval else 0


def count_band(tc: int) -> str:
    return "<0" if tc < 0 else "0" if tc == 0 else "1–2" if tc <= 2 else "3–4" if tc <= 4 else "5+"


def mastery_report(home: Path | None = None) -> str:
    home = home or resolve_stats_home()
    store = DrillStatsStore(home / "drill_stats.json")
    skills = store.data.get("skills", {})
    lines = ["Drill mastery", "Mastered requires 10 attempts, ≥90% accuracy and a 5-answer streak."]
    if not skills:
        lines.append("No per-skill history yet. New drills will record it.")
    else:
        lines.append(f"Mastered {sum(is_mastered(v) for v in skills.values())}/{len(skills)} practiced skills")
        for label, item in sorted(skills.items(), key=lambda pair: (
                is_mastered(pair[1]), pair[1]["correct"] / max(1, pair[1]["attempts"]), pair[0])):
            n = item["attempts"]
            timed = item.get("timed_attempts", 0)
            seconds = f"{item['seconds'] / timed:.1f}s" if timed else "—"
            lines.append(f"{'Mastered' if is_mastered(item) else 'Practice':8} "
                         f"{item['correct']:>3}/{n:<3} {100 * item['correct'] / max(1, n):5.1f}% "
                         f"streak {item['streak']:<3} avg {seconds:>6}  {label}")
    log = home / "decisions.jsonl"
    groups = defaultdict(lambda: [0, 0, 0.0, 0])
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("deviations") and isinstance(row.get("tc_int"), int):
                key = (row.get("spot", "?"), count_band(row["tc_int"]))
                group = groups[key]
                group[0] += 1
                group[1] += bool(row.get("was_correct"))
                seconds = row.get("response_seconds")
                if isinstance(seconds, (float, int)) and seconds >= 0:
                    group[2] += seconds
                    group[3] += 1
    lines.extend(["", "Live index decisions by spot and TC"])
    if not groups:
        lines.append("No index decisions recorded yet.")
    for (spot, band), (n, correct, seconds, timed) in sorted(groups.items()):
        avg = f"{seconds / timed:.1f}s" if timed else "—"
        lines.append(f"{spot:12} TC {band:>3}  {correct}/{n}  {100 * correct / n:.1f}%  avg {avg}")
    return "\n".join(lines)
