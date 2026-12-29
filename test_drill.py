"""Tests for the table-derived decision-only flashcard drill."""

import json
import random
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from drill import (
    DRILL_FILTERS, DrillSpot, all_table_spots, generate_drill_deck,
    hard_naive_baseline, hand_mode_legal_actions, is_surprise_cell,
    pair_row_majority_action, read_drill_key, run_drill, run_hand_drill,
    soft_naive_baseline, spot_weight, _hand_spot_label,
    deviation_correct_action, deviation_drill_weight, run_deviation_drill,
)
from cards import Card
from drill_stats import DrillStatsStore
from engine import Engine
from hand import Hand
from trainer import Trainer
from deviations import DEVIATIONS, deviation_action, insurance_recommended
from hand import HandType
from rules import RuleConfig
from stats_store import resolve_stats_home
from strategy import Action, HARD_TOTALS, PAIRS, SOFT_TOTALS, UPCARD_ORDER, lookup_strategy
from test_support import IsolatedStatsTestCase


def _expected_cells(filter_name):
    cells = set()
    for total in sorted(total for total in HARD_TOTALS if total >= 5):
        for upcard in UPCARD_ORDER:
            action = lookup_strategy(HandType.HARD, total, upcard)
            cells.add((HandType.HARD.value, total, upcard, action.value))
    for total in sorted(total for total in SOFT_TOTALS if 13 <= total <= 20):
        for upcard in UPCARD_ORDER:
            action = lookup_strategy(HandType.SOFT, total, upcard)
            cells.add((HandType.SOFT.value, total, upcard, action.value))
    for rank in PAIRS:
        for upcard in UPCARD_ORDER:
            action = lookup_strategy(HandType.PAIR, rank, upcard)
            cells.add((HandType.PAIR.value, rank, upcard, action.value))

    def include(cell):
        hand_type, total, upcard, action_value = cell
        action = lookup_strategy(HandType(hand_type), total, upcard)
        if filter_name == "all":
            return True
        if filter_name == "exceptions":
            spot = next(s for s in all_table_spots() if s.key == cell)
            return is_surprise_cell(spot)
        if filter_name == "pairs":
            return hand_type == HandType.PAIR.value
        if filter_name == "soft":
            return hand_type == HandType.SOFT.value
        if filter_name == "doubles":
            return action in {Action.DOUBLE, Action.DOUBLE_OR_STAND}
        if filter_name == "surrender":
            return action == Action.SURRENDER_OR_HIT
        if filter_name == "weak":
            return False
        raise AssertionError(filter_name)
    return {cell for cell in cells if include(cell)}


