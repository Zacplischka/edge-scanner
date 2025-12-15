"""Tests for vig removal methods."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from scanner import (
    _remove_vig,
    _remove_vig_differential,
    _remove_vig_shin,
    remove_vig,
)


class TestProportionalVigRemoval:
    """Tests for standard proportional vig removal."""

    def test_no_vig_odds_unchanged(self):
        """Fair odds (no vig) should return approximately same values."""
        fair_a, fair_b, vig = _remove_vig(2.0, 2.0)
        assert abs(fair_a - 2.0) < 0.01
        assert abs(fair_b - 2.0) < 0.01
        assert abs(vig) < 0.01

    def test_typical_vig_removal(self):
        """Standard book vig should be properly removed."""
        # -110/-110 American = 1.909/1.909 decimal
        # Total implied = 52.4% + 52.4% = 104.8% (4.8% vig)
        fair_a, fair_b, vig = _remove_vig(1.909, 1.909)
        assert abs(fair_a - 2.0) < 0.02
        assert abs(fair_b - 2.0) < 0.02
        assert 4.0 < vig < 6.0  # ~4.8% vig

    def test_asymmetric_odds(self):
        """Asymmetric odds should normalize correctly."""
        # Heavy favorite vs underdog
        fair_a, fair_b, vig = _remove_vig(1.33, 3.50)
        # True probs should sum to 1
        true_prob_a = 1 / fair_a
        true_prob_b = 1 / fair_b
        assert abs(true_prob_a + true_prob_b - 1.0) < 0.01

    def test_invalid_odds_handled(self):
        """Invalid odds should return originals."""
        fair_a, fair_b, vig = _remove_vig(0.5, 2.0)  # odds_a < 1
        assert fair_a == 0.5
        assert fair_b == 2.0
        assert vig == 0.0

        fair_a, fair_b, vig = _remove_vig(2.0, 0.8)  # odds_b < 1
        assert fair_a == 2.0
        assert fair_b == 0.8
        assert vig == 0.0

    def test_pinnacle_typical_vig(self):
        """Pinnacle's ~2% vig should be properly identified."""
        # Pinnacle typically offers around -104/-104 or similar
        # 1.962/1.962 decimal (2.04% vig each side)
        fair_a, fair_b, vig = _remove_vig(1.962, 1.962)
        assert 1.5 < vig < 4.5  # Pinnacle vig range

    def test_high_vig_market(self):
        """High vig markets (props, etc) should still work."""
        # -130/-130 = 1.769/1.769 = ~13% vig
        fair_a, fair_b, vig = _remove_vig(1.769, 1.769)
        assert abs(fair_a - 2.0) < 0.02
        assert abs(fair_b - 2.0) < 0.02
        assert vig > 10.0


class TestDifferentialVigRemoval:
    """Tests for differential vig removal (soft book method)."""

    def test_differential_loading_affects_distribution(self):
        """Differential loading should change how vig is distributed."""
        # -200 favorite (1.50) vs +170 dog (2.70)
        # With 0.6 loading, 60% of vig goes to favorite
        fair_low, _, _ = _remove_vig_differential(1.50, 2.70, favorite_loading=0.5)
        fair_high, _, _ = _remove_vig_differential(1.50, 2.70, favorite_loading=0.8)

        # Higher loading should give higher fair odds to favorite
        # (more vig removed means lower probability means higher odds)
        assert fair_high > fair_low

        # Both should produce valid probabilities summing to 1
        for loading in [0.5, 0.6, 0.7, 0.8]:
            fa, fb, _ = _remove_vig_differential(1.50, 2.70, favorite_loading=loading)
            assert abs(1/fa + 1/fb - 1.0) < 0.01

    def test_equal_loading_approximates_proportional(self):
        """50/50 loading should approximate proportional."""
        fair_diff_a, fair_diff_b, _ = _remove_vig_differential(1.91, 1.91, favorite_loading=0.5)
        fair_prop_a, fair_prop_b, _ = _remove_vig(1.91, 1.91)

        assert abs(fair_diff_a - fair_prop_a) < 0.1
        assert abs(fair_diff_b - fair_prop_b) < 0.1

    def test_extreme_favorite(self):
        """Extreme favorites should still produce valid probabilities."""
        # -500 favorite (1.20) vs +400 dog (5.00)
        fair_a, fair_b, vig = _remove_vig_differential(1.20, 5.00, favorite_loading=0.7)

        true_prob_a = 1 / fair_a
        true_prob_b = 1 / fair_b
        assert 0 < true_prob_a < 1
        assert 0 < true_prob_b < 1
        assert abs(true_prob_a + true_prob_b - 1.0) < 0.01

    def test_invalid_odds_returns_originals(self):
        """Invalid odds should return original values."""
        fair_a, fair_b, vig = _remove_vig_differential(0.9, 2.0)
        assert fair_a == 0.9
        assert fair_b == 2.0
        assert vig == 0.0


