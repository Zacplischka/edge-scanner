from __future__ import annotations

import argparse
import os
import socket
import threading
import webbrowser
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

from config import (
    DEFAULT_BANKROLL,
    DEFAULT_COMMISSION,
    DEFAULT_KELLY_FRACTION,
    DEFAULT_REGION_KEYS,
    DEFAULT_SHARP_BOOK,
    DEFAULT_SPORT_OPTIONS,
    KELLY_OPTIONS,
    MIN_EDGE_PERCENT,
    REGION_OPTIONS,
    SHARP_BOOKS,
)
from scanner import run_scan
from persistence import (
    init_db,
    save_scan,
    get_opportunities,
    get_opportunity_by_id,
    get_scans,
    mark_bet_placed,
    record_bet_outcome,
    get_tracked_bets,
    save_closing_line,
    get_clv_stats,
    get_bet_performance,
    get_opportunities_by_type_count,
    get_opportunities_by_sport_count,
    get_pending_clv_opportunities,
)

load_dotenv()

app = Flask(__name__)
ENV_API_KEY = os.getenv("ODDS_API_KEY") or os.getenv("THEODDSAPI_API_KEY")


@app.route("/")
def index() -> str:
    return render_template(
        "index.html",
        default_sports=DEFAULT_SPORT_OPTIONS,
        region_options=REGION_OPTIONS,
        default_commission_percent=int(DEFAULT_COMMISSION * 100),
        has_env_key=bool(ENV_API_KEY),
        sharp_books=SHARP_BOOKS,
        default_sharp_book=DEFAULT_SHARP_BOOK,
        default_min_edge_percent=MIN_EDGE_PERCENT,
        default_bankroll=DEFAULT_BANKROLL,
        default_kelly_fraction=DEFAULT_KELLY_FRACTION,
        kelly_options=KELLY_OPTIONS,
    )


@app.route("/scan", methods=["POST"])
def scan() -> tuple:
    payload = request.get_json(force=True, silent=True) or {}
    api_key = ENV_API_KEY or (payload.get("apiKey") or "").strip()
    sports = payload.get("sports") or []
    all_sports = bool(payload.get("allSports"))
    stake = payload.get("stake")
    regions = payload.get("regions")
    commission = payload.get("commission")
    sharp_book = (payload.get("sharpBook") or DEFAULT_SHARP_BOOK).strip().lower()
    try:
        min_edge_percent = (
            float(payload.get("minEdgePercent")) if payload.get("minEdgePercent") is not None else MIN_EDGE_PERCENT
        )
    except (TypeError, ValueError):
        min_edge_percent = MIN_EDGE_PERCENT
    min_edge_percent = max(0.0, min_edge_percent)
    try:
        bankroll_value = float(payload.get("bankroll")) if payload.get("bankroll") is not None else DEFAULT_BANKROLL
    except (TypeError, ValueError):
        bankroll_value = DEFAULT_BANKROLL
    bankroll_value = max(0.0, bankroll_value)
    try:
        kelly_fraction = (
            float(payload.get("kellyFraction"))
            if payload.get("kellyFraction") is not None
            else DEFAULT_KELLY_FRACTION
        )
    except (TypeError, ValueError):
        kelly_fraction = DEFAULT_KELLY_FRACTION
    kelly_fraction = max(0.0, min(kelly_fraction, 1.0))
    try:
        stake_value = float(stake) if stake is not None else 100.0
    except (TypeError, ValueError):
        stake_value = 100.0
    if isinstance(regions, list):
        regions_value = [str(region) for region in regions if isinstance(region, str)]
    else:
        regions_value = None
    try:
        commission_percent = float(commission) if commission is not None else None
    except (TypeError, ValueError):
        commission_percent = None
    commission_rate = (
        commission_percent / 100.0 if commission_percent is not None else DEFAULT_COMMISSION
    )
    result = run_scan(
        api_key,
        sports,
        all_sports,
        stake_value,
        regions_value or DEFAULT_REGION_KEYS,
        commission_rate,
        sharp_book=sharp_book,
        min_edge_percent=min_edge_percent,
        bankroll=bankroll_value,
        kelly_fraction=kelly_fraction,
    )

    # Save scan results to database
    if result.get("success"):
        all_opportunities = []
        arb_data = result.get("arbitrage", {})
        mid_data = result.get("middles", {})
        ev_data = result.get("plus_ev", {})
        # Add type field to each opportunity
        for opp in arb_data.get("opportunities", []):
            opp["type"] = "arbitrage"
            all_opportunities.append(opp)
        for opp in mid_data.get("opportunities", []):
            opp["type"] = "middle"
            all_opportunities.append(opp)
        for opp in ev_data.get("opportunities", []):
            opp["type"] = "plus_ev"
            all_opportunities.append(opp)
        api_calls = arb_data.get("summary", {}).get("api_calls_used", 0)
        save_scan(
            sports=sports if sports else ["all"],
            regions=regions_value or DEFAULT_REGION_KEYS,
            opportunities=all_opportunities,
            api_calls=api_calls,
            stake_amount=stake_value,
            sharp_book=sharp_book,
        )

    status = 200 if result.get("success") else result.get("error_code", 500)
    return jsonify(result), status


# -----------------------------------------------------------------------------
# Persistence & CLV Tracking API Endpoints
# -----------------------------------------------------------------------------


@app.route("/api/dashboard", methods=["GET"])
def api_dashboard():
    """Get dashboard statistics."""
    since = request.args.get("since")
    return jsonify({
        "success": True,
        "clv_stats": get_clv_stats(since),
        "bet_performance": get_bet_performance(since),
        "by_type": get_opportunities_by_type_count(since),
        "by_sport": get_opportunities_by_sport_count(since),
        "recent_scans": get_scans(limit=10),
    })


