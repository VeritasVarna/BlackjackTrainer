"""Report sessions and accuracy from the trainer's decision event log."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import statistics
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from hand import HandType
from strategy import (
    Action, PAIRS, get_upcard_index, is_action_correct, lookup_strategy,
)
from stats_store import resolve_stats_home


SESSION_GAP_MINUTES = 10


def _resolve_paths(stats_path: str | Path | None,
                   decisions_path: str | Path | None) -> tuple[Path, Path]:
    if stats_path is None and decisions_path is None:
        home = resolve_stats_home()
        return home / "stats.json", home / "decisions.jsonl"
    if stats_path is None:
        stats_path = Path(decisions_path).parent / "stats.json"
    if decisions_path is None:
        decisions_path = Path(stats_path).parent / "decisions.jsonl"
    return Path(stats_path), Path(decisions_path)


@dataclass
class Session:
    start: datetime
    end: datetime
    decisions: int = 0
    correct: int = 0
    interdecision_gaps: list[float] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return 100 * self.correct / self.decisions if self.decisions else 0.0

    @property
    def duration_seconds(self) -> float:
        return (self.end - self.start).total_seconds()

    @property
    def median_gap_seconds(self) -> float | None:
        return statistics.median(self.interdecision_gaps) if self.interdecision_gaps else None

    @property
    def test_suspect(self) -> bool:
        isolated_instant = self.decisions == 1 and self.duration_seconds == 0
        rapid_burst = (self.decisions >= 5 and self.median_gap_seconds is not None
                       and self.median_gap_seconds < 0.5)
        return isolated_instant or rapid_burst


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_inputs(stats_path: str | Path,
                 decisions_path: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        stats = json.loads(Path(stats_path).read_text(encoding="utf-8"))
        if not isinstance(stats, dict):
            raise ValueError("root must be a JSON object")
    except FileNotFoundError as exc:
        raise ValueError(f"missing stats file {exc.filename}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"corrupt stats file ({exc})") from exc

    decisions: list[dict[str, Any]] = []
    path = Path(decisions_path)
    if path.exists():
        try:
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"line {line_number} is not an object")
                decisions.append(row)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            raise ValueError(f"corrupt decisions file ({exc})") from exc
    return stats, decisions


def _sessions_from_decisions(decisions: list[dict[str, Any]],
                             gap_minutes: float) -> list[Session]:
    events: list[tuple[datetime, bool]] = []
    for row in decisions:
        timestamp = _timestamp(row.get("timestamp"))
        if timestamp is None:
            continue
        events.append((timestamp, bool(row.get("was_correct"))))
    events.sort(key=lambda event: event[0])

    sessions: list[Session] = []
    gap_seconds = gap_minutes * 60
    for timestamp, correct in events:
        if not sessions or (timestamp - sessions[-1].end).total_seconds() > gap_seconds:
            sessions.append(Session(timestamp, timestamp))
        session = sessions[-1]
        if session.decisions:
            session.interdecision_gaps.append((timestamp - session.end).total_seconds())
        session.end = timestamp
        session.decisions += 1
        session.correct += int(correct)
    return sessions


def _lifetime(stats: dict[str, Any], decisions: list[dict[str, Any]]) -> tuple[int, int, dict[str, int]]:
    prompted = len(decisions)
    prompted_correct = sum(bool(row.get("was_correct")) for row in decisions)
    life = stats.get("lifetime", {})
    if not isinstance(life, dict):
        raise ValueError("corrupt stats file (invalid lifetime totals)")
    try:
        stored_decisions = int(life.get("decisions", prompted))
        stored_correct = int(life.get("correct", prompted_correct))
    except (TypeError, ValueError) as exc:
        raise ValueError("corrupt stats file (invalid lifetime totals)") from exc

    if prompted and (stored_decisions < prompted or stored_correct < prompted_correct):
        # Event records are authoritative when present and more complete than
        # the aggregate file (for example, when analyzing a hand-built fixture).
        stored_decisions = prompted
        stored_correct = prompted_correct

    # The store also counts automatic results without decision-log rows.
    if prompted == 0 and stored_decisions:
        total_decisions, total_correct = stored_decisions, stored_correct
    else:
        extra_decisions = max(0, stored_decisions - prompted)
        extra_correct = max(0, stored_correct - prompted_correct)
        total_decisions = prompted + extra_decisions
        total_correct = prompted_correct + min(extra_correct, extra_decisions)
    raw_misses = life.get("misses_by_category", {})
    if not isinstance(raw_misses, dict):
        raise ValueError("corrupt stats file (invalid category totals)")
    misses: dict[str, int] = {}
    try:
        for category in ("hard", "soft", "pair"):
            misses[category] = max(0, int(raw_misses.get(category, 0)))
    except (TypeError, ValueError) as exc:
        raise ValueError("corrupt stats file (invalid category totals)") from exc
    return total_decisions, total_correct, misses


def _spot_rows(decisions: list[dict[str, Any]]) -> list[tuple[str, int, int, float]]:
    attempts: dict[str, int] = defaultdict(int)
    correct: dict[str, int] = defaultdict(int)
    for row in decisions:
        spot = row.get("spot")
        if not isinstance(spot, str):
            continue
        attempts[spot] += 1
        correct[spot] += int(bool(row.get("was_correct")))
    rows = []
    for spot, count in attempts.items():
        wins = correct[spot]
        rows.append((spot, count - wins, count, 100 * wins / count))
    return sorted((row for row in rows if row[2] >= 1),
                  key=lambda row: (-row[1], -row[2], row[0]))


def _rule_profile_rows(decisions: list[dict[str, Any]]) -> list[str]:
    """Summarize prompted decisions by rules without assigning rules to legacy rows."""
    groups: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in decisions:
        rules = row.get("rules")
        if not isinstance(rules, dict):
            label = "Legacy / unspecified"
        else:
            label = (f"{rules.get('num_decks', '?')}D "
                     f"{'S17' if rules.get('s17') else 'H17'} "
                     f"{'DAS' if rules.get('das') else 'no DAS'} "
                     f"{'LS' if rules.get('surrender') else 'no LS'} "
                     f"{'RSA' if rules.get('resplit_aces') else 'no RSA'} "
                     f"{'value tens' if rules.get('split_tens_by_value', True) else 'rank tens'} "
                     f"{'composition' if rules.get('composition_dependent') else 'total'} "
                     f"pen {rules.get('penetration', '?')}")
        label += " / indices" if row.get("deviations") else " / basic"
        groups[label][0] += 1
        groups[label][1] += bool(row.get("was_correct"))
    return [f"  {label}  {correct}/{count} ({100 * correct / count:.1f}%)"
            for label, (count, correct) in sorted(groups.items())]


def analyze(stats_path: str | Path | None = None,
            decisions_path: str | Path | None = None,
            session_gap_minutes: float = SESSION_GAP_MINUTES,
            include_chart: bool = True) -> str:
    """Return a clean report; malformed or absent inputs produce a useful message."""
    try:
        stats_path, decisions_path = _resolve_paths(stats_path, decisions_path)
        stats, decisions = _read_inputs(stats_path, decisions_path)
        deviation_decisions = [row for row in decisions if row.get("deviations") is True]
        basic_decisions = [row for row in decisions if row.get("deviations") is not True]
        sessions = _sessions_from_decisions(basic_decisions, session_gap_minutes)
        total_decisions, total_correct, misses = _lifetime(stats, basic_decisions)
    except ValueError as exc:
        return f"Cannot analyze stats: {exc}"

    accuracy = 100 * total_correct / total_decisions if total_decisions else 0.0
    timed = [timestamp for row in basic_decisions
             if (timestamp := _timestamp(row.get("timestamp"))) is not None]
    date_range = (f"{min(timed).date()} to {max(timed).date()}" if timed else "No dated decisions")
    lines = ["Lifetime summary", "----------------",
             f"Decisions: {total_decisions}", f"Correct: {total_correct}",
             f"Accuracy: {accuracy:.1f}%", f"Sessions: {len(sessions)}",
             f"Date range: {date_range}", "", "Per-session accuracy (oldest to newest):"]
    headers = ("#", "Start (UTC)", "End (UTC)", "Duration", "Decisions", "Correct", "Accuracy", "Data quality")
    rows: list[tuple[str, ...]] = []
    for number, session in enumerate(sessions, 1):
        rows.append((str(number), session.start.strftime("%Y-%m-%d %H:%M:%S"),
                     session.end.strftime("%Y-%m-%d %H:%M:%S"),
                     _format_duration(session.duration_seconds), str(session.decisions),
                     str(session.correct), f"{session.accuracy:.1f}%",
                     "TEST-SUSPECT" if session.test_suspect else ""))
    rows.append(("TOTAL", "", "", "", str(total_decisions), str(total_correct), f"{accuracy:.1f}%", ""))
    widths = [max(len(headers[i]), *(len(row[i]) for row in rows)) if rows else len(headers[i])
              for i in range(len(headers))]
    lines.append("  ".join(header.ljust(widths[i]) for i, header in enumerate(headers)))
    lines.append("  ".join("-" * width for width in widths))
    for row in rows:
        lines.append("  ".join(value.ljust(widths[i]) for i, value in enumerate(row)))

    lines.extend(["", "Misses by category:"])
    for category in ("hard", "soft", "pair"):
        lines.append(f"  {category.title():<5} {misses[category]}")

    lines.extend(["", "Worst spots (all spots):", "Spot       Misses  Attempts  Correct %"])
    lines.append("-" * 43)
    worst = _spot_rows(basic_decisions)
    if worst:
        for spot, miss_count, attempts, pct in worst:
            lines.append(f"{spot:<10} {miss_count:>6}  {attempts:>8}  {pct:>9.1f}%")
    else:
        lines.append("No decision spot records.")

    if deviation_decisions:
        deviation_correct = sum(bool(row.get("was_correct")) for row in deviation_decisions)
        deviation_accuracy = 100 * deviation_correct / len(deviation_decisions)
        lines.extend(["", "Deviation-mode accuracy (separate):",
                      f"Decisions: {len(deviation_decisions)}",
                      f"Correct: {deviation_correct}",
                      f"Accuracy: {deviation_accuracy:.1f}%"])

    if any(isinstance(row.get("rules"), dict) for row in decisions):
        lines.extend(["", "Prompted decisions by rule profile:",
                      *_rule_profile_rows(decisions)])

    if include_chart and sessions:
        lines.extend(["", "Session accuracy trend (each # ≈ 2%):"])
        for number, session in enumerate(sessions, 1):
            bars = "#" * round(session.accuracy / 2)
            lines.append(f"{number:>3}: {bars} {session.accuracy:.1f}%")
    if not basic_decisions and not deviation_decisions:
        lines.append("\nNo decision records found; session and spot statistics are empty.")
    return "\n".join(lines)


def _format_duration(seconds: float) -> str:
    whole = int(seconds)
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def reset_stats(stats_path: str | Path | None = None,
                decisions_path: str | Path | None = None,
                now: datetime | None = None) -> str:
    """Archive stats, then start fresh stats and a fresh decision event log."""
    stats_file, decisions_file = _resolve_paths(stats_path, decisions_path)
    if stats_file.exists():
        stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M")
        backup = stats_file.with_name(f"{stats_file.stem}_backup_{stamp}{stats_file.suffix}")
        suffix = 1
        while backup.exists():
            backup = stats_file.with_name(
                f"{stats_file.stem}_backup_{stamp}_{suffix}{stats_file.suffix}"
            )
            suffix += 1
        shutil.copy2(stats_file, backup)
    else:
        backup = None

    empty = {"lifetime": {"decisions": 0, "correct": 0, "accuracy": 0.0,
                           "misses_by_category": {"hard": 0, "soft": 0, "pair": 0},
                           "spot_misses": {}}, "sessions": []}
    stats_file.parent.mkdir(parents=True, exist_ok=True)
    temp_file = stats_file.with_name(stats_file.name + ".tmp")
    temp_file.write_text(json.dumps(empty, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp_file.replace(stats_file)
    if decisions_file.exists():
        stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M")
        log_backup = decisions_file.with_name(
            f"{decisions_file.stem}_backup_{stamp}{decisions_file.suffix}")
        suffix = 1
        while log_backup.exists():
            log_backup = decisions_file.with_name(
                f"{decisions_file.stem}_backup_{stamp}_{suffix}{decisions_file.suffix}")
            suffix += 1
        shutil.copy2(decisions_file, log_backup)
        decisions_file.write_text("", encoding="utf-8")
    else:
        log_backup = None
    return f"Archived stats to {backup}; decision log to {log_backup}"


def audit_phantom_misses(stats_path: str | Path | None = None,
                         decisions_path: str | Path | None = None) -> str:
    """Report false misses recoverable from the append-only decision log."""
    try:
        stats_path, decisions_path = _resolve_paths(stats_path, decisions_path)
        stats, decisions = _read_inputs(stats_path, decisions_path)
        lifetime = stats.get("lifetime", {})
        if not isinstance(lifetime, dict):
            raise ValueError("corrupt stats file (invalid lifetime totals)")
        decisions_total = int(lifetime.get("decisions", 0))
        correct_total = int(lifetime.get("correct", 0))
    except ValueError as exc:
        return f"Cannot audit stats: {exc}"

    action_codes = {"H": Action.HIT, "S": Action.STAND, "D": Action.DOUBLE,
                    "Ds": Action.DOUBLE_OR_STAND, "P": Action.SPLIT,
                    "R": Action.SURRENDER_OR_HIT, "Rh": Action.SURRENDER_OR_HIT}
    phantom_spots: dict[str, int] = defaultdict(int)
    for row in decisions:
        if row.get("was_correct") is not False:
            continue
        user_action = action_codes.get(row.get("user_action"))
        chart_action = action_codes.get(row.get("correct_action"))
        if user_action is None or chart_action is None:
            continue
        cards = row.get("player_cards")
        can_double = isinstance(cards, list) and len(cards) == 2
        can_surrender = chart_action == Action.SURRENDER_OR_HIT and not row.get("is_split", False)
        hand_type_value = row.get("hand_type")
        upcard = row.get("upcard")
        total = row.get("total")
        try:
            if hand_type_value in {kind.value for kind in HandType} and isinstance(upcard, str):
                hand_type = HandType(hand_type_value)
                if hand_type == HandType.PAIR and can_double:
                    rank = cards[0]
                    pair_value = 11 if rank == "A" else 10 if rank in {"10", "J", "Q", "K"} else int(rank)
                    # At the split cap a chart split falls back to the hard row;
                    # the stored applied recommendation shows that fallback.
                    if (pair_value != 5 and PAIRS[pair_value] is not None
                            and PAIRS[pair_value][get_upcard_index(upcard)] == Action.SPLIT
                            and row.get("correct_action") != "P"):
                        split_available = False
                    else:
                        split_available = True
                    strategy_total = pair_value
                else:
                    split_available = True
                    strategy_total = int(total)
                current_chart_action = lookup_strategy(
                    hand_type, strategy_total, upcard, split_available=split_available
                )
                can_surrender = (current_chart_action == Action.SURRENDER_OR_HIT
                                 and row.get("correct_action") == "R")
                chart_action = current_chart_action
        except (TypeError, ValueError, KeyError):
            pass
        if is_action_correct(user_action, chart_action, can_double, bool(can_surrender)):
            spot = row.get("spot")
            phantom_spots[spot if isinstance(spot, str) else "Unknown spot"] += 1
    count = sum(phantom_spots.values())
    corrected = min(decisions_total, correct_total + count)
    accuracy = 100 * corrected / decisions_total if decisions_total else 0.0
    lines = [f"Historically false misses: {count}"]
    if phantom_spots:
        lines.append("Affected spots:")
        lines.extend(f"  {spot}: {n}" for spot, n in sorted(
            phantom_spots.items(), key=lambda item: (-item[1], item[0])))
    else:
        lines.append("Affected spots: none")
    lines += [f"Corrected lifetime accuracy: {corrected}/{decisions_total} ({accuracy:.1f}%)",
              "Decision history was not modified."]
    return "\n".join(lines)


def export_csv(stats_path: str | Path, decisions_path: str | Path,
               csv_path: str | Path, gap_minutes: float) -> str:
    try:
        stats_path, decisions_path = _resolve_paths(stats_path, decisions_path)
        stats, decisions = _read_inputs(stats_path, decisions_path)
        sessions = _sessions_from_decisions(decisions, gap_minutes)
        total_decisions, total_correct, _ = _lifetime(stats, decisions)
    except ValueError as exc:
        return f"Cannot export CSV: {exc}"
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("session", "start", "end", "duration_seconds", "decisions", "correct", "accuracy_percent"))
        for i, session in enumerate(sessions, 1):
            writer.writerow((i, session.start.isoformat(), session.end.isoformat(),
                             f"{session.duration_seconds:.3f}", session.decisions,
                             session.correct, f"{session.accuracy:.3f}"))
        accuracy = 100 * total_correct / total_decisions if total_decisions else 0.0
        writer.writerow(("TOTAL", "", "", "", total_decisions, total_correct, f"{accuracy:.3f}"))
    return f"CSV exported to {target}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze blackjack trainer statistics")
    parser.add_argument("stats_path", nargs="?", default=None)
    parser.add_argument("decisions_path", nargs="?", default=None)
    parser.add_argument("--session-gap-minutes", type=float, default=SESSION_GAP_MINUTES,
                        help=f"split sessions after this idle gap (default: {SESSION_GAP_MINUTES})")
    parser.add_argument("--reset", action="store_true", help="archive and clear local stats data")
    parser.add_argument("--csv", nargs="?", const="stats_report.csv",
                        help="export session table to CSV (default: stats_report.csv)")
    parser.add_argument("--no-chart", action="store_true", help="omit the ASCII accuracy chart")
    parser.add_argument("--audit-phantom-misses", action="store_true",
                        help="report historical false misses without editing the log")
    args = parser.parse_args()

    if args.reset:
        print(reset_stats(args.stats_path, args.decisions_path))
        return
    if args.audit_phantom_misses:
        print(audit_phantom_misses(args.stats_path, args.decisions_path))
        return
    report = analyze(args.stats_path, args.decisions_path,
                     args.session_gap_minutes, include_chart=not args.no_chart)
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
        report = report.replace("TEST-SUSPECT", "\033[90mTEST-SUSPECT\033[0m")
    print(report)
    if args.csv:
        print(export_csv(args.stats_path, args.decisions_path, args.csv,
                         args.session_gap_minutes))


if __name__ == "__main__":
    main()
