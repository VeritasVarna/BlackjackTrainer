"""Comprehensive tests for the blackjack trainer."""

import random
import unittest

from cards import Card, Deck, Shoe
from engine import Engine, Outcome
from hand import Hand, HandType
from rules import RuleConfig
from strategy import (Action, lookup_strategy, get_fallback_action, get_upcard_index,
                      is_action_correct, PAIRS, HARD_TOTALS)
from stats import Stats


class TestCards(unittest.TestCase):
    """Test card, deck, and shoe functionality."""
    
    def test_card_values(self):
        """Test card value calculation."""
        self.assertEqual(Card('2', '♠').value, 2)
        self.assertEqual(Card('10', '♥').value, 10)
        self.assertEqual(Card('J', '♦').value, 10)
        self.assertEqual(Card('Q', '♣').value, 10)
        self.assertEqual(Card('K', '♠').value, 10)
        self.assertEqual(Card('A', '♥').value, 11)
    
    def test_card_properties(self):
        """Test card properties."""
        self.assertTrue(Card('A', '♠').is_ace)
        self.assertTrue(Card('10', '♥').is_ten)
        self.assertTrue(Card('K', '♦').is_ten)
        self.assertFalse(Card('7', '♣').is_ten)
        self.assertFalse(Card('7', '♣').is_ace)
    
    def test_deck_size(self):
        """Test deck has 52 cards."""
        deck = Deck()
        self.assertEqual(len(deck.cards), 52)
    
    def test_shoe_initialization(self):
        """Test shoe initialization with multiple decks."""
        shoe = Shoe(6, 0.75, random.Random(42))
        self.assertEqual(len(shoe.cards), 6 * 52)

    def test_full_shoe_uses_one_fisher_yates_pass(self):
        class CountingRandom(random.Random):
            def __init__(self):
                super().__init__(42)
                self.calls = 0

            def randint(self, a, b):
                self.calls += 1
                return super().randint(a, b)

        rng = CountingRandom()
        shoe = Shoe(6, 0.75, rng)
        self.assertEqual(len(shoe.cards), 312)
        self.assertEqual(rng.calls, 311)
    
    def test_shoe_deal(self):
        """Test dealing from shoe."""
        shoe = Shoe(6, 0.75, random.Random(42))
        initial_count = len(shoe.cards)
        card = shoe.deal()
        self.assertEqual(len(shoe.cards), initial_count - 1)
        self.assertEqual(len(shoe.dealt_cards), 1)
    
    def test_shoe_reshuffle(self):
        """Test shoe reshuffles at penetration."""
        shoe = Shoe(6, 0.75, random.Random(42))
        # Deal past cut card
        for _ in range(300):
            shoe.deal()
        self.assertTrue(shoe.needs_reshuffle())
        shoe.reshuffle_if_needed()
        self.assertEqual(len(shoe.cards), 6 * 52)
    
    def test_seeded_rng(self):
        """Test seeded RNG gives deterministic deals."""
        shoe1 = Shoe(6, 0.75, random.Random(42))
        shoe2 = Shoe(6, 0.75, random.Random(42))
        
        card1 = shoe1.deal()
        card2 = shoe2.deal()
        
        self.assertEqual(card1.rank, card2.rank)
        self.assertEqual(card1.suit, card2.suit)