class TestDrillCore(IsolatedStatsTestCase):
    def test_deck_cells_equal_strategy_tables_for_each_filter(self):
        self.assertEqual(set(DRILL_FILTERS), {
            "exceptions", "pairs", "soft", "doubles", "surrender", "all", "weak",
        })
        for filter_name in DRILL_FILTERS:
            deck_cells = {spot.key for spot in generate_drill_deck(filter_name)}
            self.assertEqual(deck_cells, _expected_cells(filter_name), filter_name)

    def test_lookup_derived_spot_checks_and_pair_five_presentation(self):
        self.assertEqual(lookup_strategy(HandType.PAIR, 5, "9"), Action.DOUBLE_OR_HIT)
        self.assertEqual(lookup_strategy(HandType.PAIR, 5, "T"), Action.HIT)
        self.assertEqual(lookup_strategy(HandType.PAIR, 11, "2"), Action.SPLIT)
        self.assertEqual(lookup_strategy(HandType.HARD, 16, "T"), Action.SURRENDER_OR_HIT)
        self.assertEqual(lookup_strategy(HandType.SOFT, 18, "6"), Action.DOUBLE_OR_STAND)
        five_five = next(s for s in generate_drill_deck("all") if s.label == "5,5 v 9")
        self.assertEqual(five_five.cards, ("5", "5"))
        self.assertNotEqual(five_five.action, Action.SPLIT)

    def test_derived_surprise_baselines_and_pair_majority(self):
        spots = {spot.label: spot for spot in all_table_spots()}
        self.assertEqual(spots["12 v 2"].action, Action.HIT)
        self.assertEqual(hard_naive_baseline(12, "2"), Action.STAND)
        self.assertTrue(is_surprise_cell(spots["12 v 2"]))
        self.assertEqual(spots["9,9 v 7"].action, Action.STAND)
        self.assertEqual(pair_row_majority_action(9), Action.SPLIT)
        self.assertTrue(is_surprise_cell(spots["9,9 v 7"]))
        self.assertEqual(spots["7,7 v 9"].action, Action.HIT)
        self.assertTrue(is_surprise_cell(spots["7,7 v 9"]))
        self.assertEqual(spots["5,5 v T"].action, Action.HIT)
        self.assertTrue(is_surprise_cell(spots["5,5 v T"]))
        self.assertEqual(sum(is_surprise_cell(s) for s in all_table_spots()
                             if s.label.startswith("T,T v ")), 0)
        self.assertEqual(sum(is_surprise_cell(s) for s in all_table_spots()
                             if s.label.startswith("A,9 v ")), 0)
        self.assertEqual(soft_naive_baseline(19), Action.STAND)

    def test_drill_stats_round_trip(self):
        path = resolve_stats_home() / "drill_stats_fixture.json"
        store = DrillStatsStore(path)
        store.record("16 v T", False)
        store.record("16 v T", True)
        loaded = DrillStatsStore(path)
        self.assertEqual(loaded.spot("16 v T")["attempts"], 2)
        self.assertEqual(loaded.spot("16 v T")["correct"], 1)
        self.assertEqual(loaded.spot("16 v T")["streak"], 1)
        self.assertTrue(loaded.spot("16 v T")["last_seen"])

    def test_scripted_five_answer_session_summary_and_hidden_totals(self):
        deck = generate_drill_deck("all")
        labels = ["5,5 v 9", "5,5 v T", "A,A v 2", "16 v T", "A,7 v 6"]
        sequence = [next(s for s in deck if s.label == label) for label in labels]
        sequence.append(sequence[0])  # A sixth card receives Q after the five answers.

        class FixedChoice:
            def __init__(self):
                self.remaining = list(sequence)

            def choice(self, values):
                if values and isinstance(values[0], DrillSpot):
                    return self.remaining.pop(0)
                return values[0]

            def choices(self, population, weights=None, k=1):
                return [self.remaining.pop(0)]

        store = DrillStatsStore(resolve_stats_home() / "drill_stats_fixture.json")
        answers = iter(["D", "D", "H", "R", "D", "Q"])
        output = StringIO()
        with redirect_stdout(output):
            summary = run_drill("all", store=store, rng=FixedChoice(),
                                input_fn=lambda _prompt: next(answers), output=print,
                                no_color=True, no_bell=True)
        transcript = output.getvalue()
        self.assertEqual((summary.attempts, summary.correct, summary.accuracy), (5, 3, 60.0))
        self.assertIn("Attempts: 5", transcript)
        self.assertIn("Correct: 3", transcript)
        self.assertIn("Accuracy: 60.0%", transcript)
        self.assertIn("Per-spot results (worst first):", transcript)
        player_lines = [line for line in transcript.splitlines() if line.startswith("Player:")]
        self.assertTrue(player_lines)
        self.assertTrue(all("=" not in line and "soft" not in line and "hard" not in line
                            for line in player_lines))

    def test_drill_preserves_play_stats_bytes(self):
        home = resolve_stats_home()
        play_stats = home / "stats.json"
        decisions = home / "decisions.jsonl"
        play_stats.write_bytes(b'{"lifetime":{"decisions":17,"correct":12}}\n')
        decisions.write_bytes(b'{"spot":"16 v T","was_correct":false}\n')
        before = (play_stats.read_bytes(), decisions.read_bytes())
        deck = generate_drill_deck("exceptions")

        class FirstSpot:
            def choice(self, values):
                return values[0] if values and isinstance(values[0], str) else deck[0]

            def choices(self, population, weights=None, k=1):
                return [population[0]]

        answers = iter(["H", "Q"])
        run_drill("exceptions", store=DrillStatsStore(), rng=FirstSpot(),
                  input_fn=lambda _prompt: next(answers), output=lambda _text: None,
                  no_color=True, no_bell=True)
        self.assertEqual((play_stats.read_bytes(), decisions.read_bytes()), before)
        self.assertTrue((home / "drill_stats.json").exists())

    def test_cli_default_drill_filter_is_exceptions(self):
        with patch("sys.argv", ["main.py", "--drill"]), \
                patch("main.run_drill") as run:
            import main
            main.main()
        self.assertEqual(run.call_args.args[0], "exceptions")

    def test_missed_spot_weight_bonus_resets_after_five_correct(self):
        store = DrillStatsStore(resolve_stats_home() / "weighting.json")
        spot = next(s for s in generate_drill_deck("exceptions") if s.label == "5,5 v 9")
        self.assertEqual(spot_weight(spot, store), 3)
        store.record(spot.label, False)
        self.assertEqual(spot_weight(spot, store), 8)
        for _ in range(5):
            store.record(spot.label, True)
        self.assertEqual(store.spot(spot.label)["streak"], 5)
        self.assertEqual(spot_weight(spot, store), 3)
        store.record(spot.label, False)
        self.assertEqual(spot_weight(spot, store), 8)

    def test_weak_filter_includes_below_ninety_percent_and_unresolved_recent_miss(self):
        store = DrillStatsStore(resolve_stats_home() / "weak.json")
        spot = next(s for s in all_table_spots() if s.label == "12 v 4")
        for _ in range(9):
            store.record(spot.label, True)
        store.record(spot.label, False)  # Exactly 90%, but a recent miss remains weak.
        self.assertEqual(store.spot(spot.label)["correct"] / store.spot(spot.label)["attempts"], 0.9)
        self.assertIn(spot.label, {s.label for s in generate_drill_deck("weak", store)})
        for _ in range(5):
            store.record(spot.label, True)
        self.assertNotIn(spot.label, {s.label for s in generate_drill_deck("weak", store)})

        below = next(s for s in all_table_spots() if s.label == "13 v 2")
        store.record(below.label, False)
        self.assertIn(below.label, {s.label for s in generate_drill_deck("weak", store)})

        all_spots = all_table_spots()
        for index, candidate in enumerate(all_spots):
            if index % 17 == 0:
                store.record(candidate.label, False)
        expected = set()
        for candidate in all_spots:
            stats = store.spot(candidate.label)
            attempts, correct, streak = stats["attempts"], stats["correct"], stats["streak"]
            if (attempts and correct / attempts < 0.9) or (attempts > correct and streak < 5):
                expected.add(candidate.key)
        self.assertEqual({s.key for s in generate_drill_deck("weak", store)}, expected)

    def test_tty_drill_input_reuses_raw_single_key_reader(self):
        output = StringIO()
        with patch("drill.sys.stdin", SimpleNamespace(isatty=lambda: True)), \
                patch.object(Trainer, "_read_single_key", return_value="h") as read_key, \
                redirect_stdout(output):
            key = read_drill_key()
        self.assertEqual(key, "h")
        read_key.assert_called_once_with()
        self.assertIn("Action [H/S/D/P/R, Q]", output.getvalue())


