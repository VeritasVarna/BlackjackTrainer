"""Assert trainer behavior through scripted input and real rendering paths."""

import random
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from cards import Card
from hand import Hand
from rules import RuleConfig
from trainer import Trainer
from stats_store import StatsStore
import main as cli_main
from strategy import Action
from test_support import IsolatedStatsTestCase


def hand(*ranks: str) -> Hand:
    return Hand([Card(rank, suit) for rank, suit in zip(ranks, ("♠", "♥", "♦", "♣"))])


def run_rounds(rounds, draws, answers, trainer=None):
    trainer = trainer or Trainer(RuleConfig(), random.Random(1))
    round_queue = list(rounds)
    draw_queue = iter(draws)
    prompts = []
    output = StringIO()
    trainer.engine.start_round = lambda: (*round_queue.pop(0), False)
    trainer.engine._deal_card = lambda: next(draw_queue)

    def input_action(prompt):
        prompts.append(prompt)
        answer = answers.pop(0)
        print(f"{prompt}{answer}")
        return answer

    with patch("builtins.input", side_effect=input_action), redirect_stdout(output):
        for _ in rounds:
            trainer.play_round()
    return trainer, output.getvalue(), prompts


class TestTrainerTranscripts(IsolatedStatsTestCase):
    def test_splitting_fives_is_legal_but_marked_wrong(self):
        _, transcript, prompts = run_rounds(
            [(hand("5", "5"), hand("9", "7"))],
            [Card("10", "♦"), Card("2", "♣")], ["P"],
        )
        self.assertIn("P", prompts[0])
        self.assertIn("Correct play: Double", transcript)
        self.assertIn("Drew: 10♦", transcript)
        self.assertIn("(doubled)", transcript)

    def test_88_v6_plays_both_hands_to_resolution(self):
        _, transcript, _ = run_rounds(
            [(hand("8", "8"), hand("6", "10"))],
            [Card("2", "♠"), Card("10", "♦"), Card("3", "♥"), Card("9", "♣"), Card("5", "♠")],
            ["P", "D", "D"],
        )
        self.assertIn("Dealer final:", transcript)
        self.assertIn("Hand 2:", transcript)
        self.assertEqual(transcript.count("Correct play"), 0)
        self.assertEqual(transcript.count("Dealer final:"), 1)

    def test_resplit_to_three_hands(self):
        _, transcript, _ = run_rounds(
            [(hand("8", "8"), hand("6", "10"))],
            [Card("8", "♠"), Card("2", "♥"), Card("3", "♦"), Card("4", "♣"),
             Card("10", "♠"), Card("10", "♥"), Card("5", "♦")],
            ["P", "P", "D", "D", "S"],
        )
        self.assertIn("Hand 3:", transcript)
        self.assertEqual(transcript.count("Dealer final:"), 1)

    def test_resplit_to_four_hands_and_no_fifth_split(self):
        _, transcript, prompts = run_rounds(
            [(hand("8", "8"), hand("6", "10"))],
            [Card("8", "♠"), Card("8", "♥"), Card("8", "♦"), Card("8", "♣"),
             Card("8", "♠"), Card("8", "♥"), Card("5", "♦")],
            ["P", "P", "P", "S", "S", "S", "S"],
        )
        self.assertIn("Hand 4:", transcript)
        self.assertEqual(len(prompts), 7)
        self.assertTrue(all("P" not in prompt for prompt in prompts[3:]))

    def test_split_aces_auto_stand_and_ace_draw_allows_only_resplit(self):
        _, auto_transcript, auto_prompts = run_rounds(
            [(hand("A", "A"), hand("9", "10"))],
            [Card("2", "♠"), Card("5", "♥")],
            ["P"],
        )
        self.assertEqual(len(auto_prompts), 1)
        self.assertIn("Split! Hand 1: A♠, 2♠ = soft 13 (split aces — one card, auto-stand)",
                      auto_transcript)
        self.assertIn("Split! Queued hand: A♥ (card pending)", auto_transcript)
        self.assertIn("Player: A♥, 5♥ = soft 16", auto_transcript)
        self.assertIn("Hand 1:", auto_transcript)
        self.assertIn("Hand 2:", auto_transcript)
        self.assertIn("13 vs 19 - Lose", auto_transcript)
        self.assertIn("16 vs 19 - Lose", auto_transcript)
        self.assertNotIn("Blackjack", auto_transcript)

        _, resplit_transcript, resplit_prompts = run_rounds(
            [(hand("A", "A"), hand("9", "7"))],
            [Card("A", "♠"), Card("10", "♥"), Card("A", "♦"), Card("8", "♣"),
             Card("4", "♣"), Card("5", "♠"), Card("5", "♦")],
            ["P", "P", "P"],
        )
        self.assertEqual(resplit_prompts, [
            "Action [H/S/D/P/R]: ", "Action [P]: ", "Action [P]: "
        ])
        self.assertIn("Split aces", resplit_transcript)
        self.assertIn("Hand 4:", resplit_transcript)

    def test_split_ace_dealt_cards_remain_visible_in_hide_totals_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store, hide_totals=True)
            _, transcript, prompts = run_rounds(
                [(hand("A", "A"), hand("9", "10"))],
                [Card("2", "♠"), Card("5", "♥")],
                ["P"],
                trainer,
            )

        self.assertEqual(prompts, ["Action [H/S/D/P/R]: "])
        self.assertIn("Split! Hand 1: A♠, 2♠ (split aces — one card, auto-stand)", transcript)
        self.assertIn("Split! Queued hand: A♥ (card pending)", transcript)
        self.assertIn("Player: A♥, 5♥", transcript)
        split_lines = [line for line in transcript.splitlines() if line.startswith("Split! Hand")]
        self.assertTrue(all("=" not in line for line in split_lines))
        decision_player_lines = [line for line in transcript.splitlines()
                                 if line.startswith("Player:")]
        self.assertTrue(all("=" not in line for line in decision_player_lines))
        self.assertIn("13 vs 19 - Lose", transcript)
        self.assertIn("16 vs 19 - Lose", transcript)

    def test_split_limit_resets_between_rounds(self):
        deals = [
            (hand("8", "8"), hand("6", "10")),
            (hand("8", "8"), hand("6", "10")),
        ]
        draws = [Card(rank, suit) for rank, suit in [
            ("2", "♠"), ("3", "♥"), ("10", "♦"), ("9", "♣"), ("5", "♠"),
            ("2", "♠"), ("3", "♥"), ("10", "♦"), ("9", "♣"), ("5", "♠"),
        ]]
        _, _, prompts = run_rounds(deals, draws, ["P", "D", "D", "P", "D", "D"])
        self.assertEqual(sum("P" in prompt for prompt in prompts), 2)

    def test_surrender_no_draw_mixed_hands_and_all_done(self):
        _, single, _ = run_rounds(
            [(hand("10", "6"), hand("10", "6"))], [], ["R"]
        )
        self.assertIn("Surrender", single)
        self.assertIn("hole card revealed", single)
        self.assertNotIn("Dealer final:", single)

        _, mixed, _ = run_rounds(
            [(hand("8", "8"), hand("10", "6"))],
            [Card("10", "♠"), Card("7", "♥"), Card("5", "♦"), Card("2", "♣")],
            ["P", "S", "H", "S"],
        )
        self.assertIn("Dealer final:", mixed)
        self.assertIn("Action [H/S/D]:", mixed)
        self.assertNotIn("Action [H/S/D/R]", mixed)

        _, all_done, _ = run_rounds(
            [(hand("8", "8"), hand("10", "6"))],
            [Card("7", "♠"), Card("8", "♦"), Card("7", "♥"), Card("8", "♣")],
            ["P", "H", "H"],
        )
        self.assertIn("All hands busted or surrendered", all_done)
        self.assertEqual(all_done.count("Lose - Busted"), 2)
        self.assertNotIn("Dealer final:", all_done)

    def test_all_done_path_reveals_hole_card_once(self):
        trainer = Trainer(RuleConfig(), random.Random(1))
        player = hand("10", "6")
        dealer = hand("10", "6")
        trainer.engine.start_round = lambda: (player, dealer, False)
        with patch("builtins.input", return_value="R"), redirect_stdout(StringIO()):
            trainer.play_round()
        self.assertEqual(trainer.count.cards_seen, 1)
        self.assertEqual(trainer.count.running_count, 1)

    def test_wrong_answer_is_logged_and_chart_action_applied(self):
        trainer = Trainer(RuleConfig(), random.Random(2))
        trainer.engine.start_round = lambda: (hand("10", "6"), hand("10", "6"), False)
        output = StringIO()
        answers = iter(["S", "stats", "Q"])
        with patch("builtins.input", side_effect=lambda _prompt: next(answers)), redirect_stdout(output):
            trainer.run()
        transcript = output.getvalue()
        self.assertIn("Correct play: Surrender", transcript)
        self.assertIn("Applying correct play: Surrender", transcript)
        self.assertIn("Surrendered", transcript)
        self.assertIn("Accuracy: 0.0%", transcript)
        self.assertIn("Hard: 1", transcript)
        self.assertIn("16 v T: 1", transcript)
        self.assertIn("Top 10 misses:", transcript)
        self.assertIn("Current streak: 0", transcript)
        self.assertIn("Best streak: 0", transcript)

    def test_split_22_to_cap_fourth_pair_falls_back_to_hard_4(self):
        _, transcript, prompts = run_rounds(
            [(hand("2", "2"), hand("6", "10"))],
            [Card("2", "♠"), Card("2", "♥"), Card("2", "♦"), Card("10", "♦"),
             Card("2", "♣"), Card("10", "♣"), Card("2", "♠"), Card("10", "♠"),
             Card("2", "♥"), Card("10", "♥"), Card("10", "♦")],
            ["P", "P", "P", "S", "S", "H", "S", "H", "S", "H", "S"],
        )
        self.assertIn("Action [H/S/D]: S", transcript)
        self.assertIn("Correct play: Hit", transcript)
        self.assertIn("Applying correct play: Hit", transcript)
        self.assertIn("Drew: 10♦", transcript)
        self.assertEqual(len(prompts), 11)

    def test_split_88_at_cap_has_no_split_or_surrender(self):
        _, transcript, prompts = run_rounds(
            [(hand("8", "8"), hand("10", "6"))],
            [Card("8", "♠"), Card("8", "♥"), Card("8", "♦"),
             Card("2", "♣"), Card("2", "♠"), Card("2", "♥"), Card("10", "♦"),
             Card("2", "♣"), Card("10", "♠"), Card("2", "♥"), Card("10", "♦"),
             Card("10", "♠")],
            ["P", "P", "P", "S", "S", "H", "S", "H", "S", "H", "S"],
        )
        cap_prompts = prompts[3:]
        self.assertTrue(cap_prompts)
        self.assertEqual(cap_prompts[0], "Action [H/S/D]: ")
        self.assertTrue(all("P" not in prompt and "R" not in prompt for prompt in cap_prompts))
        self.assertIn("Action [H/S/D]: S", transcript)
        self.assertIn("Correct play: Hit", transcript)
        self.assertIn("Applying correct play: Hit", transcript)

    def test_split_77_v_t_post_split_79_has_no_surrender(self):
        """Inject a child hand; the chart correctly refuses to split 7,7 vs T."""
        split_child = hand("7", "9")
        split_child.is_split = True
        _, transcript, prompts = run_rounds(
            [(split_child, hand("10", "6"))],
            [Card("2", "♦"), Card("10", "♠")],
            ["S", "S"],
        )
        self.assertIn("Action [H/S/D]: S", transcript)
        self.assertIn("Correct play: Hit", transcript)
        self.assertIn("Applying correct play: Hit", transcript)
        self.assertNotIn("Action [H/S/D/R]", transcript)
        self.assertIn("7♠, 9♥ = 16", transcript)

    def test_original_t16_v_t_offers_and_applies_surrender(self):
        _, transcript, prompts = run_rounds(
            [(hand("10", "6"), hand("10", "6"))], [], ["H"]
        )
        self.assertEqual(prompts, ["Action [H/S/D/R]: "])
        self.assertIn("Correct play: Surrender", transcript)
        self.assertIn("Applying correct play: Surrender", transcript)
        self.assertIn("Surrendered", transcript)

    def test_hide_totals_keeps_split_decisions_hidden_and_resolution_visible(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store, hide_totals=True)
            _, transcript, _ = run_rounds(
                [(hand("8", "8"), hand("6", "10"))],
                [Card("2", "♠"), Card("10", "♦"), Card("3", "♥"),
                 Card("9", "♣"), Card("5", "♠")],
                ["P", "D", "D"],
                trainer,
            )

        player_displays = [line for line in transcript.splitlines()
                           if line.startswith(("Player:", "Split! New hand:"))]
        self.assertTrue(all("=" not in line for line in player_displays))
        self.assertIn("Player: 8♠, 8♥", transcript)
        self.assertIn("Player: 8♥, 3♥", transcript)
        self.assertIn("Split! Queued hand: 8♥ (card pending)", transcript)
        self.assertIn("20 vs 21 - Lose", transcript)

    def test_hide_totals_preserves_soft_miss_spot_label(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store, hide_totals=True)
            _, transcript, _ = run_rounds(
                [(hand("A", "4"), hand("A", "6"))],
                [Card("2", "♠"), Card("10", "♦")],
                ["S", "H", "S"],
                trainer,
            )

        player_displays = [line for line in transcript.splitlines() if line.startswith("Player:")]
        self.assertTrue(all("=" not in line for line in player_displays))
        self.assertIn("Correct play: Hit", transcript)
        self.assertEqual(trainer.stats.spot_misses["A,4 v A"], 1)

    def test_hide_totals_cli_flag_is_default_off_and_wired(self):
        self.assertFalse(Trainer(RuleConfig(), random.Random(1)).hide_totals)
        with patch("sys.argv", ["main.py", "--seed", "42", "--hide-totals"]), \
             patch.object(cli_main, "create_trainer") as create:
            cli_main.main()
        create.assert_called_once_with(seed=42, hide_totals=True, review=False,
                                       no_color=False, no_bell=False, count_quiz=False,
                                       deviations=False)

    def test_review_cli_flag_is_wired(self):
        with patch("sys.argv", ["main.py", "--review"]), \
                patch.object(cli_main, "create_trainer") as create:
            cli_main.main()
        create.assert_called_once_with(seed=None, hide_totals=False, review=True,
                                       no_color=False, no_bell=False, count_quiz=False,
                                       deviations=False)

    def test_display_flags_are_wired(self):
        with patch("sys.argv", ["main.py", "--no-color", "--no-bell"]), \
                patch.object(cli_main, "create_trainer") as create:
            cli_main.main()
        create.assert_called_once_with(seed=None, hide_totals=False, review=False,
                                       no_color=True, no_bell=True, count_quiz=False,
                                       deviations=False)

    def test_deviations_flag_is_wired(self):
        with patch("sys.argv", ["main.py", "--deviations"]), \
                patch.object(cli_main, "create_trainer") as create:
            cli_main.main()
        create.assert_called_once_with(seed=None, hide_totals=False, review=False,
                                       no_color=False, no_bell=False, count_quiz=False,
                                       deviations=True)

    def test_count_quiz_hides_round_count_and_uppercase_c_reveals_without_decision(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store,
                              count_quiz=True)
            trainer.engine.start_round = lambda: (hand("10", "7"), hand("6", "10"), False)
            output = StringIO()
            answers = iter(["C", "S", "Q"])
            with patch("builtins.input", side_effect=lambda _prompt: next(answers)), \
                    redirect_stdout(output):
                trainer.run()
            transcript = output.getvalue()
        self.assertEqual(transcript.count("RC:"), 1)
        self.assertIn("C count", transcript)
        self.assertEqual(trainer.stats.total_decisions, 1)

    def test_double_or_stand_input_doubles_and_is_reported_correct(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            _, transcript, _ = run_rounds(
                [(hand("A", "7"), hand("6", "10"))],
                [Card("10", "♠"), Card("8", "♥")],
                ["D"],
                trainer,
            )

        self.assertIn("Action [H/S/D/R]: D", transcript)
        self.assertIn("✓", transcript)
        self.assertIn("Drew: 10♠", transcript)
        self.assertIn("18 vs 24 - Win (doubled)", transcript)
        self.assertEqual(trainer.stats.correct_decisions, 1)

    def test_missed_double_or_stand_uses_matching_action_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            _, transcript, _ = run_rounds(
                [(hand("A", "7"), hand("6", "10"))],
                [Card("10", "♠"), Card("8", "♥")],
                ["H"],
                trainer,
            )

        self.assertIn("✗ MISS", transcript)
        self.assertIn("Correct play: Double", transcript)
        self.assertIn("Applying correct play: Double", transcript)
        self.assertIn("Drew: 10♠", transcript)
        self.assertIn("18 vs 24 - Win (doubled)", transcript)

    def test_rh_input_matches_original_surrender_recommendation(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            _, transcript, prompts = run_rounds(
                [(hand("10", "6"), hand("10", "6"))], [], ["R"], trainer
            )

        self.assertEqual(prompts, ["Action [H/S/D/R]: "])
        self.assertIn("Action [H/S/D/R]: R", transcript)
        self.assertIn("✓", transcript)
        self.assertNotIn("✗", transcript)
        self.assertEqual(trainer.stats.correct_decisions, 1)

    def test_double_is_rejected_by_prompt_when_not_legal(self):
        trainer = Trainer(RuleConfig(), random.Random(1))
        output = StringIO()
        answers = iter(["D", "S"])
        prompts = []
        with patch("builtins.input", side_effect=lambda prompt: (prompts.append(prompt),
                                                                 next(answers))[1]), \
             redirect_stdout(output):
            action = trainer.prompt_action([Action.HIT, Action.STAND])
        self.assertEqual(action, Action.STAND)
        self.assertEqual(prompts, ["Action [H/S]: ", "Action [H/S]: "])
        self.assertIn("Invalid key. Choose from: H/S", output.getvalue())

    def test_missed_double_shows_application_and_drawn_card(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(2), stats_store=store)
            trainer.engine.start_round = lambda: (hand("7", "4"), hand("6", "10"), False)
            trainer.engine._deal_card = lambda: Card("5", "♠")
            output = StringIO()
            answers = iter(["H", "stats", "Q"])

            def typed(prompt):
                answer = next(answers)
                print(f"{prompt}{answer}")
                return answer

            with patch("builtins.input", side_effect=typed), redirect_stdout(output):
                trainer.run()
        transcript = output.getvalue()
        self.assertIn("Applying correct play: Double", transcript)
        self.assertIn("Drew: 5♠", transcript)
        self.assertIn("Total decisions: 1", transcript)

    def test_blackjack_is_labeled_directly(self):
        trainer = Trainer(RuleConfig(), random.Random(2))
        trainer.engine.start_round = lambda: (hand("A", "K"), hand("9", "7"), False)
        output = StringIO()
        answers = iter(["Q"])
        with patch("builtins.input", side_effect=lambda _prompt: next(answers)), redirect_stdout(output):
            trainer.run()
        transcript = output.getvalue()
        self.assertIn("= Blackjack", transcript)
        self.assertNotIn("soft 21", transcript)

    def test_line_parser_accepts_lower_and_upper_action_keys_and_ignores_invalid(self):
        trainer = Trainer(RuleConfig(), random.Random(1))
        for key in ("h", "H"):
            with patch("builtins.input", return_value=key):
                self.assertEqual(trainer.prompt_action([Action.HIT, Action.STAND]), Action.HIT)

        trainer = Trainer(RuleConfig(), random.Random(1))
        output = StringIO()
        answers = iter(["x", "q", "v", "H"])
        with patch("builtins.input", side_effect=lambda _prompt: next(answers)), \
                redirect_stdout(output):
            action = trainer.prompt_action([Action.HIT, Action.STAND])
        self.assertEqual(action, Action.HIT)
        self.assertEqual(trainer.stats.total_decisions, 0)
        self.assertEqual(output.getvalue().count("Invalid key"), 3)

    def test_v_shows_stats_then_same_decision_continues(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            trainer.engine.start_round = lambda: (hand("10", "6"), hand("10", "6"), False)
            answers = iter(["V", "R", "Q"])
            prompts = []

            def typed(prompt):
                prompts.append(prompt)
                return next(answers)

            output = StringIO()
            with patch("builtins.input", side_effect=typed), redirect_stdout(output):
                trainer.run()
            saved = json.loads(Path(f"{temp}/stats.json").read_text())

        self.assertEqual(len(prompts), 3)
        self.assertIn("Total decisions: 0", output.getvalue())
        self.assertEqual(trainer.stats.total_decisions, 1)
        self.assertEqual(saved["lifetime"]["decisions"], 1)

    def test_q_during_decision_exits_and_persists_stats(self):
        with tempfile.TemporaryDirectory() as temp:
            stats_path = Path(temp) / "stats.json"
            decisions_path = Path(temp) / "decisions.jsonl"
            trainer = Trainer(RuleConfig(), random.Random(1),
                              stats_store=StatsStore(stats_path, decisions_path))
            trainer.engine.start_round = lambda: (hand("10", "6"), hand("10", "6"), False)
            answers = iter(["R", "Q"])
            with patch("builtins.input", side_effect=lambda _prompt: next(answers)), \
                    redirect_stdout(StringIO()):
                trainer.run()
            saved = json.loads(stats_path.read_text())
            self.assertTrue(decisions_path.exists())
        self.assertEqual(saved["lifetime"]["decisions"], 1)

    def test_tty_defaults_to_single_key_auto_continue(self):
        trainer = Trainer(RuleConfig(), random.Random(1))
        trainer.engine.start_round = lambda: (hand("10", "6"), hand("10", "6"), False)
        keys = iter(["S", "Q"])
        output = StringIO()
        with patch("trainer.sys.stdin", SimpleNamespace(isatty=lambda: True)), \
                patch.object(trainer, "_read_single_key", side_effect=lambda: next(keys)), \
                redirect_stdout(output):
            trainer.run()
        self.assertEqual(trainer.round_number, 2)
        self.assertTrue(trainer.auto_continue)
        self.assertIn("h/s/d/p/r • V stats • C count • Q quit • Ctrl+C quit", output.getvalue())
        self.assertNotIn("Enter=Next", output.getvalue())

    def test_review_mode_keeps_enter_to_continue(self):
        trainer = Trainer(RuleConfig(), random.Random(1), review=True)
        calls = []

        def round_once():
            calls.append(True)
            if len(calls) == 2:
                trainer.running = False

        trainer.play_round = round_once
        answers = iter(["", "Q"])
        output = StringIO()
        with patch("builtins.input", side_effect=lambda _prompt: next(answers)), \
                patch("trainer.sys.stdin", SimpleNamespace(isatty=lambda: True)), \
                redirect_stdout(output):
            trainer.run()
        self.assertEqual(len(calls), 2)
        self.assertFalse(trainer.auto_continue)
        self.assertIn("Enter continues to the next hand", output.getvalue())

    def test_non_tty_automatically_uses_line_mode(self):
        trainer = Trainer(RuleConfig(), random.Random(1))
        calls = []
        trainer.play_round = lambda: calls.append(True)
        output = StringIO()
        with patch("builtins.input", return_value="Q"), \
                patch("trainer.sys.stdin", SimpleNamespace(isatty=lambda: False)), \
                redirect_stdout(output):
            trainer.run()
        self.assertEqual(len(calls), 1)
        self.assertFalse(trainer.single_key_mode)
        self.assertFalse(trainer.auto_continue)
        self.assertIn("Enter continues to the next hand", output.getvalue())

    def test_raw_key_restores_terminal_after_keyboard_interrupt(self):
        class FakeTTY:
            def fileno(self):
                return 17

            def read(self, _count):
                raise KeyboardInterrupt

        import termios
        with patch("trainer.sys.stdin", FakeTTY()), \
                patch("termios.tcgetattr", return_value=["saved"]) as get_attrs, \
                patch("termios.tcsetattr") as set_attrs, \
                patch("tty.setraw") as set_raw:
            with self.assertRaises(KeyboardInterrupt):
                Trainer._read_single_key()
        get_attrs.assert_called_once_with(17)
        set_raw.assert_called_once_with(17)
        set_attrs.assert_called_once_with(17, termios.TCSADRAIN, ["saved"])

    def test_ctrl_c_in_raw_mode_restores_terminal_and_saves_stats(self):
        class FakeTTY:
            def fileno(self):
                return 19

            def isatty(self):
                return True

            def read(self, _count):
                raise KeyboardInterrupt

        import termios
        with tempfile.TemporaryDirectory() as temp:
            stats_path = Path(temp) / "stats.json"
            store = StatsStore(stats_path, Path(temp) / "decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            trainer.engine.start_round = lambda: (hand("10", "6"), hand("10", "6"), False)
            with patch("trainer.sys.stdin", FakeTTY()), \
                    patch("termios.tcgetattr", return_value=["saved"]), \
                    patch("termios.tcsetattr") as set_attrs, patch("tty.setraw"), \
                    redirect_stdout(StringIO()):
                trainer.run()
            saved = json.loads(stats_path.read_text())
        set_attrs.assert_called_once_with(19, termios.TCSADRAIN, ["saved"])
        self.assertEqual(saved["lifetime"]["decisions"], 0)

    def test_three_card_21_auto_stands_without_prompt_or_decision(self):
        with tempfile.TemporaryDirectory() as temp:
            stats_path = Path(temp) / "stats.json"
            store = StatsStore(stats_path, Path(temp) / "decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            trainer.engine.start_round = lambda: (hand("7", "7", "7"), hand("6", "10"), False)
            trainer.engine._deal_card = lambda: Card("5", "♠")
            output = StringIO()
            with patch("builtins.input", side_effect=AssertionError("21 must not prompt")), \
                    redirect_stdout(output):
                trainer.play_round()
            saved = json.loads(stats_path.read_text())

        self.assertIn("Auto-stand: 21", output.getvalue())
        self.assertIn("21 vs 21 - Push", output.getvalue())
        self.assertEqual(trainer.stats.total_decisions, 0)
        self.assertEqual(saved["lifetime"]["decisions"], 0)

    def test_double_to_21_auto_stands_without_followup_decision(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
            trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store)
            trainer.engine.start_round = lambda: (hand("7", "4"), hand("6", "10"), False)
            draws = iter([Card("10", "♠"), Card("5", "♥")])
            trainer.engine._deal_card = lambda: next(draws)
            output = StringIO()
            with patch("builtins.input", return_value="D"), redirect_stdout(output):
                trainer.play_round()
        transcript = output.getvalue()
        self.assertIn("Drew: 10♠", transcript)
        self.assertIn("Auto-stand: 21", transcript)
        self.assertEqual(trainer.stats.total_decisions, 1)

    def test_miss_color_bell_controls(self):
        class TTYOutput(StringIO):
            def isatty(self):
                return True

        def run_miss(*, no_color=False, no_bell=False, no_color_env=False):
            with tempfile.TemporaryDirectory() as temp:
                store = StatsStore(f"{temp}/stats.json", f"{temp}/decisions.jsonl")
                trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store,
                                  no_color=no_color, no_bell=no_bell)
                trainer.engine.start_round = lambda: (hand("7", "4"), hand("6", "10"), False)
                draws = iter([Card("5", "♠"), Card("5", "♥")])
                trainer.engine._deal_card = lambda: next(draws)
                output = TTYOutput()
                env = {"NO_COLOR": "1"} if no_color_env else {}
                with patch.dict(os.environ, env, clear=True), \
                        patch("builtins.input", return_value="H"), redirect_stdout(output):
                    trainer.play_round()
                return output.getvalue()

        colored = run_miss()
        self.assertIn("\033[1;31m✗ MISS\033[0m", colored)
        self.assertIn("\033[1;33mCorrect play: Double\033[0m", colored)
        self.assertIn("→ Applying correct play: Double", colored)
        self.assertIn("\a", colored)
        self.assertNotIn("✗ Correct play", colored)

        no_env_color = run_miss(no_color_env=True)
        self.assertNotIn("\033[", no_env_color)
        self.assertIn("\a", no_env_color)
        no_flag_color = run_miss(no_color=True)
        self.assertNotIn("\033[", no_flag_color)
        self.assertIn("\a", no_flag_color)
        no_bell = run_miss(no_bell=True)
        self.assertIn("\033[1;31m✗ MISS\033[0m", no_bell)
        self.assertNotIn("\a", no_bell)


if __name__ == "__main__":
    unittest.main(verbosity=2)
