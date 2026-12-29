"""CLI trainer interface for blackjack basic strategy."""

from __future__ import annotations

import random
import os
import sys
import time
from dataclasses import asdict
from typing import List, Optional

from cards import Card
from engine import Engine, HandResult, Outcome
from deviations import deviation_action, index_spot, insurance_recommended
from hand import Hand, HandType
from hi_lo import HiLoCounter
from rules import RuleConfig
from stats import Stats
from stats_store import StatsStore, normalize_rank
from strategy import Action, get_strategy_description, is_action_correct


def action_code(action: Action) -> str:
    """Return the CLI's single-letter action code."""
    return "R" if action == Action.SURRENDER_OR_HIT else action.value


class QuitRequested(Exception):
    """Internal signal used to leave the current round cleanly."""


class Trainer:
    """CLI-based blackjack basic strategy trainer."""
    
    def __init__(
        self,
        config: RuleConfig,
        rng: Optional[random.Random] = None,
        seed: Optional[int] = None,
        stats_store: Optional[StatsStore] = None,
        hide_totals: bool = False,
        review: bool = False,
        no_color: bool = False,
        no_bell: bool = False,
        count_quiz: bool = False,
        deviations: bool = False,
    ) -> None:
        """
        Initialize the trainer.
        
        Args:
            config: Game rule configuration
            rng: Random number generator (if None, creates one with seed)
            seed: Seed for RNG (only used if rng is None)
        """
        self.config = config
        if deviations and (config.num_decks != 6 or not config.s17 or not config.das
                           or not config.surrender or not config.resplit_aces
                           or config.composition_dependent):
            raise ValueError("indices require the six-deck S17 total-dependent profile")
        self.engine = Engine(config, rng, seed)
        self.count = HiLoCounter()
        self.engine.set_card_hook(self.count.on_card_dealt)
        self.engine.set_card_revealed_hook(self.count.on_card_revealed)
        self.engine.set_reshuffle_hook(self.count.on_reshuffle)
        self.stats = Stats()
        self.store = stats_store if stats_store is not None else StatsStore()
        self.hide_totals = hide_totals
        self.review = review
        self.no_color = no_color
        self.no_bell = no_bell
        self.count_quiz = count_quiz
        self.deviations_enabled = deviations
        self.deviation_decisions = 0
        self.deviation_correct = 0
        self.single_key_mode = False
        self.auto_continue = False
        self._doubled_hands: set[int] = set()
        self.round_number = 0
        self.running = True
    
    def run(self) -> None:
        """Run the training session."""
        self.single_key_mode = os.name == "posix" and sys.stdin.isatty() and not self.review
        self.auto_continue = self.single_key_mode
        print("Blackjack Basic Strategy Trainer")
        print("=" * 40)
        print(f"Rules: {self.config.num_decks} decks, "
              f"{'S17' if self.config.s17 else 'H17'}, "
              f"{'DAS' if self.config.das else 'no DAS'}, "
              f"{'late surrender' if self.config.surrender else 'no surrender'}, "
              f"{self.config.penetration:.0%} penetration")
        if self.config.composition_dependent:
            print("Six-deck initial-hand composition exceptions enabled")
        if not self.config.split_tens_by_value:
            print("Ten-value splits require matching ranks")
        print("h/s/d/p/r • V stats • C count • Q quit • Ctrl+C quit")
        if not self.single_key_mode:
            print("Line mode: press Enter after each action; Enter continues to the next hand")
        print("=" * 40)
        print()

        try:
            while self.running:
                try:
                    self.play_round()
                except QuitRequested:
                    self.running = False
                    break

                if not self.count_quiz:
                    print(self._count_summary())

                if not self.running or self.auto_continue:
                    continue
                if not self._round_end_prompt():
                    break
        except KeyboardInterrupt:
            self.running = False
            print("\nPractice stopped.")
        finally:
            # Raw mode is restored around each key read; always flush saved stats.
            self.store.save()
        
        print("\nFinal Statistics:")
        self._print_stats()
        print("\nThanks for practicing!")

    def _round_end_prompt(self) -> bool:
        """Return whether another round should begin in line/review mode."""
        while True:
            command = input("\n[Enter=Next, stats=Stats, Q=Quit] ").strip()
            if command == "Q":
                self.running = False
                return False
            if command == "V" or command.lower() == "stats":
                self._print_stats()
            elif command == "":
                print()
                return True
            else:
                print("Invalid command. Press Enter, type stats, or Q.")

    @staticmethod
    def _read_single_key() -> str:
        """Read one key with guaranteed restoration of the terminal settings."""
        import termios
        import tty

        stream = sys.stdin
        old_settings = termios.tcgetattr(stream.fileno())
        try:
            tty.setraw(stream.fileno())
            key = stream.read(1)
        finally:
            termios.tcsetattr(stream.fileno(), termios.TCSADRAIN, old_settings)
        if key == "\x03":
            raise KeyboardInterrupt
        return key

    def _read_action_input(self, prompt: str) -> str:
        if not self.single_key_mode:
            return input(prompt)
        print(prompt, end="", flush=True)
        key = self._read_single_key()
        print(key)
        return key
    
    def play_round(self) -> None:
        """Play a single round."""
        self.round_number += 1
        self._doubled_hands.clear()
        # Start round
        player_hand, dealer_hand, reshuffled = self.engine.start_round()
        
        if reshuffled:
            print("\nShuffle — count resets")
        
        # Display initial deal
        self.display_initial_deal(player_hand, dealer_hand)

        insurance_bet = False
        if self.deviations_enabled and dealer_hand.cards[0].is_ace:
            insurance_bet = self.prompt_insurance(player_hand, dealer_hand.cards[0])
        
        # Check for player blackjack
        if player_hand.is_blackjack():
            self.handle_player_blackjack(player_hand, dealer_hand)
            self._settle_insurance(insurance_bet, dealer_hand)
            return
        
        # Check for dealer blackjack (peek)
        if self.engine.dealer_peek(dealer_hand):
            self.display_dealer_blackjack(dealer_hand)
            self._settle_insurance(insurance_bet, dealer_hand)
            return
        
        # Play player hands
        player_hands = self.play_player_hands(player_hand, dealer_hand)
        
        # Play dealer and resolve
        self.play_dealer_and_resolve(player_hands, dealer_hand)
        self._settle_insurance(insurance_bet, dealer_hand)

    def _current_tc_int(self) -> int:
        unseen_cards = max(0, self.engine.shoe.num_decks * 52 - self.count.cards_seen)
        return self.count.tc_int(unseen_cards)

    def _print_stats(self) -> None:
        print("\n" + str(self.stats))
        if self.deviations_enabled:
            accuracy = (100 * self.deviation_correct / self.deviation_decisions
                        if self.deviation_decisions else 0.0)
            print(f"Deviation-mode decisions: {self.deviation_decisions}; "
                  f"correct: {self.deviation_correct}; accuracy: {accuracy:.1f}%")

    def prompt_insurance(self, player_hand: Hand, upcard: Card) -> bool:
        """Ask and teach the count-index insurance decision before dealer peek."""
        tc_int = self._current_tc_int()
        correct_insure = insurance_recommended(tc_int)
        started = time.monotonic()
        while True:
            response = self._read_action_input("Insurance? [y/n]: ").strip()
            if response == "Q":
                raise QuitRequested
            if response == "V":
                self._print_stats()
                continue
            if response == "C":
                print(self._count_summary())
                continue
            answer = response.upper()
            if answer not in {"Y", "N"}:
                print("Invalid answer. Choose y or n; V=Stats, C=Count, Q=Quit")
                continue
            user_insures = answer == "Y"
            is_correct = user_insures == correct_insure
            self.deviation_decisions += 1
            self.deviation_correct += int(is_correct)
            correct_label = "Insure" if correct_insure else "Decline"
            applied_label = correct_label
            self.store.record_deviation_decision({
                "round_number": self.round_number,
                "response_seconds": time.monotonic() - started,
                "player_cards": [card.rank for card in player_hand.cards],
                "upcard": normalize_rank(upcard.rank),
                "total": player_hand.value()[0], "soft": player_hand.value()[1],
                "rules": asdict(self.config),
                "tc": self.count.true_count(max(
                    0, self.engine.shoe.num_decks * 52 - self.count.cards_seen)),
                "tc_int": tc_int,
                "user_action": "INSURE" if user_insures else "DECLINE",
                "correct_action": "INSURE" if correct_insure else "DECLINE",
                "applied_action": "INSURE" if correct_insure else "DECLINE",
            }, "INSURANCE", is_correct)
            if is_correct:
                print(self._style("✓", "32"))
            else:
                if not self.no_bell:
                    print("\a", end="", flush=True)
                print(self._style("✗ MISS", "1;31"))
                print(self._style(f"Correct play: {correct_label}", "1;33"))
                print(self._style(f"→ Applying correct play: {applied_label}", "36"))
            return correct_insure

    @staticmethod
    def _settle_insurance(insured: bool, dealer_hand: Hand) -> None:
        if not insured:
            return
        if dealer_hand.cards[1].is_ten:
            print("Insurance won (+1.0)")
        else:
            print("Insurance lost (−0.5)")
    
    def display_initial_deal(self, player_hand: Hand, dealer_hand: Hand) -> None:
        """Display the initial deal."""
        print(f"\nDealer: {dealer_hand.cards[0]}  [??]")
        if player_hand.is_blackjack():
            player_cards = ", ".join(str(card) for card in player_hand.cards)
            if self.hide_totals:
                print(f"Player: {player_cards}")
            else:
                print(f"Player: {player_cards} = Blackjack")
        else:
            print(f"Player: {self._format_player_hand(player_hand)}")

    def _format_player_hand(self, hand: Hand) -> str:
        """Render a player hand according to the display-only mental-math flag."""
        if self.hide_totals:
            return ", ".join(str(card) for card in hand.cards)
        return str(hand)

    @staticmethod
    def _split_ace_note(hand: Hand) -> str:
        """Describe the one-card split-ace rule for the card actually dealt."""
        if hand.is_pair() and hand.cards[0].is_ace:
            return "split aces — one card, resplit only if ace"
        return "split aces — one card, auto-stand"
    
    def handle_player_blackjack(self, player_hand: Hand, dealer_hand: Hand) -> None:
        """Handle player blackjack."""
        if self.engine.dealer_peek(dealer_hand):
            print(f"\nDealer: {dealer_hand}")
            print("Both have blackjack - Push")
            if not self.deviations_enabled:
                self.stats.record_decision(True, "hard", "BJ v BJ")
                self.store.record_automatic_result("hard", "BJ v BJ", True)
        else:
            self.engine.reveal_hole_card(dealer_hand)
            print(f"\nDealer: {dealer_hand}")
            print("\nBlackjack! You win!")
            if not self.deviations_enabled:
                self.stats.record_decision(True, "hard", "BJ")
                self.store.record_automatic_result("hard", "BJ", True)
    
    def display_dealer_blackjack(self, dealer_hand: Hand) -> None:
        """Display dealer blackjack."""
        print(f"\nDealer: {dealer_hand}")
        print("Dealer has blackjack - You lose")
        if not self.deviations_enabled:
            self.stats.record_decision(True, "hard", "Dealer BJ")
            self.store.record_automatic_result("hard", "Dealer BJ", True)
    
    def play_player_hands(self, player_hand: Hand, dealer_hand: Hand) -> List[Hand]:
        """
        Play the player's hand(s).
        
        Args:
            player_hand: The player's initial hand
            dealer_hand: The dealer's hand (with hole card)
            
        Returns:
            List of all player hands (including splits)
        """
        hands = [player_hand]
        split_count = [0]
        current_hand_index = 0
        
        while current_hand_index < len(hands):
            hand = hands[current_hand_index]
            self.engine.prepare_split_hand(hand)
            
            if current_hand_index > 0:
                print(f"\n--- Hand {current_hand_index + 1} ---")
                print(f"Player: {self._format_player_hand(hand)}")
            
            new_hands = self.play_single_hand(
                hand, dealer_hand.cards[0], split_count, hand_number=current_hand_index + 1
            )
            
            if new_hands:
                # Finish this hand (including resplits), then play its children left to right.
                hands[current_hand_index + 1:current_hand_index + 1] = new_hands
            
            current_hand_index += 1
        
        return hands
    
    def play_single_hand(
        self, hand: Hand, dealer_upcard: Card, split_count: List[int], hand_number: int = 1
    ) -> List[Hand]:
        """
        Play a single hand to completion.
        
        Args:
            hand: The hand to play
            dealer_upcard: The dealer's upcard
            split_count: Mutable count of splits already done this round
            
        Returns:
            New hands created by splits, in order
        """
        new_hands: List[Hand] = []
        while not hand.is_busted():
            if hand.value()[0] == 21:
                print("Auto-stand: 21")
                break

            if hand.split_aces and len(hand.cards) == 2 and not (
                hand.is_pair() and hand.cards[0].is_ace
            ):
                # Split aces with a non-ace draw auto-stand. A drawn ace may resplit.
                break

            # Get legal actions
            legal_actions = self._get_legal_actions(hand, split_count[0])
            if not legal_actions:
                break
            
            # Select basic strategy first; count deviations only override that choice.
            correct_action = self.engine.get_correct_action(hand, dealer_upcard, legal_actions)
            hand_type = hand.get_hand_type().value
            spot = self._get_spot_description(hand, dealer_upcard)
            tc_int = self._current_tc_int()
            if self.deviations_enabled:
                spot = index_spot(hand, dealer_upcard, legal_actions) or spot
                correct_action = deviation_action(spot, tc_int, correct_action,
                                                  legal_actions)
            
            # Display current state
            print(f"\nDealer upcard: {dealer_upcard}")
            print(f"Player: {self._format_player_hand(hand)}")
            
            # Get user action
            started = time.monotonic()
            player_action = self.prompt_action(legal_actions)
            
            # Record decision without merging count-mode accuracy into basic totals.
            is_correct = is_action_correct(
                player_action, correct_action,
                can_double=Action.DOUBLE in legal_actions,
                can_surrender=Action.SURRENDER_OR_HIT in legal_actions,
            )
            
            event = {
                "round_number": self.round_number,
                "response_seconds": time.monotonic() - started,
                "player_cards": [card.rank for card in hand.cards],
                "upcard": normalize_rank(dealer_upcard.rank),
                "total": hand.value()[0], "soft": hand.value()[1],
                "rules": asdict(self.config),
                "user_action": action_code(player_action),
                "correct_action": action_code(correct_action),
                "applied_action": action_code(correct_action),
            }
            if self.deviations_enabled:
                self.deviation_decisions += 1
                self.deviation_correct += int(is_correct)
                event.update({"tc": self.count.true_count(max(
                    0, self.engine.shoe.num_decks * 52 - self.count.cards_seen)),
                    "tc_int": tc_int})
                self.store.record_deviation_decision(event, spot, is_correct)
            else:
                self.stats.record_decision(is_correct, hand_type, spot)
                self.store.record_decision(event, hand_type, spot, is_correct)
            
            if not is_correct:
                action_label = get_strategy_description(correct_action)
                if not self.no_bell:
                    print("\a", end="", flush=True)
                print(self._style("✗ MISS", "1;31"))
                print(self._style(f"Correct play: {action_label}", "1;33"))
                print(self._style(f"→ Applying correct play: {action_label}", "36"))
            else:
                print(self._style("✓", "32"))
            
            # Apply action
            # Record the user's choice, then play the chart action even after a miss.
            new_hand, should_continue = self.engine.apply_action(
                hand, correct_action, dealer_upcard
            )

            if correct_action == Action.DOUBLE:
                self._doubled_hands.add(id(hand))

            if correct_action in (Action.HIT, Action.DOUBLE):
                print(f"Drew: {hand.cards[-1]}")
                if hand.value()[0] == 21:
                    print("Auto-stand: 21")
                    break
            
            if correct_action == Action.SURRENDER_OR_HIT:
                print("Surrendered")
                break
            
            if correct_action == Action.STAND:
                break
            
            if new_hand is not None:
                # Complete this hand now, then play its queued child hands.
                new_hands.insert(0, new_hand)
                split_count[0] += 1
                pending_cards = ", ".join(str(card) for card in new_hand.cards)
                if hand.cards[0].is_ace:
                    hand_note = self._split_ace_note(hand)
                    print(f"Split! Hand {hand_number}: {self._format_player_hand(hand)} "
                          f"({hand_note})")
                    print(f"Split! Queued hand: {pending_cards} (card pending)")
                else:
                    print(f"Split! Queued hand: {pending_cards} (card pending)")
                if not is_correct:
                    print(f"Split hand cards: {', '.join(str(card) for card in hand.cards)} | "
                          f"{', '.join(str(card) for card in new_hand.cards)}")
                if hand.cards[0].is_ace:
                    print("Split aces - one card each; resplit only a drawn ace")
                can_resplit_aces = (
                    hand.split_aces and hand.is_pair()
                    and hand.cards[0].is_ace and split_count[0] < 3
                )
                if not should_continue and not can_resplit_aces:
                    break
                continue
            
            if not should_continue:
                break
        
        if hand.is_busted():
            print("Busted!")
        
        return new_hands
    
    def _get_legal_actions(self, hand: Hand, split_count: int) -> List[Action]:
        """Get legal actions for the current hand."""
        return self.engine.get_legal_actions(hand, split_count)

    def _style(self, text: str, code: str) -> str:
        """Add ANSI color only on a TTY unless color was explicitly disabled."""
        if (self.no_color or "NO_COLOR" in os.environ
                or not getattr(sys.stdout, "isatty", lambda: False)()):
            return text
        return f"\033[{code}m{text}\033[0m"

    def _count_summary(self) -> str:
        total_cards = self.engine.shoe.num_decks * 52
        unseen_cards = max(0, total_cards - self.count.cards_seen)
        decks_remaining = unseen_cards / 52
        true_count = self.count.true_count(unseen_cards)
        return (f"RC: {self.count.running_count:+d} | Decks: {decks_remaining:.1f} | "
                f"TC: {true_count:+.1f}")
    
    def prompt_action(self, legal_actions: List[Action]) -> Action:
        """
        Prompt the user for an action.
        
        Args:
            legal_actions: List of legal actions
            
        Returns:
            The user's chosen action
        """
        # Build prompt
        action_map = {
            Action.HIT: 'H',
            Action.STAND: 'S',
            Action.DOUBLE: 'D',
            Action.SPLIT: 'P',
            Action.SURRENDER_OR_HIT: 'R',
        }
        
        legal_chars = [action_map[a] for a in legal_actions]
        prompt = f"Action [{'/'.join(legal_chars)}]: "
        
        while True:
            response = self._read_action_input(prompt).strip()

            if response == "Q":
                raise QuitRequested
            if response == "V":
                self._print_stats()
                continue
            if response == "C":
                print(self._count_summary())
                continue

            response = response.upper()
            
            if response in legal_chars:
                # Map back to action
                for action, char in action_map.items():
                    if char == response and action in legal_actions:
                        return action
            
            print(f"Invalid key. Choose from: {'/'.join(legal_chars)}; V=Stats, C=Count, Q=Quit")
    
    def _get_spot_description(self, hand: Hand, dealer_upcard: Card) -> str:
        """
        Get a description of the current spot for statistics.
        
        Args:
            hand: The player's hand
            dealer_upcard: The dealer's upcard
            
        Returns:
            A string like "16 v 10" or "A,7 v 6"
        """
        total, is_soft = hand.value()
        
        if hand.is_pair():
            return f"{normalize_rank(hand.cards[0].rank)},{normalize_rank(hand.cards[1].rank)} v {normalize_rank(dealer_upcard.rank)}"
        
        if is_soft:
            # Find the ace for display
            ace_count = sum(1 for c in hand.cards if c.is_ace)
            if ace_count > 0:
                # Find first ace
                for card in hand.cards:
                    if card.is_ace:
                        other_total = total - 11
                        return f"A,{other_total} v {normalize_rank(dealer_upcard.rank)}"
        
        return f"{total} v {normalize_rank(dealer_upcard.rank)}"
    
    def play_dealer_and_resolve(self, player_hands: List[Hand], dealer_hand: Hand) -> None:
        """
        Play the dealer's hand and resolve all player hands.
        
        Args:
            player_hands: List of player hands
            dealer_hand: The dealer's hand (with hole card)
        """
        # Check if all player hands are busted/surrendered
        all_done = all(h.is_busted() or h.surrendered for h in player_hands)
        
        if all_done:
            self.engine.reveal_hole_card(dealer_hand)
            print(f"\nDealer: {dealer_hand} (hole card revealed)")
            print("\nAll hands busted or surrendered - dealer doesn't draw")
            for i, hand in enumerate(player_hands):
                if hand.surrendered:
                    print(f"Hand {i + 1}: {Outcome.SURRENDER.value} - Lose (half returned)")
                else:
                    doubled = " (doubled)" if id(hand) in self._doubled_hands else ""
                    print(f"Hand {i + 1}: {Outcome.LOSE.value} - Busted{doubled}")
            return
        
        # Reveal hole card and play dealer
        self.engine.reveal_hole_card(dealer_hand)
        print(f"\nDealer: {dealer_hand}")
        
        # Play dealer hand
        completed_dealer_hand = self.engine.play_dealer(dealer_hand)
        print(f"Dealer final: {completed_dealer_hand}")
        
        # Resolve each player hand
        for i, hand in enumerate(player_hands):
            if len(player_hands) > 1:
                print(f"\nHand {i + 1}:")
            
            if hand.surrendered:
                print(f"  {Outcome.SURRENDER.value} - Lose (half returned)")
            elif hand.is_busted():
                doubled = " (doubled)" if id(hand) in self._doubled_hands else ""
                print(f"  Busted - Lose{doubled}")
            else:
                outcome = self.engine.resolve_hand(hand, completed_dealer_hand)
                doubled = " (doubled)" if id(hand) in self._doubled_hands else ""
                print(f"  {hand.value()[0]} vs {completed_dealer_hand.value()[0]} - "
                      f"{outcome.value}{doubled}")


def create_trainer(seed: Optional[int] = None, hide_totals: bool = False,
                   review: bool = False, no_color: bool = False,
                   no_bell: bool = False, count_quiz: bool = False,
                   deviations: bool = False, config: Optional[RuleConfig] = None) -> Trainer:
    """
    Create a trainer with default configuration.
    
    Args:
        seed: Optional seed for RNG
        
    Returns:
        A configured Trainer instance
    """
    config = config or RuleConfig()
    return Trainer(config, seed=seed, hide_totals=hide_totals, review=review,
                   no_color=no_color, no_bell=no_bell, count_quiz=count_quiz,
                   deviations=deviations)