class TestDeviationDrill(IsolatedStatsTestCase):
    def test_drill_answers_use_same_live_index_evaluator(self):
        for row in DEVIATIONS:
            for tc_int in range(row.index - 3, row.index + 4):
                expected = deviation_correct_action(row.spot, tc_int)
                if row.spot == "INSURANCE":
                    self.assertEqual(expected == "INSURE", insurance_recommended(tc_int))
                    continue
                legal = [Action.HIT, Action.STAND, Action.DOUBLE, Action.SPLIT,
                         Action.SURRENDER_OR_HIT]
                live = deviation_action(row.spot, tc_int, row.basic_action, legal)
                self.assertEqual(expected, "R" if live == Action.SURRENDER_OR_HIT else live.value)

    def test_miss_bonus_and_five_correct_restore_base(self):
        store = DrillStatsStore(resolve_stats_home() / "deviation-weight.json")
        self.assertEqual(deviation_drill_weight("16 v T", store), 3)
        store.record("16 v T", False)
        self.assertEqual(deviation_drill_weight("16 v T", store), 8)
        for _ in range(5):
            store.record("16 v T", True)
        self.assertEqual(deviation_drill_weight("16 v T", store), 3)

    def test_scripted_deviation_card_and_stats_tripwire(self):
        home = resolve_stats_home()
        play_path, decisions_path = home / "stats.json", home / "decisions.jsonl"
        play_path.write_bytes(b'{"lifetime":{"decisions":8,"correct":7}}\n')
        decisions_path.write_bytes(b'{"was_correct":false}\n')
        before = play_path.read_bytes(), decisions_path.read_bytes()

        class FixedChoice:
            def choices(self, population, weights=None, k=1):
                return [(DEVIATIONS[1], 0)]

        answers = iter(["S", "Q"])
        output = StringIO()
        with redirect_stdout(output):
            summary = run_deviation_drill(
                store=DrillStatsStore(resolve_stats_home() / "deviation-test.json"),
                rng=FixedChoice(), input_fn=lambda _prompt: next(answers),
                no_color=True, no_bell=True)
        transcript = output.getvalue()
        self.assertIn("16 v T at TC +0", transcript)
        self.assertIn("Correct play: S", transcript)
        self.assertEqual((summary.attempts, summary.correct), (1, 1))
        self.assertEqual((play_path.read_bytes(), decisions_path.read_bytes()), before)

    def test_cli_dispatches_deviation_drill(self):
        with patch("sys.argv", ["main.py", "--drill", "deviations"]), \
                patch("main.run_deviation_drill") as run:
            import main
            main.main()
        run.assert_called_once()


