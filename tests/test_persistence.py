"""Tests for SQLite persistence layer."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import persistence


class TestDatabaseInitialization:
    """Tests for database initialization."""

    def test_init_creates_tables(self, temp_db):
        """init_db should create all required tables."""
        with persistence.get_connection() as conn:
            # Check tables exist
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            table_names = {t["name"] for t in tables}

            assert "scans" in table_names
            assert "opportunities" in table_names
            assert "tracked_bets" in table_names
            assert "closing_lines" in table_names

    def test_init_is_idempotent(self, temp_db):
        """init_db should be safe to call multiple times."""
        # First call already happened in fixture
        persistence.init_db()  # Second call
        persistence.init_db()  # Third call

        # Should still work
        with persistence.get_connection() as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            assert len(tables) > 0


class TestScanPersistence:
    """Tests for scan saving and retrieval."""

    def test_save_scan_returns_id(self, temp_db, sample_opportunities):
        """save_scan should return a valid scan ID."""
        scan_id = persistence.save_scan(
            sports=["nfl", "nba"],
            regions=["us", "eu"],
            opportunities=sample_opportunities,
            api_calls=5,
            duration_ms=1500.0,
            stake_amount=100.0,
            sharp_book="pinnacle",
        )
        assert isinstance(scan_id, int)
        assert scan_id > 0

    def test_save_scan_counts_by_type(self, temp_db, sample_opportunities):
        """save_scan should correctly count opportunity types."""
        persistence.save_scan(
            sports=["nfl"],
            regions=["us"],
            opportunities=sample_opportunities,
            api_calls=3,
        )

        scans = persistence.get_scans(limit=1)
        assert len(scans) == 1
        scan = scans[0]
        assert scan["arb_count"] == 1  # 1 arbitrage in sample
        assert scan["ev_count"] == 1  # 1 plus_ev in sample
        assert scan["middle_count"] == 1  # 1 middle in sample

    def test_get_scans_returns_recent_first(self, temp_db):
        """get_scans should return most recent first."""
        # Save two scans
        persistence.save_scan(["nfl"], ["us"], [], 1)
        persistence.save_scan(["nba"], ["us"], [], 2)

        scans = persistence.get_scans(limit=2)
        assert len(scans) == 2
        # Second scan should be first (most recent)
        assert "nba" in scans[0]["sports"]


class TestOpportunityPersistence:
    """Tests for opportunity saving and retrieval."""

    def test_opportunities_saved_with_scan(self, temp_db, sample_opportunities):
        """Opportunities should be saved when scan is saved."""
        persistence.save_scan(
            sports=["nfl", "nba"],
            regions=["us"],
            opportunities=sample_opportunities,
            api_calls=3,
        )

        opps = persistence.get_opportunities(limit=10)
        assert len(opps) == 3  # All 3 sample opportunities

    def test_filter_by_type(self, temp_db, sample_opportunities):
        """get_opportunities should filter by type."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)

        arb_opps = persistence.get_opportunities(opp_type="arbitrage")
        assert len(arb_opps) == 1
        assert arb_opps[0]["type"] == "arbitrage"

        ev_opps = persistence.get_opportunities(opp_type="plus_ev")
        assert len(ev_opps) == 1
        assert ev_opps[0]["type"] == "plus_ev"

    def test_filter_by_sport(self, temp_db, sample_opportunities):
        """get_opportunities should filter by sport."""
        persistence.save_scan(["nfl", "nba"], ["us"], sample_opportunities, 1)

        nfl_opps = persistence.get_opportunities(sport="americanfootball_nfl")
        assert len(nfl_opps) == 2  # arb and middle

        nba_opps = persistence.get_opportunities(sport="basketball_nba")
        assert len(nba_opps) == 1  # plus_ev

    def test_get_opportunity_by_id(self, temp_db, sample_opportunities):
        """get_opportunity_by_id should return correct opportunity."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)

        opps = persistence.get_opportunities(limit=1)
        opp_id = opps[0]["id"]

        opp = persistence.get_opportunity_by_id(opp_id)
        assert opp is not None
        assert opp["id"] == opp_id

    def test_get_opportunity_by_id_not_found(self, temp_db):
        """get_opportunity_by_id should return None for invalid ID."""
        opp = persistence.get_opportunity_by_id(99999)
        assert opp is None

    def test_suspicious_flag_saved(self, temp_db, sample_opportunities):
        """Suspicious/warning flags should be saved."""
        persistence.save_scan(["nba"], ["us"], sample_opportunities, 1)

        ev_opps = persistence.get_opportunities(opp_type="plus_ev")
        assert len(ev_opps) == 1
        assert ev_opps[0]["suspicious"] == 1  # Has warning
        assert ev_opps[0]["warning_message"] == "Large edge"


class TestBetTracking:
    """Tests for bet tracking functionality."""

    def test_mark_bet_placed(self, temp_db, sample_opportunities):
        """mark_bet_placed should create bet record."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=1)
        opp_id = opps[0]["id"]

        bet_id = persistence.mark_bet_placed(
            opportunity_id=opp_id,
            stake=50.0,
            book="draftkings",
            odds=2.10,
            notes="Test bet",
        )
        assert isinstance(bet_id, int)
        assert bet_id > 0

    def test_get_tracked_bets(self, temp_db, sample_opportunities):
        """get_tracked_bets should return placed bets."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=1)
        opp_id = opps[0]["id"]

        persistence.mark_bet_placed(opp_id, 50.0, "draftkings", 2.10)

        bets = persistence.get_tracked_bets()
        assert len(bets) == 1
        assert bets[0]["actual_stake"] == 50.0
        assert bets[0]["book_used"] == "draftkings"
        assert bets[0]["status"] == "pending"

    def test_record_bet_outcome(self, temp_db, sample_opportunities):
        """record_bet_outcome should update bet status."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=1)
        opp_id = opps[0]["id"]

        bet_id = persistence.mark_bet_placed(opp_id, 50.0, "draftkings", 2.10)
        persistence.record_bet_outcome(bet_id, "win", 55.0)

        bets = persistence.get_tracked_bets()
        assert bets[0]["status"] == "settled"
        assert bets[0]["outcome"] == "win"
        assert bets[0]["pnl"] == 55.0

    def test_filter_bets_by_status(self, temp_db, sample_opportunities):
        """get_tracked_bets should filter by status."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=2)

        bet1_id = persistence.mark_bet_placed(opps[0]["id"], 50.0, "dk", 2.0)
        bet2_id = persistence.mark_bet_placed(opps[1]["id"], 50.0, "fd", 2.0)

        persistence.record_bet_outcome(bet1_id, "win", 50.0)

        pending = persistence.get_tracked_bets(status="pending")
        assert len(pending) == 1

        settled = persistence.get_tracked_bets(status="settled")
        assert len(settled) == 1


class TestCLVTracking:
    """Tests for CLV (Closing Line Value) tracking."""

    def test_save_closing_line(self, temp_db, sample_opportunities):
        """save_closing_line should create CLV record."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=1)
        opp_id = opps[0]["id"]

        cl_id = persistence.save_closing_line(
            opportunity_id=opp_id,
            closing_odds_a=2.05,
            closing_odds_b=2.00,
            original_odds_a=2.10,
            original_odds_b=2.05,
        )
        assert isinstance(cl_id, int)
        assert cl_id > 0

    def test_clv_calculation(self, temp_db, sample_opportunities):
        """CLV should be calculated correctly."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=1)
        opp_id = opps[0]["id"]

        # Original: 2.10, Closing: 2.05
        # CLV = (2.10 / 2.05 - 1) * 100 = 2.44%
        persistence.save_closing_line(
            opportunity_id=opp_id,
            closing_odds_a=2.05,
            closing_odds_b=2.00,
            original_odds_a=2.10,
            original_odds_b=2.05,
        )

        stats = persistence.get_clv_stats()
        assert stats["total_count"] == 1
        assert stats["avg_clv_a"] > 2.0  # ~2.44%

    def test_get_clv_stats_empty(self, temp_db):
        """get_clv_stats should handle empty data."""
        stats = persistence.get_clv_stats()
        assert stats["total_count"] == 0
        assert stats["avg_clv"] == 0.0

    def test_get_pending_clv_opportunities(self, temp_db):
        """get_pending_clv_opportunities should return events needing CLV."""
        # Create an opportunity with past commence time
        opp = {
            "type": "plus_ev",
            "sport": "nfl",
            "event": "Test",
            "commence_time": "2020-01-01T00:00:00Z",  # In the past
            "odds": 2.10,
        }
        persistence.save_scan(["nfl"], ["us"], [opp], 1)

        pending = persistence.get_pending_clv_opportunities()
        assert len(pending) == 1


class TestPerformanceStats:
    """Tests for performance statistics."""

    def test_get_bet_performance_empty(self, temp_db):
        """get_bet_performance should handle empty data."""
        perf = persistence.get_bet_performance()
        assert perf["total_bets"] == 0
        assert perf["win_rate"] == 0.0
        assert perf["roi"] == 0.0

    def test_get_bet_performance_with_data(self, temp_db, sample_opportunities):
        """get_bet_performance should calculate stats correctly."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)
        opps = persistence.get_opportunities(limit=3)

        # Place 3 bets
        bet1 = persistence.mark_bet_placed(opps[0]["id"], 100.0, "dk", 2.0)
        bet2 = persistence.mark_bet_placed(opps[1]["id"], 100.0, "fd", 2.0)
        bet3 = persistence.mark_bet_placed(opps[2]["id"], 100.0, "mgm", 2.0)

        # 2 wins, 1 loss
        persistence.record_bet_outcome(bet1, "win", 100.0)
        persistence.record_bet_outcome(bet2, "win", 100.0)
        persistence.record_bet_outcome(bet3, "loss", -100.0)

        perf = persistence.get_bet_performance()
        assert perf["total_bets"] == 3
        assert perf["settled_bets"] == 3
        assert perf["wins"] == 2
        assert perf["losses"] == 1
        assert perf["win_rate"] == pytest.approx(66.7, abs=0.1)
        assert perf["total_pnl"] == 100.0  # +100 +100 -100

    def test_get_opportunities_by_type_count(self, temp_db, sample_opportunities):
        """get_opportunities_by_type_count should group correctly."""
        persistence.save_scan(["nfl"], ["us"], sample_opportunities, 1)

        counts = persistence.get_opportunities_by_type_count()
        assert counts.get("arbitrage") == 1
        assert counts.get("plus_ev") == 1
        assert counts.get("middle") == 1

    def test_get_opportunities_by_sport_count(self, temp_db, sample_opportunities):
        """get_opportunities_by_sport_count should group correctly."""
        persistence.save_scan(["nfl", "nba"], ["us"], sample_opportunities, 1)

        counts = persistence.get_opportunities_by_sport_count()
        assert counts.get("americanfootball_nfl") == 2
        assert counts.get("basketball_nba") == 1
