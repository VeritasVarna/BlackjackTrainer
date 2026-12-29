"""Tests for persistent statistics and the analyzer report."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from stats_store import StatsStore, normalize_rank
from analyze_stats import (
    analyze, audit_phantom_misses, export_csv, main as analyze_main, reset_stats,
)


class TestStatsStore(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.stats = self.root / "stats.json"
        self.decisions = self.root / "decisions.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def test_round_trip_and_session_totals(self):
        store = StatsStore(self.stats, self.decisions)
        store.record_decision({"round_number": 1}, "hard", "10 v T", False)
        loaded = json.loads(self.stats.read_text())
        self.assertEqual(loaded["lifetime"]["decisions"], 1)
        self.assertEqual(loaded["sessions"][0]["spot_misses"], {"10 v T": 1})

    def test_default_store_uses_xdg_home_and_does_not_import_legacy_cwd_files(self):
        legacy_stats = self.root / "stats.json"
        legacy_decisions = self.root / "decisions.jsonl"
        legacy_stats.write_text(json.dumps({"lifetime": {"decisions": 91}}))
        legacy_decisions.write_text('{"was_correct":false}\n')
        xdg = self.root / "xdg"
        env = os.environ.copy()
        env.pop("BJ_STATS_HOME", None)
        env["XDG_DATA_HOME"] = str(xdg)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent)
        result = subprocess.run(
            [sys.executable, "-c", "from stats_store import StatsStore; s=StatsStore(); print(s.data['lifetime']['decisions']); print(s.stats_path)"],
            cwd=self.root, env=env, text=True, capture_output=True, check=True,
        )
        self.assertIn("0\n", result.stdout)
        self.assertIn(str(xdg / "bj-trainer" / "stats.json"), result.stdout)
        self.assertIn("not imported", result.stderr)
        self.assertEqual(json.loads(legacy_stats.read_text())["lifetime"]["decisions"], 91)
        self.assertEqual(legacy_decisions.read_text(), '{"was_correct":false}\n')

    def test_unittest_without_stats_override_refuses_user_default(self):
        env = os.environ.copy()
        env.pop("BJ_STATS_HOME", None)
        env["XDG_DATA_HOME"] = str(self.root / "xdg")
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent)
        result = subprocess.run(
            [sys.executable, "-c", "import unittest; from stats_store import StatsStore; StatsStore()"],
            cwd=self.root, env=env, text=True, capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refused the default user data directory", result.stderr)

    def test_stats_write_uses_atomic_replace(self):
        with patch("stats_store.os.replace", wraps=__import__("os").replace) as replace:
            store = StatsStore(self.stats, self.decisions)
            store.save()
        replace.assert_called()

    def test_jsonl_appends_one_record_per_decision(self):
        store = StatsStore(self.stats, self.decisions)
        store.record_decision({"round_number": 1}, "hard", "16 v T", True)
        store.record_decision({"round_number": 2}, "soft", "A,7 v T", False)
        rows = [json.loads(line) for line in self.decisions.read_text().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["was_correct"], False)

    def test_automatic_stats_event_updates_summary_without_choice_record(self):
        store = StatsStore(self.stats, self.decisions)
        store.record_automatic_result("hard", "BJ", True)
        loaded = json.loads(self.stats.read_text())
        self.assertEqual(loaded["lifetime"]["decisions"], 1)
        self.assertFalse(self.decisions.exists())

    def test_face_card_spots_normalize(self):
        self.assertEqual([normalize_rank(r) for r in ("J", "Q", "K", "10")], ["T"] * 4)

    def test_analyzer_fixture_known_values_and_sorting(self):
        self.stats.write_text(json.dumps({
            "sessions": [
                {"started_at": "2025-02-01T00:00:00Z", "decisions": 1, "correct": 0, "accuracy": 0.0},
                {"started_at": "2025-01-01T00:00:00Z", "decisions": 2, "correct": 1, "accuracy": 50.0},
            ],
            "lifetime": {"decisions": 3, "correct": 1,
                         "misses_by_category": {"hard": 2, "soft": 0, "pair": 0}},
        }))
        self.decisions.write_text("\n".join([
            json.dumps({"spot": "16 v T", "was_correct": True}),
            json.dumps({"spot": "16 v T", "was_correct": False}),
            json.dumps({"spot": "15 v T", "was_correct": False}),
        ]))
        report = analyze(self.stats, self.decisions)
        self.assertIn("Sessions: 0", report)  # fixture rows have no timestamps
        self.assertIn("Accuracy: 33.3%", report)
        self.assertIn("16 v T", report)
        self.assertIn("15 v T", report)

    def test_deviation_events_are_reported_separately_from_basic_accuracy(self):
        store = StatsStore(self.stats, self.decisions)
        store.record_decision({"round_number": 1}, "hard", "16 v T", True)
        store.record_deviation_decision({"round_number": 2, "tc_int": 3},
                                        "16 v T", False)
        report = analyze(self.stats, self.decisions)
        self.assertIn("Decisions: 1", report)
        self.assertIn("Accuracy: 100.0%", report)
        self.assertIn("Deviation-mode accuracy (separate):", report)
        self.assertIn("Correct: 0", report)
        self.assertIn("Accuracy: 0.0%", report)

    def test_analyzer_splits_chronologically_and_excludes_empty_session_rows(self):
        self.stats.write_text(json.dumps({
            "sessions": [{"started_at": "2025-01-01T00:00:00Z", "decisions": 0}],
            "lifetime": {"decisions": 5, "correct": 4,
                         "misses_by_category": {"hard": 1, "soft": 0, "pair": 0}},
        }))
        rows = [
            {"timestamp": "2025-01-01T00:20:01Z", "was_correct": False, "spot": "16 v T"},
            {"timestamp": "2025-01-01T00:00:02Z", "was_correct": True, "spot": "16 v T"},
            {"timestamp": "2025-01-01T00:00:00Z", "was_correct": True, "spot": "16 v T"},
            {"timestamp": "2025-01-01T00:20:00Z", "was_correct": True, "spot": "16 v T"},
        ]
        self.decisions.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

        report = analyze(self.stats, self.decisions, session_gap_minutes=10)
        self.assertIn("Sessions: 2", report)
        self.assertIn("2025-01-01 00:00:00", report)
        self.assertIn("2025-01-01 00:20:00", report)
        self.assertIn("TOTAL", report)
        self.assertIn("Decisions: 5", report)  # includes one legacy automatic result
        self.assertNotIn("0 decisions", report)
        self.assertIn("Worst spots (all spots):", report)

    def test_analyzer_marks_rapid_decision_bursts_as_test_suspect(self):
        self.stats.write_text(json.dumps({"lifetime": {"decisions": 6, "correct": 6}}))
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        events = [{
            "timestamp": (start + timedelta(milliseconds=i * 10)).isoformat(),
            "was_correct": True, "spot": "16 v 6",
        } for i in range(5)]
        events.append({"timestamp": (start + timedelta(minutes=20)).isoformat(),
                       "was_correct": True, "spot": "16 v 6"})
        self.decisions.write_text("\n".join(json.dumps(row) for row in events) + "\n")

        report = analyze(self.stats, self.decisions)
        self.assertEqual(report.count("TEST-SUSPECT"), 2)

    def test_reset_archives_and_clears_stats_and_decision_log(self):
        self.stats.write_text('{"old": true}\n')
        self.decisions.write_text('{"timestamp":"old"}\n')
        message = reset_stats(self.stats, self.decisions,
                              now=__import__("datetime").datetime(2026, 9, 25, 20, 45))
        backup = self.root / "stats_backup_2026-09-25_2045.json"
        self.assertTrue(backup.exists())
        self.assertTrue((self.root / "decisions_backup_2026-09-25_2045.jsonl").exists())
        self.assertEqual(backup.read_text(), '{"old": true}\n')
        self.assertEqual(json.loads(self.stats.read_text())["lifetime"]["decisions"], 0)
        self.assertEqual(self.decisions.read_text(), "")
        self.assertIn(str(backup), message)

    def test_csv_export_contains_real_sessions_and_total(self):
        self.stats.write_text(json.dumps({"lifetime": {"decisions": 2, "correct": 1}}))
        self.decisions.write_text("\n".join(json.dumps(row) for row in [
            {"timestamp": "2025-01-01T00:00:00Z", "was_correct": True},
            {"timestamp": "2025-01-01T00:00:01Z", "was_correct": False},
        ]))
        output = self.root / "report.csv"
        export_csv(self.stats, self.decisions, output, 10)
        self.assertIn("TOTAL", output.read_text())

    def test_analyzer_missing_empty_and_corrupt_inputs_are_messages(self):
        self.assertIn("missing stats file", analyze(self.root / "missing.json", self.decisions))
        self.stats.write_text("")
        self.assertIn("corrupt stats file", analyze(self.stats, self.decisions))
        self.stats.write_text(json.dumps({"lifetime": {}, "sessions": []}))
        self.decisions.write_text("")
        self.assertIn("No decision records", analyze(self.stats, self.decisions))
        self.decisions.write_text("not json\n")
        self.assertIn("corrupt decisions file", analyze(self.stats, self.decisions))

    def test_phantom_miss_audit_counts_equivalent_historical_actions(self):
        self.stats.write_text(json.dumps({
            "lifetime": {"decisions": 5, "correct": 2},
        }))
        rows = [
            {"was_correct": False, "user_action": "D", "correct_action": "Ds",
             "player_cards": ["A", "7"], "spot": "A,7 v 6"},
            {"was_correct": False, "user_action": "R", "correct_action": "Rh",
             "player_cards": ["10", "6"], "spot": "16 v T"},
            {"was_correct": False, "user_action": "S", "correct_action": "Ds",
             "player_cards": ["A", "7"], "spot": "A,7 v 6"},
            {"was_correct": False, "user_action": "D", "correct_action": "Ds",
             "player_cards": ["A", "7", "2"], "spot": "20 v 6"},
            {"was_correct": False, "user_action": "R", "correct_action": "H",
             "player_cards": ["10", "6"], "spot": "16 v 10"},
        ]
        original = "\n".join(json.dumps(row) for row in rows) + "\n"
        self.decisions.write_text(original)

        report = audit_phantom_misses(self.stats, self.decisions)
        self.assertIn("Historically false misses: 2", report)
        self.assertIn("A,7 v 6: 1", report)
        self.assertIn("16 v T: 1", report)
        self.assertIn("Corrected lifetime accuracy: 4/5 (80.0%)", report)
        self.assertEqual(self.decisions.read_text(), original)

    def test_phantom_miss_audit_rechecks_old_recommendation_against_current_chart(self):
        self.stats.write_text(json.dumps({"lifetime": {"decisions": 1, "correct": 0}}))
        self.decisions.write_text(json.dumps({
            "was_correct": False, "user_action": "D", "correct_action": "H",
            "player_cards": ["4", "A"], "upcard": "4", "total": 15,
            "soft": True, "hand_type": "soft", "spot": "A,4 v 4",
        }) + "\n")
        original = self.decisions.read_text()
        report = audit_phantom_misses(self.stats, self.decisions)
        self.assertIn("Historically false misses: 1", report)
        self.assertIn("A,4 v 4: 1", report)
        self.assertIn("Corrected lifetime accuracy: 1/1 (100.0%)", report)
        self.assertEqual(self.decisions.read_text(), original)

    def test_phantom_miss_audit_handles_missing_and_corrupt_inputs(self):
        self.assertIn("missing stats file", audit_phantom_misses(self.root / "missing.json", self.decisions))
        self.stats.write_text(json.dumps({"lifetime": {"decisions": 0, "correct": 0}}))
        self.assertIn("Historically false misses: 0", audit_phantom_misses(self.stats, self.decisions))
        self.decisions.write_text("not json\n")
        self.assertIn("corrupt decisions file", audit_phantom_misses(self.stats, self.decisions))

    def test_phantom_miss_audit_cli_mode(self):
        self.stats.write_text(json.dumps({"lifetime": {"decisions": 0, "correct": 0}}))
        with patch("sys.argv", ["analyze_stats.py", "--audit-phantom-misses",
                                 str(self.stats), str(self.decisions)]), \
             patch("builtins.print") as output:
            analyze_main()
        self.assertIn("Historically false misses: 0", output.call_args.args[0])
