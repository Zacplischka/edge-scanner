# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Edge Scanner is a sports betting analysis tool that finds three types of opportunities:
- **Arbitrage**: Guaranteed profit bets across multiple bookmakers
- **Middles**: Line gaps where both sides can win (high variance, +EV over time)
- **+EV (Positive Expected Value)**: Soft book odds better than sharp book fair value

The application fetches odds from The Odds API and analyzes them in real-time via a Flask web interface.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the application (auto-opens browser to localhost:5000)
python app.py

# Run on a specific port
python app.py --port 8080
```

**API Key**: Either set `ODDS_API_KEY` in a `.env` file or enter it manually in the UI.

## Architecture

### Backend (Python/Flask)

- **app.py**: Flask server with two routes: `/` (serves UI) and `/scan` (POST endpoint for scanning)
- **scanner.py**: Core scanning logic (~1200 lines) containing:
  - `run_scan()`: Main entry point orchestrating all scan types
  - API fetching functions: `fetch_sports()`, `fetch_odds_for_sport()`
  - Arbitrage detection: `_collect_market_entries()`, `_calculate_stakes()`
  - Middle detection: `_collect_middle_opportunities()`, `_build_middle_entry()`, `_calculate_middle_ev()`
  - +EV detection: `_collect_plus_ev_opportunities()`, `_build_sharp_reference()`, `_remove_vig()`
- **config.py**: All configuration constants including:
  - Sport/region definitions and defaults
  - Sharp books (Pinnacle, Betfair, Matchbook) and soft book lists
  - NFL key numbers and probability distributions for middle calculations
  - Kelly staking parameters

### Frontend (Single-file SPA)

- **templates/index.html**: Complete UI with embedded JavaScript (~1300 lines)
  - Tab-based interface (Arbitrage/Middles/+EV)
  - Real-time stake recalculation and filtering
  - Odds format toggle (Decimal/American)
  - Light/dark theme support
- **static/style.css**: Premium fintech-inspired design with CSS custom properties

### Data Flow

1. User configures scan (sports, regions, stake, commission rate, sharp book)
2. Frontend POSTs to `/scan` with configuration
3. Backend calls The Odds API for each sport's odds
4. Three independent analyses run on each event
5. Results deduplicated, sorted, and returned with summary statistics
6. Frontend renders tables with client-side filtering/sorting

### Key Concepts

- **Exchange vs Bookmaker**: Exchange odds (Betfair, Matchbook) have commission applied post-win. Commission rate is user-configurable.
- **Vig Removal**: Sharp book odds are converted to "fair odds" by removing the vig before comparing to soft book prices.
- **Key Numbers**: NFL spreads have higher probability at 3, 7, 10 due to scoring patterns - the scanner accounts for this in middle EV calculations.
- **Kelly Staking**: +EV tab uses Kelly criterion to size bets based on edge and bankroll.

## Configuration Constants (config.py)

Critical constants to understand when modifying behavior:
- `SHARP_BOOKS`: List of sharp references with their regions
- `SOFT_BOOK_KEYS`: Soft books eligible for +EV comparison
- `NFL_KEY_NUMBER_PROBABILITY`: Probability weights for spreads landing on key numbers
- `markets_for_sport()`: Returns valid markets per sport (American sports get moneyline, soccer doesn't)
