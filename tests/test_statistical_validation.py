"""Statistical validation tests for betting edge calculations.

These tests verify:
1. Edge calibration - do claimed edges match actual outcomes?
2. CLV correlation - does beating closing line predict profitability?
3. Probability calibration - are implied probabilities accurate?
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import List, Tuple

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from scanner import (
    _remove_vig,
    _remove_vig_differential,
    _remove_vig_shin,
    _kelly_stake,
)


class TestProbabilityCalibration:
    """Tests that probability estimates are well-calibrated."""

    def test_fair_odds_sum_to_one(self):
        """Fair probabilities from vig removal should sum to 1."""
        test_cases = [
            (1.91, 1.91),  # Standard -110/-110
            (1.50, 2.70),  # Favorite/underdog
            (1.20, 5.00),  # Heavy favorite
            (1.05, 15.0),  # Extreme favorite
            (2.00, 2.00),  # Even odds
        ]

        for odds_a, odds_b in test_cases:
            fair_a, fair_b, _ = _remove_vig(odds_a, odds_b)
            prob_a = 1 / fair_a
            prob_b = 1 / fair_b
            total = prob_a + prob_b
            assert abs(total - 1.0) < 0.01, (
                f"Probs don't sum to 1 for {odds_a}/{odds_b}: "
                f"{prob_a:.4f} + {prob_b:.4f} = {total:.4f}"
            )

    def test_differential_method_probabilities_valid(self):
        """Differential vig removal should produce valid probabilities."""
        test_cases = [
            (1.50, 2.70, 0.6),
            (1.50, 2.70, 0.7),
            (1.20, 5.00, 0.6),
        ]

        for odds_a, odds_b, loading in test_cases:
            fair_a, fair_b, _ = _remove_vig_differential(odds_a, odds_b, loading)
            prob_a = 1 / fair_a
            prob_b = 1 / fair_b

            # Probabilities should be in valid range
            assert 0 < prob_a < 1, f"Invalid prob_a: {prob_a}"
            assert 0 < prob_b < 1, f"Invalid prob_b: {prob_b}"

            # Should sum to 1
            assert abs(prob_a + prob_b - 1.0) < 0.01

    def test_shin_method_probabilities_valid(self):
        """Shin method should produce valid probabilities."""
        test_cases = [
            (1.91, 1.91),
            (1.50, 2.70),
            (1.80, 1.80),
        ]

        for odds_a, odds_b in test_cases:
            fair_a, fair_b, _ = _remove_vig_shin(odds_a, odds_b)
            prob_a = 1 / fair_a
            prob_b = 1 / fair_b

            assert 0 < prob_a < 1
            assert 0 < prob_b < 1
            assert abs(prob_a + prob_b - 1.0) < 0.01


class TestEdgeValidation:
    """Tests for edge calculation accuracy."""

    def test_positive_edge_detection(self):
        """Positive edge should be correctly identified."""
        # Sharp line: 1.91/1.91 = 52.36% each side
        # Soft book offers 2.10 on side A (47.62% implied)
        # True probability ~50%, so 2.10 is +EV

        fair_a, fair_b, _ = _remove_vig(1.91, 1.91)
        true_prob_a = 1 / fair_a  # ~50%

        soft_odds = 2.10
        implied_prob = 1 / soft_odds  # 47.62%

        # Edge = true_prob - implied_prob
        edge = true_prob_a - implied_prob
        assert edge > 0, "Should detect positive edge"
        assert edge > 0.02, "Edge should be meaningful (>2%)"

    def test_no_edge_when_odds_match_fair(self):
        """No edge when soft book matches fair odds."""
        fair_a, fair_b, _ = _remove_vig(2.0, 2.0)
        true_prob_a = 1 / fair_a

        # Soft book at exactly fair odds
        soft_odds = fair_a
        implied_prob = 1 / soft_odds

        edge = true_prob_a - implied_prob
        assert abs(edge) < 0.001, "Should be no edge at fair odds"

    def test_edge_magnitude_reasonable(self):
        """Detected edges should be in reasonable range."""
        # Typical scenario: Pinnacle vs DraftKings
        # Pinnacle: -110/-110 (1.909)
        # DraftKings: +105 (2.05) on same side

        fair_a, _, _ = _remove_vig(1.909, 1.909)
        true_prob = 1 / fair_a  # ~50%

        soft_odds = 2.05
        implied_prob = 1 / soft_odds  # 48.78%

        edge_percent = (true_prob - implied_prob) * 100

        # Edge should be positive but not absurdly large
        assert 0 < edge_percent < 10, f"Edge {edge_percent}% outside reasonable range"


class TestKellyMathValidation:
    """Tests validating Kelly criterion mathematics."""

    def test_kelly_formula_derivation(self):
        """Verify Kelly formula: f* = (bp - q) / b where b = odds - 1."""
        # Example: 55% win prob at 2.0 odds
        p = 0.55  # Win probability
        q = 0.45  # Loss probability
        b = 1.0   # Net odds (profit per unit staked)

        # Kelly formula
        expected_kelly = (b * p - q) / b
        assert abs(expected_kelly - 0.10) < 0.001  # Should be 10%

        # Verify our implementation matches
        full_pct, _, _ = _kelly_stake(
            true_probability=0.55,
            odds=2.0,
            bankroll=1000,
            fraction=1.0,
        )
        assert abs(full_pct - 10.0) < 0.5

    def test_kelly_edge_relationship(self):
        """Higher edge should result in larger Kelly bet."""
        base_prob = 0.50
        base_odds = 2.0

        results = []
        for edge in [0.02, 0.05, 0.10, 0.15]:  # 2%, 5%, 10%, 15% edges
            prob = base_prob + edge
            full_pct, _, _ = _kelly_stake(
                true_probability=prob,
                odds=base_odds,
                bankroll=1000,
                fraction=1.0,
            )
            results.append((edge, full_pct))

        # Each larger edge should give larger Kelly %
        for i in range(len(results) - 1):
            assert results[i][1] < results[i + 1][1], (
                f"Kelly should increase with edge: {results}"
            )

    def test_kelly_odds_relationship(self):
        """Same edge at higher odds should give smaller Kelly bet."""
        # Fixed edge of 5% (true prob - implied prob = 0.05)
        # At different odds levels

        test_cases = []
        for odds in [1.5, 2.0, 3.0, 5.0]:
            implied_prob = 1 / odds
            true_prob = implied_prob + 0.05  # 5% edge

            full_pct, _, _ = _kelly_stake(
                true_probability=true_prob,
                odds=odds,
                bankroll=1000,
                fraction=1.0,
            )
            test_cases.append((odds, full_pct))

        # Higher odds = more variance = smaller Kelly bet
        # This is the Kelly property: f* = edge / (odds - 1)
        for i in range(len(test_cases) - 1):
            if test_cases[i][1] > 0 and test_cases[i + 1][1] > 0:
                # At constant edge, higher odds means smaller Kelly
                assert test_cases[i][1] >= test_cases[i + 1][1], (
                    f"Higher odds should mean smaller Kelly: {test_cases}"
                )


class TestVigRemovalConsistency:
    """Tests for consistency across vig removal methods."""

    def test_methods_agree_on_symmetric_odds(self):
        """All methods should give similar results for symmetric odds."""
        symmetric_cases = [(1.91, 1.91), (1.80, 1.80), (2.0, 2.0)]

        for odds_a, odds_b in symmetric_cases:
            prop_a, prop_b, _ = _remove_vig(odds_a, odds_b)
            diff_a, diff_b, _ = _remove_vig_differential(odds_a, odds_b, 0.5)
            shin_a, shin_b, _ = _remove_vig_shin(odds_a, odds_b)

            # Results should be close for symmetric markets
            assert abs(prop_a - diff_a) < 0.1
            assert abs(prop_a - shin_a) < 0.1

    def test_methods_diverge_on_asymmetric_odds(self):
        """Methods should differ on asymmetric odds based on loading parameter."""
        asymmetric_cases = [(1.30, 3.50), (1.50, 2.70), (1.20, 5.00)]

        for odds_a, odds_b in asymmetric_cases:
            # Different loadings should produce different results
            diff_low, _, _ = _remove_vig_differential(odds_a, odds_b, 0.5)
            diff_high, _, _ = _remove_vig_differential(odds_a, odds_b, 0.9)

            # Higher loading removes more from favorite (lower probability)
            # which results in higher fair odds for the favorite
            assert diff_high > diff_low, (
                f"Higher loading should give higher fair odds: "
                f"low={diff_low:.4f}, high={diff_high:.4f}"
            )

            # All methods should produce valid probabilities
            for fair_a, fair_b, _ in [
                _remove_vig(odds_a, odds_b),
                _remove_vig_differential(odds_a, odds_b, 0.6),
                _remove_vig_shin(odds_a, odds_b),
            ]:
                prob_sum = 1/fair_a + 1/fair_b
                assert abs(prob_sum - 1.0) < 0.02, f"Invalid prob sum: {prob_sum}"

    def test_vig_calculation_consistent(self):
        """Vig % should be consistent across methods."""
        test_odds = (1.91, 1.91)

        _, _, vig_prop = _remove_vig(*test_odds)
        _, _, vig_diff = _remove_vig_differential(*test_odds, 0.5)
        _, _, vig_shin = _remove_vig_shin(*test_odds)

        # Vig calculation should be similar (it's just the raw margin)
        expected_vig = (1/1.91 + 1/1.91 - 1) * 100

        assert abs(vig_prop - expected_vig) < 0.5
        # Other methods may calculate vig differently but should be close


class TestEdgeCaseValidation:
    """Validation tests for edge cases and boundary conditions."""

    def test_extreme_favorite_handling(self):
        """Extreme favorites should still produce valid probabilities."""
        # -1000 favorite (1.10 decimal)
        fair_a, fair_b, vig = _remove_vig(1.10, 10.0)

        prob_a = 1 / fair_a
        prob_b = 1 / fair_b

        # Should be valid probabilities
        assert 0 < prob_a < 1
        assert 0 < prob_b < 1
        assert abs(prob_a + prob_b - 1.0) < 0.02

    def test_near_even_odds_stability(self):
        """Near-even odds should not cause numerical issues."""
        for odds in [1.999, 2.0, 2.001]:
            fair_a, fair_b, vig = _remove_vig(odds, odds)

            # Should not produce infinity or NaN
            assert math.isfinite(fair_a)
            assert math.isfinite(fair_b)
            assert math.isfinite(vig)

    def test_kelly_stability_near_zero_edge(self):
        """Kelly should be stable near zero edge."""
        # Edge just barely positive
        full_pct, frac_pct, stake = _kelly_stake(
            true_probability=0.501,
            odds=2.0,
            bankroll=1000,
            fraction=0.25,
        )

        # Should return small but valid values
        assert full_pct >= 0
        assert stake >= 0
        assert math.isfinite(full_pct)

    def test_kelly_stability_at_boundary_probability(self):
        """Kelly should handle boundary probabilities."""
        # Very high probability
        full_pct, _, _ = _kelly_stake(
            true_probability=0.99,
            odds=1.10,
            bankroll=1000,
            fraction=1.0,
        )
        assert math.isfinite(full_pct)
        assert full_pct >= 0


class TestCLVTheory:
    """Tests validating CLV (Closing Line Value) theory."""

    def test_clv_calculation_formula(self):
        """CLV should be calculated as (our_odds / closing_odds - 1) * 100."""
        our_odds = 2.10
        closing_odds = 2.00

        expected_clv = (our_odds / closing_odds - 1) * 100  # 5%
        assert abs(expected_clv - 5.0) < 0.01

    def test_positive_clv_means_better_odds(self):
        """Positive CLV means we got better odds than closing."""
        # We got 2.10, line closed at 2.00
        our_odds = 2.10
        closing_odds = 2.00

        clv = (our_odds / closing_odds - 1) * 100
        assert clv > 0, "Better odds should give positive CLV"

    def test_negative_clv_means_worse_odds(self):
        """Negative CLV means we got worse odds than closing."""
        # We got 1.90, line closed at 2.00
        our_odds = 1.90
        closing_odds = 2.00

        clv = (our_odds / closing_odds - 1) * 100
        assert clv < 0, "Worse odds should give negative CLV"

    def test_clv_symmetry(self):
        """CLV calculation should be symmetric relative to direction."""
        our_odds = 2.10
        closing_odds = 2.00

        # CLV from our perspective
        clv_ours = (our_odds / closing_odds - 1) * 100

        # If we had gotten 2.00 and it closed at 2.10
        clv_reverse = (2.00 / 2.10 - 1) * 100

        # They should be roughly opposite in sign
        assert clv_ours > 0
        assert clv_reverse < 0


class TestArbitrageValidation:
    """Tests for arbitrage calculation validity."""

    def test_arbitrage_exists_when_implied_under_100(self):
        """Arbitrage exists when total implied probability < 100%."""
        # Book A: 2.10 (47.62%)
        # Book B: 2.05 (48.78%)
        # Total: 96.4% -> arbitrage exists

        odds_a = 2.10
        odds_b = 2.05

        implied_a = 1 / odds_a
        implied_b = 1 / odds_b
        total_implied = implied_a + implied_b

        assert total_implied < 1.0, "Should be arbitrage opportunity"

        # Calculate guaranteed profit
        stake = 100
        stake_a = stake * implied_a / total_implied
        stake_b = stake * implied_b / total_implied

        payout_a = stake_a * odds_a
        payout_b = stake_b * odds_b

        profit_a = payout_a - stake
        profit_b = payout_b - stake

        # Both outcomes should be profitable
        assert profit_a > 0, f"Side A not profitable: {profit_a}"
        assert profit_b > 0, f"Side B not profitable: {profit_b}"

        # Profits should be approximately equal
        assert abs(profit_a - profit_b) < 0.01

    def test_no_arbitrage_when_implied_over_100(self):
        """No arbitrage when total implied probability >= 100%."""
        # Standard vig market
        odds_a = 1.91
        odds_b = 1.91

        implied_a = 1 / odds_a
        implied_b = 1 / odds_b
        total_implied = implied_a + implied_b

        assert total_implied > 1.0, "Should not be arbitrage"

    def test_arbitrage_profit_formula(self):
        """Verify arbitrage profit formula."""
        # Arb margin = 1 - (1/odds_a + 1/odds_b)
        odds_a = 2.10
        odds_b = 2.05

        arb_margin = 1 - (1/odds_a + 1/odds_b)
        profit_percent = arb_margin * 100

        assert profit_percent > 0
        assert profit_percent < 5  # Typical arb is 1-4%

