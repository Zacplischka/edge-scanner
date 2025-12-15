"""Backtesting framework for Edge Scanner strategies."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False

from config import MAX_KELLY_PERCENT, NFL_KEY_NUMBER_PROBABILITY
from scanner import _remove_vig, _kelly_stake, _calculate_edge_percent


@dataclass
class BetResult:
    """Result of a single simulated bet."""
    timestamp: str
    sport: str
    event: str
    bet_type: str  # "arbitrage", "plus_ev", "middle"
    stake: float
    odds: float
    edge_percent: float
    outcome: str  # "win", "loss", "middle_hit"
    pnl: float
    clv: Optional[float] = None


@dataclass
class BacktestResult:
    """Results from a backtest run."""
    strategy: str
    start_date: str
    end_date: str
    total_bets: int
    total_staked: float
    total_pnl: float
    roi_percent: float
    win_rate: float
    avg_edge: float
    max_drawdown: float
    max_drawdown_percent: float
    sharpe_ratio: Optional[float] = None
    by_sport: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    by_month: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    individual_bets: List[BetResult] = field(default_factory=list)


class Backtester:
    """Backtesting engine for betting strategies."""

    def __init__(self, data: List[Dict[str, Any]]):
        """
        Initialize backtester with historical data.

        Args:
            data: List of historical opportunity dictionaries
        """
        self.data = data
        self._validate_data()

    def _validate_data(self) -> None:
        """Validate data has required fields."""
        if not self.data:
            return
        required_fields = {"type", "odds_a", "commence_time"}
        sample = self.data[0]
        missing = required_fields - set(sample.keys())
        if missing:
            print(f"Warning: Data may be missing fields: {missing}")

    @classmethod
    def from_file(cls, path: str) -> "Backtester":
        """
        Load backtester from data file.

        Args:
            path: Path to JSON or CSV file

        Returns:
            Backtester instance
        """
        path_obj = Path(path)
        if path_obj.suffix == ".json":
            with open(path) as f:
                data = json.load(f)
        elif path_obj.suffix == ".csv" and PANDAS_AVAILABLE:
            df = pd.read_csv(path)
            data = df.to_dict("records")
        else:
            raise ValueError(f"Unsupported format: {path_obj.suffix}")
        return cls(data)

    @classmethod
    def from_database(cls, since: Optional[str] = None) -> "Backtester":
        """
        Load backtester from persistence database.

        Args:
            since: Optional ISO timestamp to filter from

        Returns:
            Backtester instance
        """
        from persistence import get_opportunities
        data = get_opportunities(since=since, limit=10000)
        return cls(data)

    def run_arbitrage_backtest(
        self,
        stake: float = 100.0,
        min_roi: float = 0.5,
    ) -> BacktestResult:
        """
        Backtest arbitrage strategy.

        Args:
            stake: Total stake per opportunity
            min_roi: Minimum ROI % to include

        Returns:
            BacktestResult with performance metrics
        """
        arb_opps = [
            o for o in self.data
            if o.get("type") == "arbitrage"
            and o.get("roi_percent", 0) >= min_roi
        ]

        if not arb_opps:
            return self._empty_result("arbitrage")

        bets: List[BetResult] = []
        total_pnl = 0.0
        total_staked = 0.0

        for opp in arb_opps:
            roi = opp.get("roi_percent", 0) / 100
            profit = stake * roi
            total_pnl += profit
            total_staked += stake

            bets.append(BetResult(
                timestamp=opp.get("commence_time", ""),
                sport=opp.get("sport", ""),
                event=opp.get("event", ""),
                bet_type="arbitrage",
                stake=stake,
                odds=opp.get("odds_a", 0),
                edge_percent=opp.get("roi_percent", 0),
                outcome="win",  # Arbitrage always wins
                pnl=profit,
            ))

        return self._build_result(
            strategy="arbitrage",
            bets=bets,
            total_staked=total_staked,
            total_pnl=total_pnl,
        )

    def run_plus_ev_backtest(
        self,
        bankroll: float = 10000.0,
        kelly_fraction: float = 0.25,
        min_edge: float = 2.0,
        use_clv_filter: bool = False,
        simulate_variance: bool = True,
    ) -> BacktestResult:
        """
        Backtest +EV strategy.

        Args:
            bankroll: Starting bankroll
            kelly_fraction: Kelly fraction to use
            min_edge: Minimum edge % to bet
            use_clv_filter: Only count bets with positive CLV
            simulate_variance: If True, simulate actual wins/losses based on probability

        Returns:
            BacktestResult with performance metrics
        """
        ev_opps = [
            o for o in self.data
            if o.get("type") == "plus_ev"
            and o.get("edge_percent", 0) >= min_edge
        ]

        if use_clv_filter:
            ev_opps = [o for o in ev_opps if o.get("clv_a", 0) > 0]

        if not ev_opps:
            return self._empty_result("plus_ev")

        bets: List[BetResult] = []
        current_bankroll = bankroll
        total_staked = 0.0

        # Sort by time for proper bankroll tracking
        ev_opps.sort(key=lambda x: x.get("commence_time", ""))

        for opp in ev_opps:
            true_prob = opp.get("true_probability", 0.5)
            odds = opp.get("odds", opp.get("odds_a", 2.0))
            edge = opp.get("edge_percent", 0)

            # Calculate stake using Kelly
            _, _, stake = _kelly_stake(
                true_probability=true_prob,
                odds=odds,
                bankroll=current_bankroll,
                fraction=kelly_fraction,
            )

            if stake <= 0:
                continue

            total_staked += stake

            # Simulate outcome
            if simulate_variance:
                import random
                won = random.random() < true_prob
            else:
                # Use expected value (no variance)
                won = True  # Always "win" the expected value

            if won:
                pnl = stake * (odds - 1)
                outcome = "win"
            else:
                pnl = -stake
                outcome = "loss"

            current_bankroll += pnl

            bets.append(BetResult(
                timestamp=opp.get("commence_time", ""),
                sport=opp.get("sport", ""),
                event=opp.get("event", ""),
                bet_type="plus_ev",
                stake=stake,
                odds=odds,
                edge_percent=edge,
                outcome=outcome,
                pnl=pnl,
                clv=opp.get("clv_a"),
            ))

        total_pnl = current_bankroll - bankroll

        return self._build_result(
            strategy="plus_ev",
            bets=bets,
            total_staked=total_staked,
            total_pnl=total_pnl,
        )

    def run_middle_backtest(
        self,
        stake_per_side: float = 100.0,
        min_gap: float = 0.5,
        simulate_middle_hits: bool = True,
    ) -> BacktestResult:
        """
        Backtest middle betting strategy.

        Args:
            stake_per_side: Stake on each side
            min_gap: Minimum point gap
            simulate_middle_hits: If True, simulate middle hits based on probability

        Returns:
            BacktestResult with performance metrics
        """
        middle_opps = [
            o for o in self.data
            if o.get("type") == "middle"
            and o.get("gap", 0) >= min_gap
        ]

        if not middle_opps:
            return self._empty_result("middle")

        bets: List[BetResult] = []
        total_staked = 0.0
        total_pnl = 0.0

        for opp in middle_opps:
            total_stake = stake_per_side * 2
            total_staked += total_stake

            middle_prob = opp.get("middle_probability", 0.05)
            odds_a = opp.get("odds_a", 1.91)
            odds_b = opp.get("odds_b", 1.91)
            ev_percent = opp.get("ev_percent", 0)

            if simulate_middle_hits:
                import random
                middle_hit = random.random() < middle_prob
            else:
                middle_hit = False

            if middle_hit:
                # Both sides win!
                pnl = stake_per_side * (odds_a - 1) + stake_per_side * (odds_b - 1)
                outcome = "middle_hit"
            else:
                # One side wins, one loses - small loss due to vig
                # Simplified: assume slight loss
                pnl = -total_stake * 0.05  # ~5% loss when middle doesn't hit
                outcome = "loss"

            total_pnl += pnl

            bets.append(BetResult(
                timestamp=opp.get("commence_time", ""),
                sport=opp.get("sport", ""),
                event=opp.get("event", ""),
                bet_type="middle",
                stake=total_stake,
                odds=(odds_a + odds_b) / 2,
                edge_percent=ev_percent,
                outcome=outcome,
                pnl=pnl,
            ))

        return self._build_result(
            strategy="middle",
            bets=bets,
            total_staked=total_staked,
            total_pnl=total_pnl,
        )

    def compare_vig_methods(self) -> Dict[str, Dict[str, float]]:
        """
        Compare vig removal methods on historical data.

        Returns:
            Dictionary with method comparison stats
        """
        from scanner import _remove_vig, _remove_vig_differential, _remove_vig_shin

        methods = {
            "proportional": _remove_vig,
            "differential": _remove_vig_differential,
            "shin": _remove_vig_shin,
        }

        results = {}
        ev_opps = [o for o in self.data if o.get("type") == "plus_ev"]

        for method_name, method_func in methods.items():
            edges = []
            for opp in ev_opps:
                odds_a = opp.get("odds_a", 2.0)
                odds_b = opp.get("odds_b", 2.0)
                if odds_a > 1 and odds_b > 1:
                    fair_a, fair_b, _ = method_func(odds_a, odds_b)
                    soft_odds = opp.get("odds", odds_a)
                    edge = _calculate_edge_percent(soft_odds, fair_a)
                    edges.append(edge)

            if edges:
                results[method_name] = {
                    "avg_edge": sum(edges) / len(edges),
                    "max_edge": max(edges),
                    "min_edge": min(edges),
                    "count": len(edges),
                }

        return results

    def analyze_edge_thresholds(
        self,
        thresholds: List[float] = [1, 2, 3, 5, 7, 10],
    ) -> Dict[float, Dict[str, float]]:
        """
        Analyze performance by minimum edge threshold.

        Helps determine optimal min_edge setting.

        Args:
            thresholds: Edge thresholds to test

        Returns:
            Dictionary of threshold -> performance metrics
        """
        results = {}
        ev_opps = [o for o in self.data if o.get("type") == "plus_ev"]

        for threshold in thresholds:
            filtered = [o for o in ev_opps if o.get("edge_percent", 0) >= threshold]
            if not filtered:
                results[threshold] = {"count": 0, "avg_edge": 0, "avg_clv": 0}
                continue

            edges = [o.get("edge_percent", 0) for o in filtered]
            clvs = [o.get("clv_a", 0) for o in filtered if o.get("clv_a") is not None]

            results[threshold] = {
                "count": len(filtered),
                "avg_edge": sum(edges) / len(edges) if edges else 0,
                "max_edge": max(edges) if edges else 0,
                "avg_clv": sum(clvs) / len(clvs) if clvs else 0,
            }

        return results

    def _empty_result(self, strategy: str) -> BacktestResult:
        """Return empty result for strategy with no data."""
        return BacktestResult(
            strategy=strategy,
            start_date="",
            end_date="",
            total_bets=0,
            total_staked=0.0,
            total_pnl=0.0,
            roi_percent=0.0,
            win_rate=0.0,
            avg_edge=0.0,
            max_drawdown=0.0,
            max_drawdown_percent=0.0,
        )

    def _build_result(
        self,
        strategy: str,
        bets: List[BetResult],
        total_staked: float,
        total_pnl: float,
    ) -> BacktestResult:
        """Build BacktestResult from bet list."""
        if not bets:
            return self._empty_result(strategy)

        # Calculate metrics
        wins = [b for b in bets if b.outcome in ("win", "middle_hit")]
        win_rate = len(wins) / len(bets) * 100 if bets else 0

        edges = [b.edge_percent for b in bets]
        avg_edge = sum(edges) / len(edges) if edges else 0

        # Calculate max drawdown
        running_pnl = 0.0
        peak = 0.0
        max_dd = 0.0
        for bet in bets:
            running_pnl += bet.pnl
            if running_pnl > peak:
                peak = running_pnl
            dd = peak - running_pnl
            if dd > max_dd:
                max_dd = dd

        max_dd_pct = (max_dd / total_staked * 100) if total_staked > 0 else 0

        # Group by sport
        by_sport: Dict[str, Dict[str, Any]] = {}
        for bet in bets:
            sport = bet.sport or "unknown"
            if sport not in by_sport:
                by_sport[sport] = {"count": 0, "pnl": 0.0, "staked": 0.0}
            by_sport[sport]["count"] += 1
            by_sport[sport]["pnl"] += bet.pnl
            by_sport[sport]["staked"] += bet.stake

        # Calculate ROI for each sport
        for sport_data in by_sport.values():
            if sport_data["staked"] > 0:
                sport_data["roi"] = sport_data["pnl"] / sport_data["staked"] * 100

        # Get date range
        timestamps = [b.timestamp for b in bets if b.timestamp]
        start_date = min(timestamps) if timestamps else ""
        end_date = max(timestamps) if timestamps else ""

        return BacktestResult(
            strategy=strategy,
            start_date=start_date,
            end_date=end_date,
            total_bets=len(bets),
            total_staked=round(total_staked, 2),
            total_pnl=round(total_pnl, 2),
            roi_percent=round(total_pnl / total_staked * 100, 2) if total_staked > 0 else 0,
            win_rate=round(win_rate, 1),
            avg_edge=round(avg_edge, 2),
            max_drawdown=round(max_dd, 2),
            max_drawdown_percent=round(max_dd_pct, 2),
            by_sport=by_sport,
            individual_bets=bets,
        )

    def export_report(self, result: BacktestResult, path: str) -> None:
        """Export backtest results to JSON file."""
        report = {
            "strategy": result.strategy,
            "date_range": {"start": result.start_date, "end": result.end_date},
            "summary": {
                "total_bets": result.total_bets,
                "total_staked": result.total_staked,
                "total_pnl": result.total_pnl,
                "roi_percent": result.roi_percent,
                "win_rate": result.win_rate,
                "avg_edge": result.avg_edge,
                "max_drawdown": result.max_drawdown,
                "max_drawdown_percent": result.max_drawdown_percent,
            },
            "by_sport": result.by_sport,
            "by_month": result.by_month,
        }
        with open(path, "w") as f:
            json.dump(report, f, indent=2)


def main():
    """CLI for running backtests."""
    parser = argparse.ArgumentParser(description="Run backtests on historical data")
    parser.add_argument("--data", help="Path to historical data file (JSON or CSV)")
    parser.add_argument("--from-db", action="store_true", help="Load from persistence database")
    parser.add_argument("--since", help="Filter data since ISO timestamp")
    parser.add_argument(
        "--strategy",
        choices=["arb", "ev", "middle", "all"],
        default="all",
        help="Strategy to backtest",
    )
    parser.add_argument("--bankroll", type=float, default=10000, help="Starting bankroll for +EV")
    parser.add_argument("--stake", type=float, default=100, help="Stake amount for arb/middle")
    parser.add_argument("--kelly", type=float, default=0.25, help="Kelly fraction")
    parser.add_argument("--min-edge", type=float, default=2.0, help="Minimum edge %")
    parser.add_argument("--output", help="Output file for results")

    args = parser.parse_args()

    # Load data
    if args.from_db:
        bt = Backtester.from_database(since=args.since)
    elif args.data:
        bt = Backtester.from_file(args.data)
    else:
        print("Error: Must specify --data or --from-db")
        return

    print(f"Loaded {len(bt.data)} opportunities")
    print("-" * 50)

    # Run backtests
    if args.strategy in ("arb", "all"):
        result = bt.run_arbitrage_backtest(stake=args.stake)
        print(f"\nArbitrage Results:")
        print(f"  Bets: {result.total_bets}")
        print(f"  Staked: ${result.total_staked:,.2f}")
        print(f"  P&L: ${result.total_pnl:,.2f}")
        print(f"  ROI: {result.roi_percent:.2f}%")

    if args.strategy in ("ev", "all"):
        result = bt.run_plus_ev_backtest(
            bankroll=args.bankroll,
            kelly_fraction=args.kelly,
            min_edge=args.min_edge,
        )
        print(f"\n+EV Results:")
        print(f"  Bets: {result.total_bets}")
        print(f"  Staked: ${result.total_staked:,.2f}")
        print(f"  P&L: ${result.total_pnl:,.2f}")
        print(f"  ROI: {result.roi_percent:.2f}%")
        print(f"  Win Rate: {result.win_rate:.1f}%")
        print(f"  Max Drawdown: ${result.max_drawdown:,.2f} ({result.max_drawdown_percent:.1f}%)")

    if args.strategy in ("middle", "all"):
        result = bt.run_middle_backtest(stake_per_side=args.stake / 2)
        print(f"\nMiddle Results:")
        print(f"  Bets: {result.total_bets}")
        print(f"  Staked: ${result.total_staked:,.2f}")
        print(f"  P&L: ${result.total_pnl:,.2f}")
        print(f"  ROI: {result.roi_percent:.2f}%")

    # Export if requested
    if args.output:
        bt.export_report(result, args.output)
        print(f"\nResults exported to: {args.output}")


if __name__ == "__main__":
    main()
