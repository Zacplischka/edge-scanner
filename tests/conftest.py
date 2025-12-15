"""Pytest fixtures for Edge Scanner tests."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

import persistence


@pytest.fixture
def sample_h2h_event() -> Dict[str, Any]:
    """Sample event with h2h (moneyline) market."""
    return {
        "id": "test_event_001",
        "sport_key": "americanfootball_nfl",
        "sport_title": "NFL",
        "commence_time": "2024-01-15T18:00:00Z",
        "home_team": "Kansas City Chiefs",
        "away_team": "Buffalo Bills",
        "bookmakers": [
            {
                "key": "pinnacle",
                "title": "Pinnacle",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Kansas City Chiefs", "price": 1.85},
                            {"name": "Buffalo Bills", "price": 2.05},
                        ],
                    }
                ],
            },
            {
                "key": "draftkings",
                "title": "DraftKings",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Kansas City Chiefs", "price": 1.80},
                            {"name": "Buffalo Bills", "price": 2.15},
                        ],
                    }
                ],
            },
            {
                "key": "fanduel",
                "title": "FanDuel",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Kansas City Chiefs", "price": 1.82},
                            {"name": "Buffalo Bills", "price": 2.10},
                        ],
                    }
                ],
            },
        ],
    }


@pytest.fixture
def arbitrage_event() -> Dict[str, Any]:
    """Event with known arbitrage opportunity (ROI ~3.5%)."""
    return {
        "id": "test_arb_001",
        "sport_key": "americanfootball_nfl",
        "sport_title": "NFL",
        "commence_time": "2024-01-15T18:00:00Z",
        "home_team": "Team A",
        "away_team": "Team B",
        "bookmakers": [
            {
                "key": "book_a",
                "title": "Book A",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Team A", "price": 2.10},
                            {"name": "Team B", "price": 1.80},
                        ],
                    }
                ],
            },
            {
                "key": "book_b",
                "title": "Book B",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Team A", "price": 1.85},
                            {"name": "Team B", "price": 2.05},
                        ],
                    }
                ],
            },
        ],
    }


@pytest.fixture
def middle_event() -> Dict[str, Any]:
    """Event with known middle opportunity (3.5 point gap)."""
    return {
        "id": "test_middle_001",
        "sport_key": "americanfootball_nfl",
        "sport_title": "NFL",
        "commence_time": "2024-01-15T18:00:00Z",
        "home_team": "Team A",
        "away_team": "Team B",
        "bookmakers": [
            {
                "key": "pinnacle",
                "title": "Pinnacle",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "spreads",
                        "outcomes": [
                            {"name": "Team A", "price": 1.91, "point": -3.0},
                            {"name": "Team B", "price": 1.91, "point": 3.0},
                        ],
                    }
                ],
            },
            {
                "key": "draftkings",
                "title": "DraftKings",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "spreads",
                        "outcomes": [
                            {"name": "Team A", "price": 1.91, "point": -6.5},
                            {"name": "Team B", "price": 1.91, "point": 6.5},
                        ],
                    }
                ],
            },
        ],
    }


@pytest.fixture
def plus_ev_event() -> Dict[str, Any]:
    """Event with +EV opportunity (soft book better than sharp)."""
    return {
        "id": "test_ev_001",
        "sport_key": "americanfootball_nfl",
        "sport_title": "NFL",
        "commence_time": "2024-01-15T18:00:00Z",
        "home_team": "Team A",
        "away_team": "Team B",
        "bookmakers": [
            {
                "key": "pinnacle",
                "title": "Pinnacle",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Team A", "price": 1.90},
                            {"name": "Team B", "price": 1.95},
                        ],
                    }
                ],
            },
            {
                "key": "draftkings",
                "title": "DraftKings",
                "last_update": "2024-01-15T17:55:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Team A", "price": 1.85},
                            {"name": "Team B", "price": 2.10},  # Better than fair
                        ],
                    }
                ],
            },
        ],
    }


@pytest.fixture
def temp_db(tmp_path):
    """Create temporary database for testing."""
    original_path = persistence.DB_PATH
    persistence.DB_PATH = tmp_path / "test_edge_scanner.db"
    persistence.init_db()
    yield persistence.DB_PATH
    persistence.DB_PATH = original_path


@pytest.fixture
def sample_opportunities() -> List[Dict[str, Any]]:
    """Sample opportunities for persistence tests."""
    return [
        {
            "type": "arbitrage",
            "sport": "americanfootball_nfl",
            "event_id": "evt_001",
            "event": "Team A vs Team B",
            "commence_time": "2024-01-15T18:00:00Z",
            "book_a": "draftkings",
            "book_b": "fanduel",
            "market": "h2h",
            "outcome_a": "Team A",
            "outcome_b": "Team B",
            "odds_a": 2.10,
            "odds_b": 2.05,
            "roi_percent": 3.5,
            "stake_a": 48.78,
            "stake_b": 51.22,
        },
        {
            "type": "plus_ev",
            "sport": "basketball_nba",
            "event_id": "evt_002",
            "event": "Lakers vs Celtics",
            "commence_time": "2024-01-15T20:00:00Z",
            "book": "draftkings",
            "market": "h2h",
            "outcome": "Lakers",
            "odds": 2.15,
            "edge_percent": 5.2,
            "true_probability": 0.48,
            "kelly_stake": 25.50,
            "kelly_fraction": 0.25,
            "warning": {"level": "caution", "message": "Large edge"},
        },
        {
            "type": "middle",
            "sport": "americanfootball_nfl",
            "event_id": "evt_003",
            "event": "Chiefs vs Bills",
            "commence_time": "2024-01-15T22:00:00Z",
            "book_a": "pinnacle",
            "book_b": "betmgm",
            "market": "spreads",
            "outcome_a": "Chiefs -3",
            "outcome_b": "Bills +6.5",
            "odds_a": 1.91,
            "odds_b": 1.91,
            "stake_a": 50,
            "stake_b": 50,
            "ev_percent": 2.5,
        },
    ]


@pytest.fixture
def sample_api_response() -> Dict[str, Any]:
    """Sample API response structure."""
    return {
        "success": True,
        "scan_time": "2024-01-15T17:55:00Z",
        "arbitrage": {
            "opportunities": [],
            "opportunities_count": 0,
            "summary": {},
            "stake_amount": 100.0,
        },
        "middles": {
            "opportunities": [],
            "opportunities_count": 0,
            "summary": {},
            "stake_amount": 100.0,
            "defaults": {},
        },
        "plus_ev": {
            "opportunities": [],
            "opportunities_count": 0,
            "summary": {},
            "defaults": {},
        },
        "sport_errors": [],
        "partial": False,
        "regions": ["us", "eu"],
        "commission_rate": 0.05,
    }