@app.route("/api/opportunities", methods=["GET"])
def api_opportunities():
    """Get historical opportunities with optional filters."""
    opp_type = request.args.get("type")
    sport = request.args.get("sport")
    since = request.args.get("since")
    limit = min(int(request.args.get("limit", 100)), 500)
    include_suspicious = request.args.get("include_suspicious", "true").lower() == "true"
    scan_id = request.args.get("scan_id")
    scan_id_int = int(scan_id) if scan_id else None

    opportunities = get_opportunities(
        opp_type=opp_type,
        sport=sport,
        since=since,
        limit=limit,
        include_suspicious=include_suspicious,
        scan_id=scan_id_int,
    )
    return jsonify({"success": True, "opportunities": opportunities, "count": len(opportunities)})


@app.route("/api/opportunities/<int:opp_id>", methods=["GET"])
def api_opportunity_detail(opp_id: int):
    """Get details of a specific opportunity."""
    opp = get_opportunity_by_id(opp_id)
    if not opp:
        return jsonify({"success": False, "error": "Opportunity not found"}), 404
    return jsonify({"success": True, "opportunity": opp})


@app.route("/api/scans", methods=["GET"])
def api_scans():
    """Get scan history."""
    limit = min(int(request.args.get("limit", 20)), 100)
    scans = get_scans(limit=limit)
    return jsonify({"success": True, "scans": scans, "count": len(scans)})


@app.route("/api/bets", methods=["GET"])
def api_bets():
    """Get tracked bets."""
    status = request.args.get("status")
    limit = min(int(request.args.get("limit", 50)), 200)
    bets = get_tracked_bets(status=status, limit=limit)
    return jsonify({"success": True, "bets": bets, "count": len(bets)})


@app.route("/api/bets", methods=["POST"])
def api_place_bet():
    """Record a bet placed on an opportunity."""
    payload = request.get_json(force=True, silent=True) or {}

    required = ["opportunity_id", "stake", "book", "odds"]
    missing = [f for f in required if f not in payload]
    if missing:
        return jsonify({"success": False, "error": f"Missing fields: {missing}"}), 400

    try:
        bet_id = mark_bet_placed(
            opportunity_id=int(payload["opportunity_id"]),
            stake=float(payload["stake"]),
            book=str(payload["book"]),
            odds=float(payload["odds"]),
            notes=str(payload.get("notes", "")),
        )
        return jsonify({"success": True, "bet_id": bet_id})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/bets/<int:bet_id>/outcome", methods=["POST"])
def api_bet_outcome(bet_id: int):
    """Record the outcome of a tracked bet."""
    payload = request.get_json(force=True, silent=True) or {}

    outcome = payload.get("outcome")
    if outcome not in ("win", "loss", "push", "void"):
        return jsonify({"success": False, "error": "Invalid outcome"}), 400

    try:
        pnl = float(payload.get("pnl", 0))
        record_bet_outcome(bet_id, outcome, pnl)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/clv/pending", methods=["GET"])
def api_pending_clv():
    """Get opportunities awaiting closing line capture."""
    limit = min(int(request.args.get("limit", 50)), 200)
    pending = get_pending_clv_opportunities(limit=limit)
    return jsonify({"success": True, "pending": pending, "count": len(pending)})


@app.route("/api/clv/capture/<int:opp_id>", methods=["POST"])
def api_capture_clv(opp_id: int):
    """Capture closing line for an opportunity."""
    payload = request.get_json(force=True, silent=True) or {}

    required = ["closing_odds_a", "closing_odds_b", "original_odds_a", "original_odds_b"]
    missing = [f for f in required if f not in payload]
    if missing:
        return jsonify({"success": False, "error": f"Missing fields: {missing}"}), 400

    try:
        cl_id = save_closing_line(
            opportunity_id=opp_id,
            closing_odds_a=float(payload["closing_odds_a"]),
            closing_odds_b=float(payload["closing_odds_b"]),
            original_odds_a=float(payload["original_odds_a"]),
            original_odds_b=float(payload["original_odds_b"]),
        )
        return jsonify({"success": True, "closing_line_id": cl_id})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/clv/stats", methods=["GET"])
def api_clv_stats():
    """Get CLV performance statistics."""
    since = request.args.get("since")
    stats = get_clv_stats(since)
    return jsonify({"success": True, "stats": stats})


@app.route("/dashboard")
def dashboard():
    """Performance dashboard view."""
    return render_template("dashboard.html")


def _port_available(port: int) -> bool:
    if port <= 0:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(0.5)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _choose_port(preferred: Optional[int]) -> int:
    candidates = []
    if preferred:
        candidates.append(preferred)
    candidates.extend([5000, 5050, 8000])
    seen = set()
    for port in candidates:
        if port in seen:
            continue
        seen.add(port)
        if _port_available(port):
            return port
    return 0  # fall back to OS-chosen port


def open_browser(port: int) -> None:
    webbrowser.open_new(f"http://localhost:{port}/")


def ensure_data_dir() -> None:
    Path("data").mkdir(exist_ok=True)
    # Initialize database on startup
    init_db()


def main() -> None:
    parser = argparse.ArgumentParser(description="Sports Arbitrage Scanner server")
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port to run the local server on (default 5000, auto-fallback if busy)",
    )
    args = parser.parse_args()

    ensure_data_dir()
    port = _choose_port(args.port)
    if port > 0:
        timer = threading.Timer(1.0, open_browser, args=(port,))
        timer.start()
    else:
        timer = None
    try:
        app.run(port=port or 0, debug=False)
    finally:
        if timer:
            timer.cancel()


if __name__ == "__main__":
    main()
