"""SQLite persistence layer for Edge Scanner."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

DB_PATH = Path("data/edge_scanner.db")


def init_db() -> None:
    """Initialize database with schema."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    with get_connection() as conn:
        conn.executescript("""
            -- Enable foreign keys
            PRAGMA foreign_keys = ON;

            -- Use WAL mode for better concurrency
            PRAGMA journal_mode = WAL;

            -- Scans table: records each scan operation
            CREATE TABLE IF NOT EXISTS scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                sports TEXT,
                regions TEXT,
                arb_count INTEGER DEFAULT 0,
                middle_count INTEGER DEFAULT 0,
                ev_count INTEGER DEFAULT 0,
                api_calls_used INTEGER DEFAULT 0,
                duration_ms REAL,
                stake_amount REAL,
                sharp_book TEXT
            );

            -- Opportunities table: stores all found opportunities
            CREATE TABLE IF NOT EXISTS opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER,
                timestamp TEXT NOT NULL,
                type TEXT NOT NULL,
                sport TEXT,
                event_id TEXT,
                event_name TEXT,
                commence_time TEXT,
                book_a TEXT,
                book_b TEXT,
                market_type TEXT,
                outcome_a TEXT,
                outcome_b TEXT,
                odds_a REAL,
                odds_b REAL,
                edge_percent REAL,
                roi_percent REAL,
                stake_a REAL,
                stake_b REAL,
                kelly_stake REAL,
                kelly_fraction REAL,
                true_probability REAL,
                suspicious INTEGER DEFAULT 0,
                stale_warning INTEGER DEFAULT 0,
                warning_message TEXT,
                FOREIGN KEY (scan_id) REFERENCES scans(id) ON DELETE CASCADE
            );

            -- Tracked bets: records bets actually placed by user
            CREATE TABLE IF NOT EXISTS tracked_bets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opportunity_id INTEGER,
                placed_at TEXT NOT NULL,
                actual_stake REAL NOT NULL,
                book_used TEXT NOT NULL,
                odds_at_placement REAL NOT NULL,
                status TEXT DEFAULT 'pending',
                outcome TEXT,
                pnl REAL,
                notes TEXT,
                FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE SET NULL
            );

            -- Closing lines: stores closing odds for CLV calculation
            CREATE TABLE IF NOT EXISTS closing_lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opportunity_id INTEGER NOT NULL,
                fetched_at TEXT NOT NULL,
                closing_odds_a REAL,
                closing_odds_b REAL,
                clv_a REAL,
                clv_b REAL,
                FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
            );

            -- Indexes for common queries
            CREATE INDEX IF NOT EXISTS idx_opps_type ON opportunities(type);
            CREATE INDEX IF NOT EXISTS idx_opps_sport ON opportunities(sport);
            CREATE INDEX IF NOT EXISTS idx_opps_timestamp ON opportunities(timestamp);
            CREATE INDEX IF NOT EXISTS idx_opps_event_id ON opportunities(event_id);
            CREATE INDEX IF NOT EXISTS idx_bets_status ON tracked_bets(status);
            CREATE INDEX IF NOT EXISTS idx_scans_timestamp ON scans(timestamp);
            CREATE INDEX IF NOT EXISTS idx_closing_opp ON closing_lines(opportunity_id);
        """)


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    """Get database connection with automatic cleanup."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _utc_now_iso() -> str:
    """Get current UTC time as ISO string."""
    return datetime.now(timezone.utc).isoformat()


def save_scan(
    sports: List[str],
    regions: List[str],
    opportunities: List[Dict[str, Any]],
    api_calls: int,
    duration_ms: float = 0.0,
    stake_amount: float = 100.0,
    sharp_book: Optional[str] = None,
) -> int:
    """
    Save scan results and return scan_id.

    Args:
        sports: List of sport keys scanned
        regions: List of regions scanned
        opportunities: All opportunities found (arb, middle, plus_ev)
        api_calls: Number of API calls used
        duration_ms: Scan duration in milliseconds
        stake_amount: Stake amount used for calculations
        sharp_book: Sharp book used for +EV reference

    Returns:
        The scan_id of the saved scan
    """
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO scans (
                timestamp, sports, regions, arb_count, middle_count, ev_count,
                api_calls_used, duration_ms, stake_amount, sharp_book
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utc_now_iso(),
                ",".join(sports),
                ",".join(regions),
                sum(1 for o in opportunities if o.get("type") == "arbitrage"),
                sum(1 for o in opportunities if o.get("type") == "middle"),
                sum(1 for o in opportunities if o.get("type") == "plus_ev"),
                api_calls,
                duration_ms,
                stake_amount,
                sharp_book,
            ),
        )
        scan_id = cursor.lastrowid

        for opp in opportunities:
            _save_opportunity(conn, scan_id, opp)

        return scan_id


def _flatten_opportunity(opp: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten nested scanner output into flat structure for DB storage."""
    flat = dict(opp)  # Copy original fields
    opp_type = opp.get("type", "")

    # Extract from best_odds array (arbitrage)
    best_odds = opp.get("best_odds", [])
    if len(best_odds) >= 2:
        flat["book_a"] = best_odds[0].get("bookmaker")
        flat["book_b"] = best_odds[1].get("bookmaker")
        flat["outcome_a"] = best_odds[0].get("outcome")
        flat["outcome_b"] = best_odds[1].get("outcome")
        flat["odds_a"] = best_odds[0].get("price") or best_odds[0].get("effective_price")
        flat["odds_b"] = best_odds[1].get("price") or best_odds[1].get("effective_price")

    # Extract from stakes dict (arbitrage)
    stakes = opp.get("stakes", {})
    if stakes and "per_outcome" in stakes:
        per_outcome = stakes.get("per_outcome", {})
        outcomes = list(per_outcome.values())
        if len(outcomes) >= 2:
            flat["stake_a"] = outcomes[0].get("stake")
            flat["stake_b"] = outcomes[1].get("stake")

    # Extract from side_a/side_b (middles)
    side_a = opp.get("side_a", {})
    side_b = opp.get("side_b", {})
    if side_a and side_b:
        flat["book_a"] = side_a.get("bookmaker")
        flat["book_b"] = side_b.get("bookmaker")
        # For middles, outcome is team + line (e.g., "Lakers -3.5")
        flat["outcome_a"] = f"{side_a.get('team', '')} {side_a.get('line', '')}".strip()
        flat["outcome_b"] = f"{side_b.get('team', '')} {side_b.get('line', '')}".strip()
        flat["odds_a"] = side_a.get("price") or side_a.get("effective_price")
        flat["odds_b"] = side_b.get("price") or side_b.get("effective_price")
        # Extract stakes from nested structure
        stakes_data = opp.get("stakes", {})
        if stakes_data:
            flat["stake_a"] = stakes_data.get("side_a", {}).get("stake")
            flat["stake_b"] = stakes_data.get("side_b", {}).get("stake")
        # Map ev_percent to edge_percent for middles
        if opp.get("ev_percent") is not None:
            flat["edge_percent"] = opp.get("ev_percent")

    # Extract from +EV structure (nested bet/sharp/kelly objects)
    if opp_type == "plus_ev":
        bet = opp.get("bet", {})
        sharp = opp.get("sharp", {})
        kelly = opp.get("kelly", {})
        # Build outcome with point if present (e.g., "Over 235.5")
        outcome = bet.get("outcome", "")
        point = bet.get("point")
        if point is not None:
            outcome = f"{outcome} {point}".strip()
        flat["outcome_a"] = outcome
        flat["book_a"] = bet.get("soft_book")
        flat["odds_a"] = bet.get("soft_odds") or bet.get("effective_odds")
        flat["odds_b"] = sharp.get("fair_odds")
        flat["book_b"] = sharp.get("book")
        flat["kelly_stake"] = kelly.get("recommended_stake")
        flat["kelly_fraction"] = kelly.get("fraction_percent")
        flat["true_probability"] = sharp.get("true_probability")

    return flat


