"""Inspect logged decision timing to identify likely test-generated bursts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from analyze_stats import SESSION_GAP_MINUTES, _format_duration, _sessions_from_decisions
from stats_store import resolve_stats_home


def audit_sessions(decisions_path: str | Path,
                   session_gap_minutes: float = SESSION_GAP_MINUTES) -> str:
    path = Path(decisions_path)
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        if not all(isinstance(row, dict) for row in rows):
            raise ValueError("decision rows must be JSON objects")
    except FileNotFoundError:
        return f"Cannot inspect sessions: missing decisions file {path}"
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        return f"Cannot inspect sessions: corrupt decisions file ({exc})"

    sessions = _sessions_from_decisions(rows, session_gap_minutes)
    headers = ("#", "Start UTC", "End UTC", "Decisions", "Median gap (s)", "Duration", "Test suspect")
    values = []
    for i, session in enumerate(sessions, 1):
        median = f"{session.median_gap_seconds:.3f}" if session.median_gap_seconds is not None else "—"
        values.append((str(i), session.start.isoformat(), session.end.isoformat(),
                       str(session.decisions), median, _format_duration(session.duration_seconds),
                       "YES" if session.test_suspect else "no"))
    widths = [max(len(header), *(len(row[index]) for row in values)) if values else len(header)
              for index, header in enumerate(headers)]
    lines = ["Decision session timing audit", "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
             "  ".join("-" * width for width in widths)]
    lines.extend("  ".join(value.ljust(widths[i]) for i, value in enumerate(row)) for row in values)
    lines.append(f"Total: {sum(s.decisions for s in sessions)} decisions in {len(sessions)} sessions")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decisions_path", nargs="?", default=None)
    parser.add_argument("--session-gap-minutes", type=float, default=SESSION_GAP_MINUTES)
    args = parser.parse_args()
    path = args.decisions_path or str(resolve_stats_home() / "decisions.jsonl")
    print(audit_sessions(path, args.session_gap_minutes))


if __name__ == "__main__":
    main()