class TestHand(unittest.TestCase):
    """Test hand functionality."""
    
    def test_hard_total(self):
        """Test hard total calculation."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        hand.add_card(Card('6', '♥'))
        total, is_soft = hand.value()
        self.assertEqual(total, 16)
        self.assertFalse(is_soft)
    
    def test_soft_total(self):
        """Test soft total with ace."""
        hand = Hand()
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('7', '♥'))
        total, is_soft = hand.value()
        self.assertEqual(total, 18)
        self.assertTrue(is_soft)
    
    def test_ace_transition(self):
        """Test ace transitions from soft to hard."""
        hand = Hand()
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('7', '♥'))
        hand.add_card(Card('5', '♦'))
        total, is_soft = hand.value()
        self.assertEqual(total, 13)
        self.assertFalse(is_soft)  # Ace becomes hard
    
    def test_multi_ace_hand(self):
        """Test hand with multiple aces."""
        hand = Hand()
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('A', '♥'))
        hand.add_card(Card('9', '♦'))
        total, is_soft = hand.value()
        self.assertEqual(total, 21)
        self.assertTrue(is_soft)  # One ace is 11, one is 1, so still soft
    
    def test_blackjack_detection(self):
        """Test blackjack detection."""
        hand = Hand()
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('K', '♥'))
        self.assertTrue(hand.is_blackjack())
    
    def test_blackjack_not_after_split(self):
        """Test blackjack not counted after split."""
        hand = Hand(is_split=True)
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('K', '♥'))
        self.assertFalse(hand.is_blackjack())
    
    def test_bust_detection(self):
        """Test bust detection."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        hand.add_card(Card('6', '♥'))
        hand.add_card(Card('K', '♦'))
        self.assertTrue(hand.is_busted())
    
    def test_pair_detection(self):
        """Test pair detection."""
        hand = Hand()
        hand.add_card(Card('8', '♠'))
        hand.add_card(Card('8', '♥'))
        self.assertTrue(hand.is_pair())
    
    def test_hand_types(self):
        """Test hand type classification."""
        hard_hand = Hand()
        hard_hand.add_card(Card('10', '♠'))
        hard_hand.add_card(Card('6', '♥'))
        self.assertEqual(hard_hand.get_hand_type(), HandType.HARD)
        
        soft_hand = Hand()
        soft_hand.add_card(Card('A', '♠'))
        soft_hand.add_card(Card('7', '♥'))
        self.assertEqual(soft_hand.get_hand_type(), HandType.SOFT)
        
        pair_hand = Hand()
        pair_hand.add_card(Card('8', '♠'))
        pair_hand.add_card(Card('8', '♥'))
        self.assertEqual(pair_hand.get_hand_type(), HandType.PAIR)
    
    def test_can_double(self):
        """Test double eligibility."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        hand.add_card(Card('6', '♥'))
        self.assertTrue(hand.can_double())
        
        hand.add_card(Card('5', '♦'))
        self.assertFalse(hand.can_double())
    
    def test_can_surrender(self):
        """Test surrender eligibility."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        hand.add_card(Card('6', '♥'))
        self.assertTrue(hand.can_surrender())
        
        hand.add_card(Card('5', '♦'))
        self.assertFalse(hand.can_surrender())


