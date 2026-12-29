"""Tripwires preventing test runs from touching personal trainer data."""

import json
import os
import subprocess
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cards import Card
from hand import Hand
from rules import RuleConfig
from stats_store import default_stats_home
from test_support import IsolatedStatsTestCase
from trainer import Trainer


REPO_ROOT = Path(__file__).resolve().parent


def _trainer_hands():
    return Hand([Card("10", "♠"), Card("6", "♥")]), Hand(
        [Card("6", "♦"), Card("10", "♣")]
    )


class TestStatsSafety(IsolatedStatsTestCase):
    def test_default_user_path_is_outside_cwd_and_repository(self):
        home = default_stats_home()
        cwd = Path.cwd().resolve()
        self.assertFalse(home.is_relative_to(REPO_ROOT))
        self.assertFalse(home.is_relative_to(cwd))

    def test_full_scripted_trainer_session_leaves_default_path_unchanged(self):
        env = os.environ.copy()
        env.pop("BJ_STATS_HOME", None)
        env["PYTHONPATH"] = str(REPO_ROOT)
        result = subprocess.run(
            [sys.executable, "-c", "from stats_store import default_stats_home; print(default_stats_home())"],
            cwd=Path.cwd(), env=env, text=True, capture_output=True, check=True,
        )
        default_home = Path(result.stdout.strip())

        def snapshot():
            return {
                name: (default_home / name).read_bytes()
                for name in ("stats.json", "decisions.jsonl")
                if (default_home / name).is_file()
            }

        before = snapshot()
        trainer = Trainer(RuleConfig())
        trainer.engine.start_round = lambda: (*_trainer_hands(), False)
        trainer.engine._deal_card = lambda: Card("5", "♠")
        output = StringIO()
        with patch("builtins.input", side_effect=["S", "", "Q"]), redirect_stdout(output):
            trainer.run()

        self.assertEqual(snapshot(), before)
        self.assertGreaterEqual(json.loads(trainer.store.stats_path.read_text())[
            "lifetime"]["decisions"], 1)

    def test_trainer_tests_use_isolation_and_no_legacy_cwd_paths(self):
        trainer_test_files = [
            path for path in sorted(REPO_ROOT.glob("test_*.py"))
            if "Trainer(" in path.read_text(encoding="utf-8")
        ]
        self.assertTrue(trainer_test_files)
        for path in trainer_test_files:
            source = path.read_text(encoding="utf-8")
            self.assertIn("IsolatedStatsTestCase", source, path.name)
            self.assertNotRegex(
                source,
                r"(?:Path|open|StatsStore)\(\s*[\"'](?:stats\.json|decisions\.jsonl)[\"']",
                path.name,
            )