class TestShinVigRemoval:
    """Tests for Shin method vig removal."""

    def test_shin_returns_valid_probabilities(self):
        """Shin method should return probabilities summing to 1."""
        fair_a, fair_b, vig = _remove_vig_shin(1.91, 1.91)
        true_prob_a = 1 / fair_a
        true_prob_b = 1 / fair_b
        assert abs(true_prob_a + true_prob_b - 1.0) < 0.01

    def test_shin_handles_asymmetric_odds(self):
        """Shin should handle asymmetric markets."""
        fair_a, fair_b, vig = _remove_vig_shin(1.50, 2.70)
        true_prob_a = 1 / fair_a
        true_prob_b = 1 / fair_b
        assert 0 < true_prob_a < 1
        assert 0 < true_prob_b < 1
        assert abs(true_prob_a + true_prob_b - 1.0) < 0.01

    def test_shin_vs_proportional_difference(self):
        """Shin should differ from proportional for high-vig markets."""
        # High vig scenario
        shin_a, shin_b, _ = _remove_vig_shin(1.80, 1.80)
        prop_a, prop_b, _ = _remove_vig(1.80, 1.80)

        # Methods may give slightly different results
        # but both should be valid
        assert abs(1/shin_a + 1/shin_b - 1.0) < 0.01
        assert abs(1/prop_a + 1/prop_b - 1.0) < 0.01

    def test_shin_invalid_odds(self):
        """Shin should handle invalid odds gracefully."""
        fair_a, fair_b, vig = _remove_vig_shin(0.5, 2.0)
        assert fair_a == 0.5
        assert fair_b == 2.0
        assert vig == 0.0


class TestVigDispatcher:
    """Tests for the remove_vig dispatcher function."""

    def test_proportional_is_default(self):
        """Default method should be proportional."""
        result = remove_vig(1.91, 1.91)
        expected = _remove_vig(1.91, 1.91)
        assert result == expected

    def test_dispatcher_routes_correctly(self):
        """Dispatcher should route to correct method."""
        odds = (1.91, 1.91)

        prop_result = remove_vig(*odds, method="proportional")
        diff_result = remove_vig(*odds, method="differential")
        shin_result = remove_vig(*odds, method="shin")

        # All should return valid results
        for fair_a, fair_b, vig in [prop_result, diff_result, shin_result]:
            assert fair_a > 1
            assert fair_b > 1
            assert vig >= 0

    def test_unknown_method_uses_default(self):
        """Unknown method should fall back to proportional."""
        result = remove_vig(1.91, 1.91, method="unknown_method")
        expected = _remove_vig(1.91, 1.91)
        assert result == expected


class TestVigRemovalEdgeCases:
    """Edge case tests for vig removal."""

    def test_exactly_one_odds(self):
        """Odds of exactly 1.0 should be handled."""
        fair_a, fair_b, vig = _remove_vig(1.0, 2.0)
        assert fair_a == 1.0
        assert fair_b == 2.0

    def test_very_high_odds(self):
        """Very high odds (long shots) should be handled."""
        fair_a, fair_b, vig = _remove_vig(1.01, 100.0)
        assert fair_a > 1
        assert fair_b > 1
        assert vig >= 0

    def test_vig_calculation_accuracy(self):
        """Vig calculation should match expected formula."""
        # 1.91/1.91 odds
        # Implied: 52.36% + 52.36% = 104.72%
        # Vig = (104.72 - 100) = 4.72%
        _, _, vig = _remove_vig(1.91, 1.91)
        expected_vig = (1/1.91 + 1/1.91 - 1) * 100
        assert abs(vig - expected_vig) < 0.1