class TestStrategy(unittest.TestCase):
    """Test basic strategy lookup."""
    
    def test_upcard_index(self):
        """Test upcard index mapping."""
        self.assertEqual(get_upcard_index('2'), 0)
        self.assertEqual(get_upcard_index('9'), 7)
        self.assertEqual(get_upcard_index('T'), 8)
        self.assertEqual(get_upcard_index('10'), 8)
        self.assertEqual(get_upcard_index('A'), 9)
    
    def test_spot_check_16_v_10(self):
        """Test 16 vs 10 -> Surrender else hit."""
        action = lookup_strategy(HandType.HARD, 16, 'T')
        self.assertEqual(action, Action.SURRENDER_OR_HIT)
    
    def test_spot_check_10_v_T(self):
        """Test 10 vs T -> Hit under S17."""
        action = lookup_strategy(HandType.HARD, 10, 'T')
        self.assertEqual(action, Action.HIT)

    def test_spot_check_10_v_8(self):
        self.assertEqual(lookup_strategy(HandType.HARD, 10, '8'), Action.DOUBLE_OR_HIT)

    def test_spot_check_10_v_9(self):
        self.assertEqual(lookup_strategy(HandType.HARD, 10, '9'), Action.DOUBLE_OR_HIT)

    def test_spot_check_10_v_A(self):
        self.assertEqual(lookup_strategy(HandType.HARD, 10, 'A'), Action.HIT)
    
    def test_spot_check_11_v_A(self):
        """Test 11 vs A -> Hit (correct for S17)."""
        action = lookup_strategy(HandType.HARD, 11, 'A')
        self.assertEqual(action, Action.HIT)
    
    def test_spot_check_A7_v_6(self):
        """Test A,7 vs 6 -> Double else stand."""
        action = lookup_strategy(HandType.SOFT, 18, '6')
        self.assertEqual(action, Action.DOUBLE_OR_STAND)

    def test_spot_check_A4_v_4(self):
        self.assertEqual(lookup_strategy(HandType.SOFT, 15, "4"), Action.DOUBLE_OR_HIT)

    def test_spot_check_A5_v_4(self):
        self.assertEqual(lookup_strategy(HandType.SOFT, 16, "4"), Action.DOUBLE_OR_HIT)

    def test_ev_oracle_wide_margin_sanity(self):
        from ev_oracle import ev_for_cell

        rng = random.Random(12345)
        stand = ev_for_cell("10,K", "6", Action.STAND, 5_000, rng)
        hit = ev_for_cell("10,K", "6", Action.HIT, 5_000, rng)
        self.assertGreater(stand.mean - hit.mean, 1.0)

    def test_action_equivalence_matrix(self):
        inputs = {
            "H": Action.HIT,
            "S": Action.STAND,
            "D": Action.DOUBLE,
            "R": Action.SURRENDER_OR_HIT,
        }
        cells = {
            "H": Action.HIT,
            "S": Action.STAND,
            "D": Action.DOUBLE_OR_HIT,
            "Ds": Action.DOUBLE_OR_STAND,
            "Rh": Action.SURRENDER_OR_HIT,
        }
        for input_name, user_action in inputs.items():
            for cell_name, chart_action in cells.items():
                for can_double in (False, True):
                    for can_surrender in (False, True):
                        if cell_name == "Rh":
                            expected_action = (Action.SURRENDER_OR_HIT if can_surrender
                                               else Action.HIT)
                        elif cell_name == "D":
                            expected_action = (Action.DOUBLE if can_double
                                               else Action.HIT)
                        elif cell_name == "Ds":
                            expected_action = (Action.DOUBLE if can_double
                                               else Action.STAND)
                        else:
                            expected_action = chart_action
                        with self.subTest(input=input_name, cell=cell_name,
                                          can_double=can_double,
                                          can_surrender=can_surrender):
                            self.assertEqual(
                                is_action_correct(user_action, chart_action,
                                                  can_double, can_surrender),
                                user_action == expected_action,
                            )
    
    def test_spot_check_99_v_7(self):
        """Test 9,9 vs 7 -> Stand."""
        action = lookup_strategy(HandType.PAIR, 9, '7')
        self.assertEqual(action, Action.STAND)
    
    def test_spot_check_44_v_6(self):
        """Test 4,4 vs 6 -> Split."""
        action = lookup_strategy(HandType.PAIR, 4, '6')
        self.assertEqual(action, Action.SPLIT)
    
    def test_spot_check_55_v_9(self):
        """Test 5,5 vs 9 -> Double (treated as hard 10)."""
        action = lookup_strategy(HandType.PAIR, 5, '9')
        # Should be treated as hard 10
        self.assertEqual(action, Action.DOUBLE_OR_HIT)
    
    def test_spot_check_55_v_T(self):
        """Test 5,5 vs T -> Hit (treated as hard 10 under S17)."""
        action = lookup_strategy(HandType.PAIR, 5, 'T')
        self.assertEqual(action, Action.HIT)
    
    def test_spot_check_55_v_A(self):
        """Test 5,5 vs A -> Hit (treated as hard 10)."""
        action = lookup_strategy(HandType.PAIR, 5, 'A')
        self.assertEqual(action, Action.HIT)
    
    def test_spot_check_1010_v_6(self):
        """Test 10,10 vs 6 -> Stand (never split)."""
        action = lookup_strategy(HandType.PAIR, 10, '6')
        self.assertEqual(action, Action.STAND)
    
    def test_spot_check_66_v_2(self):
        """Test 6,6 vs 2 -> Split."""
        action = lookup_strategy(HandType.PAIR, 6, '2')
        self.assertEqual(action, Action.SPLIT)
    
    def test_spot_check_AA_v_2(self):
        """Test A,A vs 2 -> Split."""
        action = lookup_strategy(HandType.PAIR, 11, '2')
        self.assertEqual(action, Action.SPLIT)
    
    def test_pairs_table_no_collisions(self):
        """Test that PAIRS table keys don't collide with hand totals."""
        # PAIRS table uses card values: 2,3,4,6,7,8,9,10,11
        # Hand totals that could collide: 2,3,4,6,7,8,9,10,11
        # But pairs with these totals have different meanings:
        # - Pair 2,2 = 4 total but PAIRS key is 2 (card value)
        # - Pair 6,6 = 12 total but PAIRS key is 6 (card value)
        # - Pair A,A = 12 total but PAIRS key is 11 (card value)
        # Verify 6,6 and A,A don't collide in PAIRS table
        
        # 6,6 uses key 6 (card value)
        action_66 = PAIRS[6][0]  # vs 2
        self.assertEqual(action_66, Action.SPLIT)
        
        # A,A uses key 11 (card value)  
        action_AA = PAIRS[11][0]  # vs 2
        self.assertEqual(action_AA, Action.SPLIT)
        
        # They have different entries in the PAIRS table
        self.assertNotEqual(PAIRS[6], PAIRS[11])
        
        # Neither collides with hand total 12 in HARD_TOTALS
        action_hard_12 = HARD_TOTALS[12][0]  # hard 12 vs 2
        self.assertEqual(action_hard_12, Action.HIT)
    
    def test_chart_completeness_hard(self):
        """Test all reachable hard two-card totals have chart entries."""
        from strategy import HARD_TOTALS, UPCARD_ORDER

        for total in range(4, 22):
            self.assertIn(total, HARD_TOTALS)
            self.assertEqual(len(HARD_TOTALS[total]), len(UPCARD_ORDER))
    
    def test_chart_completeness_soft(self):
        """Test soft totals chart has entries for all combos."""
        from strategy import SOFT_TOTALS, UPCARD_ORDER
        
        for total in range(12, 22):
            self.assertIn(total, SOFT_TOTALS)
            self.assertEqual(len(SOFT_TOTALS[total]), len(UPCARD_ORDER))
    
    def test_chart_completeness_pairs(self):
        """Test pairs chart has entries for all combos."""
        from strategy import PAIRS, UPCARD_ORDER
        
        self.assertEqual(set(PAIRS), set(range(2, 12)))
        for rank, actions in PAIRS.items():
            if actions is not None:  # 5,5 is None (treated as hard)
                self.assertEqual(len(actions), len(UPCARD_ORDER))

    def test_pair_split_cap_fallback_is_derived_from_hard_table(self):
        """Every non-ace pair fallback equals its hard-total table cell."""
        from strategy import UPCARD_ORDER

        ranks = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6,
                 "7": 7, "8": 8, "9": 9, "T": 10}
        for label, rank_value in ranks.items():
            hard_total = 2 * rank_value
            for upcard in UPCARD_ORDER:
                with self.subTest(pair=label, upcard=upcard):
                    expected = lookup_strategy(HandType.HARD, hard_total, upcard)
                    actual = lookup_strategy(
                        HandType.PAIR, rank_value, upcard, split_available=False
                    )
                    # At the cap the post-split hand cannot surrender. Apply
                    # that identical availability context to both chart cells.
                    expected = get_fallback_action(expected, can_double=True, can_surrender=False)
                    actual = get_fallback_action(actual, can_double=True, can_surrender=False)
                    self.assertEqual(actual, expected)

    def test_pair_of_aces_at_split_cap_stands_without_pair_table_lookup(self):
        self.assertEqual(
            lookup_strategy(HandType.PAIR, 11, "2", split_available=False), Action.STAND
        )

    def test_engine_uses_hard_chart_when_pair_cannot_split(self):
        engine = Engine(RuleConfig(), random.Random(4))
        legal = [Action.HIT, Action.STAND, Action.DOUBLE]
        cases = [
            (("2", "2"), "2", Action.HIT),
            (("3", "3"), "6", Action.HIT),
            (("4", "4"), "5", Action.HIT),
            (("5", "5"), "9", Action.DOUBLE),
            (("6", "6"), "2", Action.HIT),
            (("6", "6"), "4", Action.STAND),
            (("7", "7"), "3", Action.STAND),
            (("7", "7"), "10", Action.HIT),
            (("8", "8"), "9", Action.HIT),
            (("8", "8"), "10", Action.HIT),
            (("9", "9"), "7", Action.STAND),
            (("10", "10"), "6", Action.STAND),
        ]
        for pair, upcard, expected in cases:
            with self.subTest(pair=pair, upcard=upcard):
                hand = Hand([Card(pair[0], "♠"), Card(pair[1], "♥")])
                self.assertEqual(
                    engine.get_correct_action(hand, Card(upcard, "♦"), legal), expected
                )
    
    def test_fallback_double_to_hit(self):
        """Test double falls back to hit when not available."""
        action = get_fallback_action(Action.DOUBLE_OR_HIT, can_double=False, can_surrender=True)
        self.assertEqual(action, Action.HIT)
    
    def test_fallback_double_to_stand(self):
        """Test double falls back to stand when not available."""
        action = get_fallback_action(Action.DOUBLE_OR_STAND, can_double=False, can_surrender=True)
        self.assertEqual(action, Action.STAND)
    
    def test_fallback_surrender_to_hit(self):
        """Test surrender falls back to hit when not available."""
        action = get_fallback_action(Action.SURRENDER_OR_HIT, can_double=True, can_surrender=False)
        self.assertEqual(action, Action.HIT)

    def test_soft_double_stand_fallback_is_availability_based(self):
        hand = Hand()
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('2', '♥'))
        hand.add_card(Card('5', '♦'))
        upcard = Card('6', '♣')
        engine = Engine(RuleConfig(), random.Random(11))
        legal = engine.get_legal_actions(hand, 0)

        self.assertEqual(Action.DOUBLE, Action.DOUBLE_OR_HIT)
        self.assertNotIn(Action.DOUBLE, legal)
        self.assertEqual(engine.get_correct_action(hand, upcard, legal), Action.STAND)


