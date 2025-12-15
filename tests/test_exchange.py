"""Tests for exchange detection and commission handling."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from scanner import (
    _is_exchange,
    _get_exchange_commission,
    _apply_exchange_commission,
    _get_effective_odds,
)
from config import EXCHANGE_KEYS, EXCHANGE_COMMISSION_RATES, DEFAULT_COMMISSION


class TestExchangeDetection:
    """Tests for exchange detection."""

    def test_betfair_is_exchange(self):
        """Betfair variants should be detected as exchanges."""
        assert _is_exchange("betfair_ex_eu") is True
        assert _is_exchange("betfair_ex_uk") is True
        assert _is_exchange("betfair_ex_au") is True

    def test_matchbook_is_exchange(self):
        """Matchbook should be detected as exchange."""
        assert _is_exchange("matchbook") is True

    def test_sportsbet_exchange_is_exchange(self):
        """Sportsbet Exchange should be detected as exchange."""
        assert _is_exchange("sportsbet_ex") is True

    def test_bookmakers_not_exchanges(self):
        """Regular bookmakers should not be detected as exchanges."""
        assert _is_exchange("pinnacle") is False
        assert _is_exchange("draftkings") is False
        assert _is_exchange("fanduel") is False
        assert _is_exchange("betmgm") is False

    def test_case_insensitive(self):
        """Exchange detection should be case insensitive."""
        assert _is_exchange("BETFAIR_EX_EU") is True
        assert _is_exchange("Matchbook") is True


class TestExchangeCommission:
    """Tests for exchange commission rates."""

    def test_betfair_commission(self):
        """Betfair should have 5% commission."""
        assert _get_exchange_commission("betfair_ex_eu") == 0.05
        assert _get_exchange_commission("betfair_ex_uk") == 0.05

    def test_matchbook_commission(self):
        """Matchbook should have 2% commission."""
        assert _get_exchange_commission("matchbook") == 0.02

    def test_unknown_exchange_uses_default(self):
        """Unknown exchange should use default commission."""
        result = _get_exchange_commission("unknown_exchange")
        assert result == DEFAULT_COMMISSION

    def test_custom_default_rate(self):
        """Custom default rate should be used for unknown exchanges."""
        result = _get_exchange_commission("unknown_exchange", default_rate=0.03)
        assert result == 0.03


class TestCommissionApplication:
    """Tests for applying exchange commission to odds."""

    def test_commission_reduces_profit(self):
        """Commission should reduce effective odds."""
        # Odds of 2.0, 5% commission
        # Profit = 1.0, net profit = 0.95
        # Effective odds = 1.95
        effective = _apply_exchange_commission(2.0, 0.05)
        assert abs(effective - 1.95) < 0.001

    def test_no_commission_unchanged(self):
        """0% commission should not change odds."""
        effective = _apply_exchange_commission(2.0, 0.0)
        assert effective == 2.0

    def test_higher_odds_more_impact(self):
        """Commission has larger absolute impact on higher odds."""
        low_odds_effect = 2.0 - _apply_exchange_commission(2.0, 0.05)
        high_odds_effect = 5.0 - _apply_exchange_commission(5.0, 0.05)

        assert high_odds_effect > low_odds_effect

    def test_invalid_odds_unchanged(self):
        """Odds <= 1 should return unchanged."""
        assert _apply_exchange_commission(1.0, 0.05) == 1.0
        assert _apply_exchange_commission(0.5, 0.05) == 0.5

    def test_commission_formula_correctness(self):
        """Verify the commission formula."""
        odds = 3.0  # Profit of 2x stake
        commission = 0.05  # 5%
        # Net profit = 2.0 * (1 - 0.05) = 1.90
        # Effective odds = 1 + 1.90 = 2.90
        effective = _apply_exchange_commission(odds, commission)
        assert abs(effective - 2.90) < 0.001


class TestEffectiveOdds:
    """Tests for getting effective odds with automatic exchange detection."""

    def test_exchange_odds_adjusted(self):
        """Exchange odds should be automatically adjusted."""
        # Betfair with 5% commission
        effective = _get_effective_odds("betfair_ex_eu", 2.0)
        assert effective < 2.0
        assert abs(effective - 1.95) < 0.001

    def test_bookmaker_odds_unchanged(self):
        """Bookmaker odds should not be adjusted."""
        effective = _get_effective_odds("pinnacle", 2.0)
        assert effective == 2.0

        effective = _get_effective_odds("draftkings", 2.0)
        assert effective == 2.0

    def test_matchbook_lower_commission(self):
        """Matchbook should have lower commission impact."""
        betfair_effective = _get_effective_odds("betfair_ex_eu", 2.0)
        matchbook_effective = _get_effective_odds("matchbook", 2.0)

        # Matchbook (2%) should have better odds than Betfair (5%)
        assert matchbook_effective > betfair_effective

    def test_custom_commission_rate(self):
        """Custom commission rate should be used as fallback."""
        # For an unknown exchange, should use the provided rate
        effective = _get_effective_odds(
            "unknown_exchange",
            2.0,
            user_commission_rate=0.03
        )
        # Since "unknown_exchange" is not in EXCHANGE_KEYS, odds unchanged
        assert effective == 2.0


class TestExchangeEdgeCases:
    """Edge case tests for exchange handling."""

    def test_very_low_odds(self):
        """Very low odds (heavy favorites) should still work."""
        # 1.10 odds with 5% commission
        effective = _apply_exchange_commission(1.10, 0.05)
        assert effective > 1.0
        assert effective < 1.10

    def test_very_high_odds(self):
        """Very high odds (long shots) should still work."""
        # 100.0 odds with 5% commission
        effective = _apply_exchange_commission(100.0, 0.05)
        expected = 1 + (99 * 0.95)  # 95.05
        assert abs(effective - expected) < 0.01

    def test_high_commission_rate(self):
        """High commission rates should be handled."""
        # 20% commission
        effective = _apply_exchange_commission(2.0, 0.20)
        expected = 1 + (1 * 0.80)  # 1.80
        assert abs(effective - expected) < 0.001

    def test_all_exchange_keys_valid(self):
        """All configured exchange keys should be valid."""
        for key in EXCHANGE_KEYS:
            assert _is_exchange(key) is True
            # Should have a commission rate
            rate = _get_exchange_commission(key)
            assert 0 < rate <= 0.10  # Between 0% and 10%

    def test_all_commission_rates_in_range(self):
        """All commission rates should be reasonable."""
        for key, rate in EXCHANGE_COMMISSION_RATES.items():
            assert 0 <= rate <= 0.10, f"Rate for {key} out of range: {rate}"
