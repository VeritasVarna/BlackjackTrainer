"""Statistics tracking for the blackjack trainer."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict


@dataclass
class Stats:
    """Statistics for the training session."""
    
    total_decisions: int = 0
    correct_decisions: int = 0
    hard_misses: int = 0
    soft_misses: int = 0
    pair_misses: int = 0
    current_streak: int = 0
    best_streak: int = 0
    spot_misses: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    
    @property
    def accuracy(self) -> float:
        """Calculate the accuracy percentage."""
        if self.total_decisions == 0:
            return 0.0
        return (self.correct_decisions / self.total_decisions) * 100
    
    def record_decision(self, correct: bool, hand_type: str, spot: str) -> None:
        """
        Record a decision.
        
        Args:
            correct: Whether the decision was correct
            hand_type: The type of hand (hard, soft, pair)
            spot: The spot identifier (e.g., "16 v 10")
        """
        self.total_decisions += 1
        
        if correct:
            self.correct_decisions += 1
            self.current_streak += 1
            if self.current_streak > self.best_streak:
                self.best_streak = self.current_streak
        else:
            self.current_streak = 0
            if hand_type == "hard":
                self.hard_misses += 1
            elif hand_type == "soft":
                self.soft_misses += 1
            elif hand_type == "pair":
                self.pair_misses += 1
            self.spot_misses[spot] += 1
    
    def get_spot_misses_summary(self, limit: int = 10) -> list[tuple[str, int]]:
        """
        Get the most common spot misses.
        
        Args:
            limit: Maximum number of spots to return
            
        Returns:
            List of (spot, count) tuples sorted by count descending
        """
        return sorted(self.spot_misses.items(), key=lambda x: x[1], reverse=True)[:limit]
    
    def __str__(self) -> str:
        """String representation of statistics."""
        lines = [
            f"Total decisions: {self.total_decisions}",
            f"Correct: {self.correct_decisions}",
            f"Accuracy: {self.accuracy:.1f}%",
            f"Current streak: {self.current_streak}",
            f"Best streak: {self.best_streak}",
            "",
            "Misses by type:",
            f"  Hard: {self.hard_misses}",
            f"  Soft: {self.soft_misses}",
            f"  Pairs: {self.pair_misses}",
        ]
        
        if self.spot_misses:
            lines.append("")
            lines.append("Top 10 misses:")
            for spot, count in self.get_spot_misses_summary():
                lines.append(f"  {spot}: {count}")
        
        return "\n".join(lines)