class TestEngine(unittest.TestCase):
    """Test game engine functionality."""
    
    def setUp(self):
        """Set up test engine."""
        self.config = RuleConfig()
        self.engine = Engine(self.config, random.Random(42))

    def test_late_surrender_only_on_original_first_two_cards(self):
        original = Hand([Card('10', '♠'), Card('6', '♥')])
        split_hard = Hand([Card('7', '♠'), Card('9', '♥')], is_split=True)
        split_soft = Hand([Card('8', '♠'), Card('A', '♥')], is_split=True)
        upcard = Card('10', '♦')

        original_actions = self.engine.get_legal_actions(original, split_count=0)
        hard_actions = self.engine.get_legal_actions(split_hard, split_count=3)
        soft_actions = self.engine.get_legal_actions(split_soft, split_count=3)

        self.assertIn(Action.SURRENDER_OR_HIT, original_actions)
        self.assertEqual(
            self.engine.get_correct_action(original, upcard, original_actions),
            Action.SURRENDER_OR_HIT,
        )
        self.assertNotIn(Action.SURRENDER_OR_HIT, hard_actions)
        self.assertEqual(
            self.engine.get_correct_action(split_hard, upcard, hard_actions), Action.HIT
        )
        self.assertNotIn(Action.SURRENDER_OR_HIT, soft_actions)
        self.assertEqual(soft_actions, [Action.HIT, Action.STAND, Action.DOUBLE])
    
    def test_dealer_peek_on_ace(self):
        """Test dealer peeks on ace upcard."""
        dealer_hand = Hand()
        dealer_hand.add_card(Card('A', '♠'))
        dealer_hand.add_card(Card('K', '♥'))
        self.assertTrue(self.engine.dealer_peek(dealer_hand))
    
    def test_dealer_peek_on_ten(self):
        """Test dealer peeks on 10-value upcard."""
        dealer_hand = Hand()
        dealer_hand.add_card(Card('10', '♠'))
        dealer_hand.add_card(Card('A', '♥'))
        self.assertTrue(self.engine.dealer_peek(dealer_hand))
    
    def test_dealer_no_peek_on_other(self):
        """Test dealer doesn't peek on other upcards."""
        dealer_hand = Hand()
        dealer_hand.add_card(Card('7', '♠'))
        dealer_hand.add_card(Card('A', '♥'))
        self.assertFalse(self.engine.dealer_peek(dealer_hand))
    
    def test_dealer_stands_on_soft_17(self):
        """Test dealer stands on soft 17 (S17)."""
        dealer_hand = Hand()
        dealer_hand.add_card(Card('A', '♠'))
        dealer_hand.add_card(Card('6', '♥'))
        completed = self.engine.play_dealer(dealer_hand)
        total, is_soft = completed.value()
        self.assertEqual(total, 17)
        self.assertTrue(is_soft)
    
    def test_dealer_hits_on_soft_16(self):
        """Test dealer hits on soft 16."""
        dealer_hand = Hand()
        dealer_hand.add_card(Card('A', '♠'))
        dealer_hand.add_card(Card('5', '♥'))
        completed = self.engine.play_dealer(dealer_hand)
        total, _ = completed.value()
        self.assertGreater(total, 16)
    
    def test_resolve_hand_bust(self):
        """Test resolving a busted hand."""
        player_hand = Hand()
        player_hand.add_card(Card('10', '♠'))
        player_hand.add_card(Card('K', '♥'))
        player_hand.add_card(Card('5', '♦'))
        
        dealer_hand = Hand()
        dealer_hand.add_card(Card('10', '♣'))
        dealer_hand.add_card(Card('9', '♦'))
        
        outcome = self.engine.resolve_hand(player_hand, dealer_hand)
        self.assertEqual(outcome, Outcome.LOSE)
    
    def test_resolve_hand_win(self):
        """Test resolving a winning hand."""
        player_hand = Hand()
        player_hand.add_card(Card('10', '♠'))
        player_hand.add_card(Card('9', '♥'))
        
        dealer_hand = Hand()
        dealer_hand.add_card(Card('10', '♣'))
        dealer_hand.add_card(Card('8', '♦'))
        
        outcome = self.engine.resolve_hand(player_hand, dealer_hand)
        self.assertEqual(outcome, Outcome.WIN)
    
    def test_resolve_hand_push(self):
        """Test resolving a push."""
        player_hand = Hand()
        player_hand.add_card(Card('10', '♠'))
        player_hand.add_card(Card('9', '♥'))
        
        dealer_hand = Hand()
        dealer_hand.add_card(Card('10', '♣'))
        dealer_hand.add_card(Card('9', '♦'))
        
        outcome = self.engine.resolve_hand(player_hand, dealer_hand)
        self.assertEqual(outcome, Outcome.PUSH)
    
    def test_apply_hit(self):
        """Test applying hit action."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        dealer_upcard = Card('7', '♥')
        
        new_hand, should_continue = self.engine.apply_action(hand, Action.HIT, dealer_upcard)
        self.assertIsNone(new_hand)
        self.assertTrue(should_continue)
        self.assertEqual(len(hand.cards), 2)
    
    def test_apply_stand(self):
        """Test applying stand action."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        hand.add_card(Card('9', '♥'))
        dealer_upcard = Card('7', '♥')
        
        new_hand, should_continue = self.engine.apply_action(hand, Action.STAND, dealer_upcard)
        self.assertIsNone(new_hand)
        self.assertFalse(should_continue)
    
    def test_apply_double(self):
        """Test applying double action."""
        hand = Hand()
        hand.add_card(Card('10', '♠'))
        hand.add_card(Card('6', '♥'))
        dealer_upcard = Card('7', '♥')
        
        new_hand, should_continue = self.engine.apply_action(hand, Action.DOUBLE, dealer_upcard)
        self.assertIsNone(new_hand)
        self.assertFalse(should_continue)
        self.assertEqual(len(hand.cards), 3)
    
    def test_apply_split(self):
        """Test applying split action."""
        hand = Hand()
        hand.add_card(Card('8', '♠'))
        hand.add_card(Card('8', '♥'))
        dealer_upcard = Card('7', '♥')
        
        new_hand, should_continue = self.engine.apply_action(hand, Action.SPLIT, dealer_upcard)
        self.assertIsNotNone(new_hand)
        self.assertTrue(should_continue)
        self.assertEqual(len(hand.cards), 2)  # Original hand now has 2 cards
        self.assertEqual(len(new_hand.cards), 1)  # Second hand is still pending.
        self.engine.prepare_split_hand(new_hand)
        self.assertEqual(len(new_hand.cards), 2)
    
    def test_apply_split_aces(self):
        """Test split aces get one card each."""
        hand = Hand()
        hand.add_card(Card('A', '♠'))
        hand.add_card(Card('A', '♥'))
        dealer_upcard = Card('7', '♥')
        
        new_hand, should_continue = self.engine.apply_action(hand, Action.SPLIT, dealer_upcard)
        self.assertIsNotNone(new_hand)
        self.assertFalse(should_continue)  # No further actions on split aces
        self.assertEqual(len(hand.cards), 2)
        self.assertEqual(len(new_hand.cards), 1)
        self.engine.prepare_split_hand(new_hand)
        self.assertEqual(len(new_hand.cards), 2)
    
    def test_start_round(self):
        """Test starting a round."""
        player_hand, dealer_hand, reshuffled = self.engine.start_round()
        self.assertEqual(len(player_hand.cards), 2)
        self.assertEqual(len(dealer_hand.cards), 2)
        self.assertFalse(reshuffled)  # First round shouldn't reshuffle

    def test_reshuffle_clears_histories_and_notifies_hook(self):
        engine = Engine(RuleConfig(), random.Random(7))
        for _ in range(234):
            engine._deal_card()

        events = []
        engine.set_reshuffle_hook(
            lambda: events.append((len(engine.dealt_history), engine.shoe.cards_dealt()))
        )
        _, _, reshuffled = engine.start_round()

        self.assertTrue(reshuffled)
        self.assertEqual(events, [(0, 0)])
        self.assertEqual(len(engine.dealt_history), 4)
        self.assertEqual(engine.shoe.cards_dealt(), 4)