def _scripted_engine(cards):
    engine = Engine(RuleConfig(), rng=random.Random(22))
    engine.shoe.cards = list(reversed(cards))
    engine.shoe.cut_position = 0
    return engine


def _run_hand(cards, answer_values, store=None):
    engine = _scripted_engine(cards)
    store = store or DrillStatsStore(resolve_stats_home() / "hand-drill.json")
    output = StringIO()
    answers = iter(answer_values)

    def scripted_input(prompt):
        print(prompt, end="")
        return next(answers)

    with redirect_stdout(output):
        summary = run_hand_drill(
            store=store, engine=engine, rng=engine.rng,
            input_fn=scripted_input, output=print,
            no_color=True, no_bell=True,
        )
    return engine, summary, output


class TestFullHandDrill(IsolatedStatsTestCase):
    def test_three_card_soft18_fallback_miss_applies_stand(self):
        cards = [Card("A", "♠"), Card("3", "♥"), Card("4", "♦"), Card("4", "♣"),
                 Card("8", "♠"), Card("2", "♦"), Card("3", "♣")]
        store = DrillStatsStore(resolve_stats_home() / "hand-ds.json")
        _, summary, output = _run_hand(cards, ["H", "H", "Q"], store)
        transcript = output.getvalue()
        self.assertIn("Player: A♠, 3♥", transcript)
        self.assertIn("Drew: 4♣", transcript)
        self.assertIn("✗ MISS", transcript)
        self.assertIn("Correct play: Stand", transcript)
        self.assertIn("Applying correct play: Stand", transcript)
        self.assertIn("s18 v 4", transcript)
        self.assertEqual((summary.attempts, summary.correct), (2, 1))
        self.assertEqual(store.spot("s18 v 4")["attempts"], 1)

    def test_three_card_hard16_surrender_fallback_miss_applies_hit(self):
        cards = [Card("10", "♠"), Card("4", "♥"), Card("10", "♦"), Card("2", "♣"),
                 Card("3", "♠"), Card("8", "♠"), Card("2", "♦"), Card("4", "♣")]
        _, summary, output = _run_hand(cards, ["H", "S", "S", "Q"])
        transcript = output.getvalue()
        self.assertIn("Correct play: Hit", transcript)
        self.assertIn("Applying correct play: Hit", transcript)
        self.assertIn("Drew: 3♠", transcript)
        self.assertIn("16 v T", transcript)
        self.assertEqual(summary.attempts, 3)

    def test_unavailable_double_and_surrender_are_ignored_without_decisions(self):
        cards = [Card("A", "♠"), Card("3", "♥"), Card("4", "♦"), Card("4", "♣"),
                 Card("8", "♠"), Card("2", "♦"), Card("3", "♣")]
        store = DrillStatsStore(resolve_stats_home() / "hand-illegal.json")
        _, summary, output = _run_hand(cards, ["H", "D", "R", "H", "Q"], store)
        transcript = output.getvalue()
        self.assertIn("Action [H/S]: ", transcript)
        self.assertIn("D unavailable for this hand", transcript)
        self.assertIn("R unavailable for this hand", transcript)
        self.assertIn("Correct play: Stand", transcript)
        self.assertEqual((summary.attempts, summary.correct), (2, 1))
        self.assertEqual(store.spot("s18 v 4")["attempts"], 1)

    def test_bust_ends_hand_and_21_auto_stands_without_extra_decision(self):
        bust_cards = [Card("10", "♠"), Card("2", "♥"), Card("2", "♦"), Card("K", "♣"),
                      Card("8", "♠"), Card("2", "♦"), Card("3", "♣")]
        _, bust_summary, bust_output = _run_hand(bust_cards, ["H", "Q"])
        self.assertIn("Busted — hand over.", bust_output.getvalue())
        self.assertEqual((bust_summary.attempts, bust_summary.correct), (1, 1))

        twenty_one_cards = [Card("7", "♠"), Card("4", "♥"), Card("6", "♦"), Card("10", "♣"),
                            Card("8", "♠"), Card("2", "♦"), Card("3", "♣")]
        store = DrillStatsStore(resolve_stats_home() / "hand-21.json")
        _, summary, output = _run_hand(twenty_one_cards, ["D", "Q"], store)
        self.assertIn("Auto-stand: 21", output.getvalue())
        self.assertEqual(summary.attempts, 1)
        self.assertEqual(sum(v["attempts"] for v in store.data["spots"].values()), 1)

    def test_dealt_blackjack_has_no_decision_and_split_ends_hand(self):
        blackjack_cards = [Card("A", "♠"), Card("K", "♥"), Card("9", "♦"),
                           Card("8", "♠"), Card("2", "♦"), Card("3", "♣")]
        _, blackjack_summary, blackjack_output = _run_hand(blackjack_cards, ["Q"])
        self.assertIn("Blackjack — no decision.", blackjack_output.getvalue())
        self.assertEqual(blackjack_summary.attempts, 0)

        split_cards = [Card("8", "♠"), Card("8", "♥"), Card("6", "♦"),
                       Card("8", "♣"), Card("2", "♦"), Card("3", "♣")]
        engine, split_summary, split_output = _run_hand(split_cards, ["P", "Q"])
        self.assertIn("(split — hand over)", split_output.getvalue())
        self.assertEqual((split_summary.attempts, split_summary.correct), (1, 1))
        self.assertEqual(len(engine.shoe.dealt_cards), 6)  # No cards dealt to split hands.

    def test_hand_mode_offered_actions_delegate_to_engine(self):
        engine = Engine(RuleConfig(), rng=random.Random(5))
        states = [
            Hand([Card("10", "♠"), Card("4", "♥")]),
            Hand([Card("10", "♠"), Card("4", "♥"), Card("2", "♦")]),
            Hand([Card("8", "♠"), Card("8", "♥")]),
            Hand([Card("8", "♠"), Card("5", "♥"), Card("2", "♦")]),
        ]
        for hand in states:
            self.assertEqual(hand_mode_legal_actions(engine, hand),
                             engine.get_legal_actions(hand, 0))
        self.assertIn(Action.DOUBLE, hand_mode_legal_actions(engine, states[0]))
        self.assertIn(Action.SURRENDER_OR_HIT, hand_mode_legal_actions(engine, states[0]))
        self.assertNotIn(Action.DOUBLE, hand_mode_legal_actions(engine, states[1]))
        self.assertNotIn(Action.SURRENDER_OR_HIT, hand_mode_legal_actions(engine, states[1]))
        self.assertIn(Action.SPLIT, hand_mode_legal_actions(engine, states[2]))

    def test_hand_spot_labels_keep_hard_soft_and_face_cards_distinct(self):
        hard18 = Hand([Card("10", "♠"), Card("8", "♦")])
        soft18 = Hand([Card("A", "♥"), Card("7", "♣")])
        multi_soft18 = Hand([Card("A", "♥"), Card("3", "♣"), Card("4", "♦")])
        ten_up = Card("K", "♠")
        self.assertEqual(_hand_spot_label(hard18, ten_up), "18 v T")
        self.assertEqual(_hand_spot_label(soft18, ten_up), "A,7 v T")
        self.assertEqual(_hand_spot_label(multi_soft18, ten_up), "s18 v T")

    def test_hand_drill_preserves_play_stats_bytes(self):
        home = resolve_stats_home()
        play_stats = home / "stats.json"
        decisions = home / "decisions.jsonl"
        play_stats.write_bytes(b'{"lifetime":{"decisions":29,"correct":21}}\n')
        decisions.write_bytes(b'{"spot":"18 v T","was_correct":false}\n')
        before = play_stats.read_bytes(), decisions.read_bytes()
        cards = [Card("10", "♠"), Card("8", "♥"), Card("10", "♦"),
                 Card("8", "♠"), Card("2", "♦"), Card("3", "♣")]
        _run_hand(cards, ["S", "Q"], DrillStatsStore())
        self.assertEqual((play_stats.read_bytes(), decisions.read_bytes()), before)

    def test_main_dispatches_hand_mode(self):
        with patch("sys.argv", ["main.py", "--drill", "hand"]), \
                patch("main.run_hand_drill") as run:
            import main
            main.main()
        run.assert_called_once()