def _save_opportunity(conn: sqlite3.Connection, scan_id: int, opp: Dict[str, Any]) -> int:
    """Save individual opportunity."""
    # Flatten nested structure
    flat = _flatten_opportunity(opp)

    # Extract warning message if present
    warning = flat.get("warning")
    warning_message = warning.get("message") if isinstance(warning, dict) else None

    cursor = conn.execute(
        """
        INSERT INTO opportunities (
            scan_id, timestamp, type, sport, event_id, event_name, commence_time,
            book_a, book_b, market_type, outcome_a, outcome_b,
            odds_a, odds_b, edge_percent, roi_percent, stake_a, stake_b,
            kelly_stake, kelly_fraction, true_probability,
            suspicious, stale_warning, warning_message
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            scan_id,
            _utc_now_iso(),
            flat.get("type"),
            flat.get("sport"),
            flat.get("event_id"),
            flat.get("event"),
            flat.get("commence_time"),
            flat.get("book_a") or flat.get("book"),
            flat.get("book_b"),
            flat.get("market"),
            flat.get("outcome_a") or flat.get("outcome"),
            flat.get("outcome_b"),
            flat.get("odds_a") or flat.get("odds"),
            flat.get("odds_b"),
            flat.get("edge_percent"),
            flat.get("roi_percent"),
            flat.get("stake_a"),
            flat.get("stake_b"),
            flat.get("kelly_stake"),
            flat.get("kelly_fraction"),
            flat.get("true_probability"),
            1 if flat.get("suspicious") or flat.get("warning") else 0,
            1 if flat.get("stale_warning") else 0,
            warning_message,
        ),
    )
    return cursor.lastrowid


def get_opportunities(
    opp_type: Optional[str] = None,
    sport: Optional[str] = None,
    since: Optional[str] = None,
    limit: int = 100,
    include_suspicious: bool = True,
    scan_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Query opportunities with optional filters.

    Args:
        opp_type: Filter by type ("arbitrage", "middle", "plus_ev")
        sport: Filter by sport key
        since: ISO timestamp to filter opportunities after
        limit: Maximum number of results
        include_suspicious: Whether to include suspicious opportunities
        scan_id: Filter by specific scan ID

    Returns:
        List of opportunity dictionaries
    """
    query = "SELECT * FROM opportunities WHERE 1=1"
    params: List[Any] = []

    if scan_id is not None:
        query += " AND scan_id = ?"
        params.append(scan_id)
    if opp_type:
        query += " AND type = ?"
        params.append(opp_type)
    if sport:
        query += " AND sport = ?"
        params.append(sport)
    if since:
        query += " AND timestamp >= ?"
        params.append(since)
    if not include_suspicious:
        query += " AND suspicious = 0"

    query += " ORDER BY timestamp DESC LIMIT ?"
    params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def get_opportunity_by_id(opportunity_id: int) -> Optional[Dict[str, Any]]:
    """Get a single opportunity by ID."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)
        ).fetchone()
        return dict(row) if row else None


def get_scans(limit: int = 20) -> List[Dict[str, Any]]:
    """Get recent scan history."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM scans ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]


def mark_bet_placed(
    opportunity_id: int,
    stake: float,
    book: str,
    odds: float,
    notes: str = "",
) -> int:
    """
    Record that a bet was placed on an opportunity.

    Args:
        opportunity_id: ID of the opportunity
        stake: Actual stake placed
        book: Bookmaker used
        odds: Odds at time of placement
        notes: Optional notes

    Returns:
        The bet_id of the tracked bet
    """
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO tracked_bets (
                opportunity_id, placed_at, actual_stake, book_used, odds_at_placement, notes
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (opportunity_id, _utc_now_iso(), stake, book, odds, notes),
        )
        return cursor.lastrowid


def record_bet_outcome(bet_id: int, outcome: str, pnl: float) -> None:
    """
    Record the outcome of a tracked bet.

    Args:
        bet_id: ID of the tracked bet
        outcome: Result ("win", "loss", "push", "void")
        pnl: Profit/loss amount
    """
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE tracked_bets
            SET status = 'settled', outcome = ?, pnl = ?
            WHERE id = ?
            """,
            (outcome, pnl, bet_id),
        )


def get_tracked_bets(
    status: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Get tracked bets with optional status filter."""
    query = "SELECT * FROM tracked_bets WHERE 1=1"
    params: List[Any] = []

    if status:
        query += " AND status = ?"
        params.append(status)

    query += " ORDER BY placed_at DESC LIMIT ?"
    params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def save_closing_line(
    opportunity_id: int,
    closing_odds_a: float,
    closing_odds_b: float,
    original_odds_a: float,
    original_odds_b: float,
) -> int:
    """
    Save closing line data and calculate CLV.

    CLV (Closing Line Value) = (original_odds / closing_odds - 1) * 100
    Positive CLV means you got better odds than the closing line.

    Args:
        opportunity_id: ID of the opportunity
        closing_odds_a: Closing odds for side A
        closing_odds_b: Closing odds for side B
        original_odds_a: Original odds when opportunity was found
        original_odds_b: Original odds for side B

    Returns:
        ID of the closing line record
    """
    clv_a = ((original_odds_a / closing_odds_a) - 1) * 100 if closing_odds_a > 0 else 0
    clv_b = ((original_odds_b / closing_odds_b) - 1) * 100 if closing_odds_b > 0 else 0

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO closing_lines (
                opportunity_id, fetched_at, closing_odds_a, closing_odds_b, clv_a, clv_b
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (opportunity_id, _utc_now_iso(), closing_odds_a, closing_odds_b, clv_a, clv_b),
        )
        return cursor.lastrowid


def get_clv_stats(since: Optional[str] = None) -> Dict[str, Any]:
    """
    Get CLV performance statistics.

    Args:
        since: Optional ISO timestamp to filter from

    Returns:
        Dictionary with CLV statistics
    """
    query = """
        SELECT
            COUNT(*) as total_count,
            AVG(clv_a) as avg_clv_a,
            AVG(clv_b) as avg_clv_b,
            AVG((clv_a + clv_b) / 2) as avg_clv,
            SUM(CASE WHEN clv_a > 0 THEN 1 ELSE 0 END) as positive_clv_a_count,
            SUM(CASE WHEN clv_b > 0 THEN 1 ELSE 0 END) as positive_clv_b_count,
            MIN(clv_a) as min_clv_a,
            MAX(clv_a) as max_clv_a
        FROM closing_lines cl
        JOIN opportunities o ON cl.opportunity_id = o.id
        WHERE 1=1
    """
    params: List[Any] = []
    if since:
        query += " AND cl.fetched_at >= ?"
        params.append(since)

    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()
        if not row or row["total_count"] == 0:
            return {
                "total_count": 0,
                "avg_clv": 0.0,
                "positive_clv_rate": 0.0,
            }
        return {
            "total_count": row["total_count"],
            "avg_clv_a": round(row["avg_clv_a"] or 0, 2),
            "avg_clv_b": round(row["avg_clv_b"] or 0, 2),
            "avg_clv": round(row["avg_clv"] or 0, 2),
            "positive_clv_a_count": row["positive_clv_a_count"],
            "positive_clv_b_count": row["positive_clv_b_count"],
            "positive_clv_rate": round(
                (row["positive_clv_a_count"] / row["total_count"]) * 100
                if row["total_count"] > 0
                else 0,
                1,
            ),
            "min_clv": round(row["min_clv_a"] or 0, 2),
            "max_clv": round(row["max_clv_a"] or 0, 2),
        }


def get_bet_performance(since: Optional[str] = None) -> Dict[str, Any]:
    """
    Get tracked bet performance statistics.

    Args:
        since: Optional ISO timestamp to filter from

    Returns:
        Dictionary with performance statistics
    """
    query = """
        SELECT
            COUNT(*) as total_bets,
            SUM(CASE WHEN status = 'settled' THEN 1 ELSE 0 END) as settled_bets,
            SUM(CASE WHEN outcome = 'win' THEN 1 ELSE 0 END) as wins,
            SUM(CASE WHEN outcome = 'loss' THEN 1 ELSE 0 END) as losses,
            SUM(actual_stake) as total_staked,
            SUM(pnl) as total_pnl
        FROM tracked_bets
        WHERE 1=1
    """
    params: List[Any] = []
    if since:
        query += " AND placed_at >= ?"
        params.append(since)

    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()
        if not row or row["total_bets"] == 0:
            return {
                "total_bets": 0,
                "settled_bets": 0,
                "win_rate": 0.0,
                "total_pnl": 0.0,
                "roi": 0.0,
            }

        settled = row["settled_bets"] or 0
        wins = row["wins"] or 0
        total_staked = row["total_staked"] or 0
        total_pnl = row["total_pnl"] or 0

        return {
            "total_bets": row["total_bets"],
            "settled_bets": settled,
            "pending_bets": row["total_bets"] - settled,
            "wins": wins,
            "losses": row["losses"] or 0,
            "win_rate": round((wins / settled) * 100 if settled > 0 else 0, 1),
            "total_staked": round(total_staked, 2),
            "total_pnl": round(total_pnl, 2),
            "roi": round((total_pnl / total_staked) * 100 if total_staked > 0 else 0, 2),
        }


def get_opportunities_by_type_count(since: Optional[str] = None) -> Dict[str, int]:
    """Get opportunity counts grouped by type."""
    query = "SELECT type, COUNT(*) as count FROM opportunities WHERE 1=1"
    params: List[Any] = []
    if since:
        query += " AND timestamp >= ?"
        params.append(since)
    query += " GROUP BY type"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return {row["type"]: row["count"] for row in rows}


def get_opportunities_by_sport_count(since: Optional[str] = None) -> Dict[str, int]:
    """Get opportunity counts grouped by sport."""
    query = "SELECT sport, COUNT(*) as count FROM opportunities WHERE 1=1"
    params: List[Any] = []
    if since:
        query += " AND timestamp >= ?"
        params.append(since)
    query += " GROUP BY sport ORDER BY count DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return {row["sport"]: row["count"] for row in rows}


def get_pending_clv_opportunities(limit: int = 50) -> List[Dict[str, Any]]:
    """
    Get opportunities that need closing line capture.

    Returns opportunities where:
    - commence_time is in the past (game has started)
    - No closing line record exists yet
    """
    query = """
        SELECT o.* FROM opportunities o
        LEFT JOIN closing_lines cl ON o.id = cl.opportunity_id
        WHERE cl.id IS NULL
        AND o.commence_time IS NOT NULL
        AND datetime(o.commence_time) < datetime('now')
        ORDER BY o.timestamp DESC
        LIMIT ?
    """
    with get_connection() as conn:
        rows = conn.execute(query, (limit,)).fetchall()
        return [dict(row) for row in rows]


def delete_old_data(days: int = 90) -> int:
    """
    Delete data older than specified days.

    Args:
        days: Number of days to retain

    Returns:
        Number of scans deleted (opportunities cascade)
    """
    cutoff = datetime.now(timezone.utc).isoformat()
    # Simple approach: delete by scan timestamp
    with get_connection() as conn:
        cursor = conn.execute(
            """
            DELETE FROM scans
            WHERE datetime(timestamp) < datetime('now', '-' || ? || ' days')
            """,
            (days,),
        )
        return cursor.rowcount