class TestStats(unittest.TestCase):
    """Test statistics tracking."""
    
    def test_record_correct_decision(self):
        """Test recording a correct decision."""
        stats = Stats()
        stats.record_decision(True, "hard", "16 v 10")
        self.assertEqual(stats.total_decisions, 1)
        self.assertEqual(stats.correct_decisions, 1)
        self.assertEqual(stats.current_streak, 1)
        self.assertEqual(stats.best_streak, 1)
    
    def test_record_incorrect_decision(self):
        """Test recording an incorrect decision."""
        stats = Stats()
        stats.record_decision(False, "hard", "16 v 10")
        self.assertEqual(stats.total_decisions, 1)
        self.assertEqual(stats.correct_decisions, 0)
        self.assertEqual(stats.current_streak, 0)
        self.assertEqual(stats.hard_misses, 1)
    
    def test_streak_tracking(self):
        """Test streak tracking."""
        stats = Stats()
        stats.record_decision(True, "hard", "16 v 10")
        stats.record_decision(True, "hard", "16 v 10")
        stats.record_decision(False, "hard", "16 v 10")
        stats.record_decision(True, "hard", "16 v 10")
        
        self.assertEqual(stats.current_streak, 1)
        self.assertEqual(stats.best_streak, 2)
    
    def test_accuracy_calculation(self):
        """Test accuracy calculation."""
        stats = Stats()
        stats.record_decision(True, "hard", "16 v 10")
        stats.record_decision(False, "hard", "16 v 10")
        stats.record_decision(True, "hard", "16 v 10")
        
        self.assertEqual(stats.accuracy, 66.66666666666666)
    
    def test_spot_misses(self):
        """Test spot miss tracking."""
        stats = Stats()
        stats.record_decision(False, "hard", "16 v 10")
        stats.record_decision(False, "hard", "16 v 10")
        stats.record_decision(False, "soft", "A,7 v 6")
        
        self.assertEqual(stats.spot_misses["16 v 10"], 2)
        self.assertEqual(stats.spot_misses["A,7 v 6"], 1)


