"""Tests for Kelly criterion stake calculation."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from scanner import _kelly_stake
from config import MAX_KELLY_PERCENT


class TestKellyStake:
    """Tests for Kelly stake calculation."""

    def test_positive_edge_returns_stake(self):
        """Positive edge should return positive stake."""
        full_pct, fraction_pct, stake = _kelly_stake(
            true_probability=0.55,  # 55% win probability
            odds=2.0,  # Even money odds
            bankroll=1000,
            fraction=0.25,  # Quarter Kelly
        )
        assert stake > 0
        assert full_pct > 0
        assert fraction_pct > 0

    def test_no_edge_returns_zero(self):
        """No edge (fair odds) should return zero stake."""
        # 50% probability at 2.0 odds = 0 edge
        full_pct, fraction_pct, stake = _kelly_stake(
            true_probability=0.50,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )
        assert stake == 0
        assert full_pct == 0
        assert fraction_pct == 0

    def test_negative_edge_returns_zero(self):
        """Negative edge should return zero stake."""
        # 45% probability at 2.0 odds = negative EV
        full_pct, fraction_pct, stake = _kelly_stake(
            true_probability=0.45,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )
        assert stake == 0
        assert full_pct == 0
        assert fraction_pct == 0

    def test_fractional_kelly_scales_correctly(self):
        """Different Kelly fractions should scale stake proportionally."""
        full_kelly = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=1000,
            fraction=1.0,
        )
        half_kelly = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=1000,
            fraction=0.5,
        )
        quarter_kelly = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )

        # Stakes should scale with fraction
        assert abs(half_kelly[2] - full_kelly[2] * 0.5) < 1.0
        assert abs(quarter_kelly[2] - full_kelly[2] * 0.25) < 1.0

    def test_max_cap_enforced(self):
        """Kelly should never recommend more than MAX_KELLY_PERCENT."""
        # Very high edge that would normally suggest large bet
        full_pct, fraction_pct, stake = _kelly_stake(
            true_probability=0.80,  # 80% win probability
            odds=2.0,  # But only even money
            bankroll=1000,
            fraction=1.0,  # Full Kelly
        )
        max_allowed = 1000 * MAX_KELLY_PERCENT
        assert stake <= max_allowed
        assert full_pct <= MAX_KELLY_PERCENT * 100

    def test_invalid_odds_returns_zero(self):
        """Invalid decimal odds should return zero."""
        # Odds <= 1 are invalid
        result = _kelly_stake(
            true_probability=0.55,
            odds=0.5,
            bankroll=1000,
            fraction=0.25,
        )
        assert result == (0.0, 0.0, 0.0)

        result = _kelly_stake(
            true_probability=0.55,
            odds=1.0,
            bankroll=1000,
            fraction=0.25,
        )
        assert result == (0.0, 0.0, 0.0)

    def test_zero_bankroll_returns_zero(self):
        """Zero bankroll should return zero stake."""
        result = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=0,
            fraction=0.25,
        )
        assert result == (0.0, 0.0, 0.0)

    def test_negative_bankroll_returns_zero(self):
        """Negative bankroll should return zero stake."""
        result = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=-100,
            fraction=0.25,
        )
        assert result == (0.0, 0.0, 0.0)

    def test_probability_clamped(self):
        """Probability should be clamped to [0, 1]."""
        # Probability > 1 should be treated as 1
        result = _kelly_stake(
            true_probability=1.5,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )
        assert result[2] >= 0  # Should still return valid result

        # Probability < 0 should be treated as 0
        result = _kelly_stake(
            true_probability=-0.5,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )
        assert result == (0.0, 0.0, 0.0)

    def test_returns_three_values(self):
        """Function should always return exactly 3 values."""
        # Valid case
        result = _kelly_stake(0.55, 2.0, 1000, 0.25)
        assert len(result) == 3
        assert all(isinstance(v, float) for v in result)

        # Error case - odds <= 1
        result = _kelly_stake(0.55, 0.5, 1000, 0.25)
        assert len(result) == 3
        assert result == (0.0, 0.0, 0.0)

        # Error case - bankroll <= 0
        result = _kelly_stake(0.55, 2.0, 0, 0.25)
        assert len(result) == 3
        assert result == (0.0, 0.0, 0.0)

    def test_stake_rounded_to_cents(self):
        """Stake should be rounded to 2 decimal places."""
        _, _, stake = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )
        # Check it's rounded (no more than 2 decimal places)
        assert stake == round(stake, 2)


class TestKellyFormula:
    """Tests verifying the Kelly formula implementation."""

    def test_kelly_formula_correctness(self):
        """Verify Kelly formula: f* = (bp - q) / b."""
        # Known example:
        # p = 0.60 (60% win probability)
        # b = 1.0 (odds of 2.0, so profit is 1x stake)
        # q = 0.40
        # Kelly = (1.0 * 0.60 - 0.40) / 1.0 = 0.20 = 20%
        full_pct, _, _ = _kelly_stake(
            true_probability=0.60,
            odds=2.0,
            bankroll=1000,
            fraction=1.0,
        )
        # Should be capped at MAX_KELLY_PERCENT (25%)
        expected = min(20.0, MAX_KELLY_PERCENT * 100)
        assert abs(full_pct - expected) < 0.5

    def test_edge_case_even_money_55_percent(self):
        """55% at even money = 10% Kelly."""
        # p = 0.55, b = 1.0, q = 0.45
        # Kelly = (1.0 * 0.55 - 0.45) / 1.0 = 0.10 = 10%
        full_pct, _, stake = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=1000,
            fraction=1.0,
        )
        assert abs(full_pct - 10.0) < 0.5
        assert abs(stake - 100.0) < 1.0

    def test_high_odds_low_probability(self):
        """Long shot with small edge should still calculate correctly."""
        # 10% probability, odds of 12.0 (implied 8.33%)
        # Edge exists, Kelly should be positive but small
        full_pct, _, stake = _kelly_stake(
            true_probability=0.10,
            odds=12.0,
            bankroll=1000,
            fraction=1.0,
        )
        assert full_pct > 0  # Should have positive Kelly
        assert stake > 0
        assert stake < 100  # But shouldn't be huge
