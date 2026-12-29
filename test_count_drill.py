"""Tests for the independent countdown drill."""

import json
import random
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cards import Shoe
from count_drill import CountDrillSummary, CountStatsStore, run_count_drill
from hi_lo import HI_LO_VALUES
from main import main
from stats_store import resolve_stats_home
from test_support import IsolatedStatsTestCase


def _inputs_for_seed(seed: int, *, wrong_first: bool = False) -> list[str]:
    shoe = Shoe(1, penetration=1.0, rng=random.Random(seed))
    rc = 0
    inputs: list[str] = []
    for dealt in range(1, 53):
        inputs.append("x")  # One reveal keypress.
        rc += HI_LO_VALUES[shoe.deal().rank]
        if dealt % 13 == 0:
            checkpoint_number = dealt // 13
            inputs.append(str(rc + 1 if wrong_first and checkpoint_number == 1 else rc))
            inputs.append("")  # Resume after feedback.
    return inputs


class TestCountDrill(IsolatedStatsTestCase):
    def test_seeded_shoe_order_is_deterministic(self):
        outputs = []
        for _ in range(2):
            inputs = iter(_inputs_for_seed(31))
            output = StringIO()
            with redirect_stdout(output):
                run_count_drill(1, rng=random.Random(31),
                                store=CountStatsStore(Path(self._stats_temp.name) / f"{len(outputs)}.json"),
                                input_fn=lambda _prompt: next(inputs), output=print,
                                clock=iter((0.0, 26.0)).__next__)
            outputs.append([line for line in output.getvalue().splitlines()
                            if ": " in line and "/52:" in line])
        self.assertEqual(outputs[0], outputs[1])

    def test_checkpoints_score_and_misses_show_correct_count(self):
        inputs = iter(_inputs_for_seed(52, wrong_first=True))
        output = StringIO()
        store_path = Path(self._stats_temp.name) / "count_stats.json"
        summary = run_count_drill(
            1, rng=random.Random(52), store=CountStatsStore(store_path),
            input_fn=lambda _prompt: next(inputs), output=lambda line: output.write(line + "\n"),
            clock=iter((10.0, 40.0)).__next__,
        )
        transcript = output.getvalue()
        self.assertEqual((summary.checkpoints, summary.errors), (4, 1))
        self.assertIn("✗ Correct RC:", transcript)
        self.assertIn("17/52:", transcript)
        self.assertNotIn("RC:", "\n".join(transcript.splitlines()[:14]))
        self.assertIn("Pro benchmark: full deck in <30s with 0 errors", transcript)

        saved = json.loads(store_path.read_text(encoding="utf-8"))
        reloaded = CountStatsStore(store_path)
        self.assertEqual(len(saved["sessions"]), 1)
        self.assertEqual(reloaded.data, saved)
        self.assertEqual(saved["sessions"][0]["cards_per_second"], 52 / 30)

    def test_count_drill_only_changes_its_own_store(self):
        home = resolve_stats_home()
        protected = {
            "stats.json": b"play stats preserved\n",
            "decisions.jsonl": b"decision log preserved\n",
            "drill_stats.json": b"flashcard stats preserved\n",
        }
        for filename, content in protected.items():
            (home / filename).write_bytes(content)
        inputs = iter(_inputs_for_seed(73))
        run_count_drill(1, rng=random.Random(73), input_fn=lambda _prompt: next(inputs),
                        output=lambda _line: None,
                        clock=iter((0.0, 10.0)).__next__)
        self.assertEqual({name: (home / name).read_bytes() for name in protected}, protected)
        self.assertTrue((home / "count_stats.json").is_file())

    def test_positive_deck_count_and_cli_dispatch(self):
        with self.assertRaises(ValueError):
            run_count_drill(0, output=lambda _line: None)
        with patch("sys.argv", ["main.py", "--count-drill"]), \
                patch("main.run_count_drill") as run:
            main()
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], 1)

    def test_quit_saves_only_cards_actually_revealed(self):
        path = Path(self._stats_temp.name) / "partial.json"
        answers = iter(["x", "x", "Q"])
        result = run_count_drill(2, store=CountStatsStore(path),
                                 input_fn=lambda _: next(answers),
                                 output=lambda _: None, clock=iter((0.0, 2.0)).__next__)
        self.assertEqual((result.cards, result.checkpoints, result.errors), (2, 0, 0))
        self.assertEqual(json.loads(path.read_text())["sessions"][0]["cards"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