class TestIntegration(unittest.TestCase):
    """Integration tests."""
    
    def test_full_round_flow(self):
        """Test a complete round flow."""
        config = RuleConfig()
        engine = Engine(config, random.Random(42))
        
        # Start round
        player_hand, dealer_hand, reshuffled = engine.start_round()
        
        # Deal initial cards
        self.assertEqual(len(player_hand.cards), 2)
        self.assertEqual(len(dealer_hand.cards), 2)
        
        # Check for blackjacks
        if player_hand.is_blackjack():
            # Should resolve immediately
            pass
        elif engine.dealer_peek(dealer_hand):
            # Dealer has blackjack
            pass
        else:
            # Play player hand
            legal_actions = engine.get_legal_actions(player_hand, 0)
            
            # Get hand total to ensure it's in the strategy chart
            total, _ = player_hand.value()
            if total < 17:  # Only play if we have a playable hand
                correct_action = engine.get_correct_action(player_hand, dealer_hand.cards[0], legal_actions)
                
                # Apply action
                if correct_action == Action.STAND:
                    engine.apply_action(player_hand, Action.STAND, dealer_hand.cards[0])
                elif correct_action == Action.HIT:
                    engine.apply_action(player_hand, Action.HIT, dealer_hand.cards[0])
                
                # Play dealer
                if not player_hand.is_busted():
                    completed_dealer = engine.play_dealer(dealer_hand)
                    outcome = engine.resolve_hand(player_hand, completed_dealer)
                    self.assertIn(outcome, [Outcome.WIN, Outcome.LOSE, Outcome.PUSH])
    
    def test_seeded_deterministic_deals(self):
        """Test that seeded RNG produces deterministic deals."""
        config = RuleConfig()
        engine1 = Engine(config, random.Random(123))
        engine2 = Engine(config, random.Random(123))
        
        # Deal same number of cards from both
        cards1 = [engine1.shoe.deal() for _ in range(10)]
        cards2 = [engine2.shoe.deal() for _ in range(10)]
        
        for c1, c2 in zip(cards1, cards2):
            self.assertEqual(c1.rank, c2.rank)
            self.assertEqual(c1.suit, c2.suit)


if __name__ == '__main__':
    unittest.main()
