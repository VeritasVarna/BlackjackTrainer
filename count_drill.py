"""Hi-Lo card-by-card countdown drill and isolated session persistence."""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from cards import Shoe
from hi_lo import HiLoCounter
from stats_store import resolve_stats_home
from trainer import Trainer


@dataclass(frozen=True)
class CountDrillSummary:
    decks: int
    cards: int
    checkpoints: int
    errors: int
    elapsed_seconds: float

    @property
    def cards_per_second(self) -> float:
        return self.cards / self.elapsed_seconds if self.elapsed_seconds > 0 else 0.0


class CountStatsStore:
    """Atomic per-session store separate from play and strategy-drill history."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else resolve_stats_home() / "count_stats.json"
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("sessions"), list):
                raise ValueError("invalid count statistics")
            self.data = payload
        except FileNotFoundError:
            self.data = {"sessions": []}

    def record(self, summary: CountDrillSummary) -> None:
        self.data["sessions"].append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **asdict(summary),
            "cards_per_second": summary.cards_per_second,
        })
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


def _read_key(prompt: str, input_fn: Callable[[str], str] | None) -> str:
    if sys.stdin.isatty():
        print(prompt, end="", flush=True)
        key = Trainer._read_single_key()
        print()
        return key
    return (input_fn or input)(prompt)


def _read_line(prompt: str, input_fn: Callable[[str], str] | None) -> str:
    return (input_fn or input)(prompt)


def run_count_drill(decks: int = 1, *, rng: random.Random | None = None,
                    store: CountStatsStore | None = None,
                    input_fn: Callable[[str], str] | None = None,
                    output: Callable[[str], None] = print,
                    clock: Callable[[], float] = time.monotonic) -> CountDrillSummary:
    """Reveal an N-deck shoe one card at a time, stopping every 13 cards."""
    if decks <= 0:
        raise ValueError("deck count must be a positive integer")
    rng = rng or random.Random()
    store = store or CountStatsStore()
    shoe = Shoe(decks, penetration=1.0, rng=rng)
    counter = HiLoCounter()
    total_cards = decks * 52
    checkpoints = errors = dealt_count = 0
    started = clock()
    output(f"Hi-Lo countdown drill — {decks} deck{'s' if decks != 1 else ''} · Q quits")

    try:
        for dealt in range(1, total_cards + 1):
            if _read_key(f"{dealt}/{total_cards} — press a key to reveal: ", input_fn).strip().upper() == "Q":
                break
            card = shoe.deal()
            dealt_count = dealt
            counter.on_card_dealt(card)
            output(f"{dealt}/{total_cards}: {card}")
            if dealt % 13 == 0:
                answer = _read_line("RC? ", input_fn).strip()
                if answer.upper() == "Q":
                    break
                checkpoints += 1
                try:
                    guess = int(answer)
                except ValueError:
                    guess = None
                if guess == counter.running_count:
                    output("✓ Correct")
                else:
                    errors += 1
                    output(f"✗ Correct RC: {counter.running_count:+d}")
                if _read_line("Enter resumes: ", input_fn).strip().upper() == "Q":
                    break
    except (EOFError, KeyboardInterrupt):
        output("Countdown stopped.")

    elapsed = max(0.0, clock() - started)
    summary = CountDrillSummary(decks, dealt_count, checkpoints, errors, elapsed)
    if dealt_count:
        store.record(summary)
    output("\nCountdown summary")
    output(f"Checkpoints: {summary.checkpoints}")
    output(f"Errors: {summary.errors}")
    output(f"Total time: {summary.elapsed_seconds:.1f}s")
    output(f"Cards/sec: {summary.cards_per_second:.2f}")
    output("Pro benchmark: full deck in <30s with 0 errors")
    return summary
