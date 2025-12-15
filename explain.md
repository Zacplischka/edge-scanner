# +EV Betting: The Mathematics Behind Edge Scanner

This document explains all the mathematics and processes behind positive expected value (+EV) betting as implemented in Edge Scanner.

---

## Table of Contents

1. [Core Concept: What is +EV Betting?](#1-core-concept-what-is-ev-betting)
2. [Sharp vs Soft Books](#2-sharp-vs-soft-books)
3. [Implied Probability](#3-implied-probability)
4. [The Vig (Vigorish)](#4-the-vig-vigorish)
5. [Removing the Vig to Find True Probability](#5-removing-the-vig-to-find-true-probability)
6. [Calculating Fair Odds](#6-calculating-fair-odds)
7. [Calculating Edge Percentage](#7-calculating-edge-percentage)
8. [Expected Value Calculation](#8-expected-value-calculation)
9. [Kelly Criterion for Optimal Stake Sizing](#9-kelly-criterion-for-optimal-stake-sizing)
10. [Exchange Commission Handling](#10-exchange-commission-handling)
11. [Complete Example: Start to Finish](#11-complete-example-start-to-finish)
12. [Safety Mechanisms](#12-safety-mechanisms)

---

## 1. Core Concept: What is +EV Betting?

**Positive Expected Value (+EV) betting** is a strategy where you only place bets that have a mathematical edge in your favor over the long run.

The key insight: **Not all bookmakers are equally accurate**. Sharp bookmakers (like Pinnacle) have highly efficient odds that closely reflect true probabilities. Soft bookmakers sometimes offer odds that are "too good" compared to the true probability of an outcome.

When a soft book offers odds that imply a lower probability than the true probability, you have a +EV opportunity.

```
+EV Opportunity = Soft book odds > Fair odds (derived from sharp book)
```

---

## 2. Sharp vs Soft Books

### Sharp Books (Used as Reference)

Edge Scanner uses these books to derive "true" probabilities:

| Book | Type | Why It's Sharp |
|------|------|----------------|
| **Pinnacle** | Bookmaker | Welcomes winners, low margins, most efficient odds |
| **Betfair Exchange** | Exchange | Pure market-driven prices, wisdom of crowds |
| **Matchbook** | Exchange | Professional-focused, tight spreads |

Sharp books have:
- Very low profit margins (1-3%)
- No limits on winning bettors
- Odds that quickly adjust to new information
- High liquidity (Pinnacle handles millions in volume)

### Soft Books (Bet Targets)

Recreational-focused books like DraftKings, FanDuel, BetMGM, etc. These books:
- Have higher profit margins (5-10%+)
- Limit or ban winning bettors
- May be slower to adjust odds
- Sometimes offer promotional odds or pricing errors

---

## 3. Implied Probability

Every decimal odds price implies a probability of that outcome occurring.

### Formula

```
Implied Probability = 1 / Decimal Odds
```

### Example

| Odds | Implied Probability |
|------|---------------------|
| 2.00 | 1/2.00 = 50.0% |
| 1.50 | 1/1.50 = 66.7% |
| 3.00 | 1/3.00 = 33.3% |
| 1.91 | 1/1.91 = 52.4% |

### The Problem: Overround

If you add up the implied probabilities of all outcomes in a market, they should equal 100% if odds were fair. But bookmakers build in profit margin (the "vig"):

```
Example: Pinnacle NFL moneyline
- Team A: 1.94 → 51.5%
- Team B: 1.98 → 50.5%
- Total: 102.0% (the extra 2% is the vig)
```

---

## 4. The Vig (Vigorish)

The **vig** (also called juice, margin, or overround) is the bookmaker's built-in profit.

### Formula

```
Vig % = (Sum of Implied Probabilities - 1) × 100

Where:
  Sum of Implied Probabilities = (1/odds_a) + (1/odds_b)
```

### Example Calculation

```
Pinnacle odds: Team A @ 1.94, Team B @ 1.98

Implied_A = 1/1.94 = 0.5155 (51.55%)
Implied_B = 1/1.98 = 0.5051 (50.51%)
Total     = 1.0206 (102.06%)

Vig = (1.0206 - 1.0) × 100 = 2.06%
```

### Typical Vig by Book Type

| Book Type | Typical Vig |
|-----------|-------------|
| Sharp (Pinnacle) | 1.5-3% |
| Exchanges | 0% (but commission on wins) |
| Soft books | 4-8% |
| Promotional | Can be negative! |

---

## 5. Removing the Vig to Find True Probability

To find the "true" probability of each outcome, we must remove the vig from sharp book odds.

### Proportional Method (Used by Edge Scanner)

This method distributes the overround proportionally to each outcome's implied probability.

```python
def remove_vig(odds_a, odds_b):
    # Step 1: Calculate implied probabilities
    implied_a = 1 / odds_a
    implied_b = 1 / odds_b
    total = implied_a + implied_b

    # Step 2: Normalize to remove vig (make them sum to 1.0)
    true_prob_a = implied_a / total
    true_prob_b = implied_b / total

    # Step 3: Convert back to fair odds
    fair_odds_a = 1 / true_prob_a
    fair_odds_b = 1 / true_prob_b

    return fair_odds_a, fair_odds_b, true_prob_a, true_prob_b
```

### Example

```
Sharp odds: Team A @ 1.94, Team B @ 1.98

Step 1: Implied probabilities
  Implied_A = 1/1.94 = 0.5155
  Implied_B = 1/1.98 = 0.5051
  Total = 1.0206

Step 2: Normalize (remove vig)
  True_Prob_A = 0.5155 / 1.0206 = 0.5050 (50.50%)
  True_Prob_B = 0.5051 / 1.0206 = 0.4950 (49.50%)
  Total = 1.0000 ✓

Step 3: Fair odds
  Fair_Odds_A = 1 / 0.5050 = 1.980
  Fair_Odds_B = 1 / 0.4950 = 2.020
```

---

## 6. Calculating Fair Odds

**Fair odds** represent what the odds *should* be if there were no bookmaker margin.

```
Fair Odds = 1 / True Probability
```

These fair odds become our benchmark. If a soft book offers **better** odds than the fair odds, we have an edge.

---

## 7. Calculating Edge Percentage

Edge tells us how much better the soft book's odds are compared to fair value.

### Formula

```
Edge % = ((Soft Odds / Fair Odds) - 1) × 100
```

### Example

```
Fair odds (from Pinnacle): 2.02
Soft book (FanDuel) offers: 2.10

Edge = ((2.10 / 2.02) - 1) × 100
     = (1.0396 - 1) × 100
     = 3.96%
```

This means FanDuel is offering odds that are 3.96% better than the true fair value.

### Interpretation

| Edge % | Interpretation |
|--------|----------------|
| < 0% | Negative EV - Don't bet |
| 0-1% | Marginal - May not cover other factors |
| 1-3% | Good +EV opportunity |
| 3-7% | Excellent opportunity |
| 7%+ | Suspicious - verify odds are current |
| 20%+ | Likely stale odds or data error |

---

## 8. Expected Value Calculation

**Expected Value (EV)** tells you the average profit/loss per bet over the long run.

### Formula

```
EV = (Probability × Win Amount) - ((1 - Probability) × Stake)

Where:
  Win Amount = Stake × (Odds - 1)
```

### Alternative Formula

```
EV per $100 = (True_Probability × (Odds - 1) × 100) - ((1 - True_Probability) × 100)
```

### Example

```
True probability: 49.5% (0.495)
Soft book odds: 2.10
Stake: $100

Win amount = $100 × (2.10 - 1) = $110
Lose amount = $100

EV = (0.495 × $110) - (0.505 × $100)
   = $54.45 - $50.50
   = +$3.95 per bet

Over 1000 bets: Expected profit = $3,950
```

---

## 9. Kelly Criterion for Optimal Stake Sizing

The **Kelly Criterion** mathematically determines the optimal bet size to maximize long-term bankroll growth while managing risk.

### Formula

```
Kelly % = (bp - q) / b

Where:
  b = Decimal odds - 1 (net odds)
  p = True probability of winning
  q = 1 - p (probability of losing)
```

### Example

```
True probability (p): 49.5% = 0.495
Odds: 2.10
Bankroll: $1,000

b = 2.10 - 1 = 1.10
q = 1 - 0.495 = 0.505

Kelly = (1.10 × 0.495 - 0.505) / 1.10
      = (0.5445 - 0.505) / 1.10
      = 0.0395 / 1.10
      = 0.0359 = 3.59%

Recommended stake = $1,000 × 3.59% = $35.90
```

### Fractional Kelly

Full Kelly is mathematically optimal but very aggressive. Edge Scanner uses **fractional Kelly** (default 25%) to reduce variance:

```
Fractional Kelly Stake = Full Kelly % × Fraction × Bankroll

Example with 25% Kelly:
  = 3.59% × 0.25 × $1,000
  = 0.90% × $1,000
  = $9.00
```

### Safety Cap

Edge Scanner caps maximum stake at **25% of bankroll** regardless of edge to prevent catastrophic losses from a single bet:

```python
MAX_KELLY_PERCENT = 0.25  # Never bet more than 25% of bankroll
```

---

## 10. Exchange Commission Handling

Betting exchanges (Betfair, Matchbook) charge commission on **winning bets only**.

### How It Works

```
If you win at 2.00 odds with 5% commission:
  Gross win: $100 × (2.00 - 1) = $100
  Commission: $100 × 5% = $5
  Net win: $95

Effective odds: 1 + (gross_profit × (1 - commission)) / stake
             = 1 + ($100 × 0.95) / $100
             = 1.95
```

### In Edge Scanner

When using an exchange as the sharp reference, commission is applied to get "effective odds" before calculating fair value:

```python
def apply_commission(price, commission_rate, is_exchange):
    if not is_exchange:
        return price
    # Commission only affects the profit portion
    return 1 + (price - 1) * (1 - commission_rate)
```

---

## 11. Complete Example: Start to Finish

Let's walk through a real +EV opportunity detection:

### Scenario

```
Event: Buffalo Sabres vs Seattle Kraken
Market: Totals (Over/Under 6.0)

Sharp book (Pinnacle):
  Over 6.0:  2.00
  Under 6.0: 1.91

Soft book (Unibet):
  Over 6.0:  2.10
```

### Step 1: Remove Vig from Sharp Book

```
Implied_Over  = 1/2.00 = 0.500 (50.0%)
Implied_Under = 1/1.91 = 0.524 (52.4%)
Total = 1.024 (2.4% vig)

True_Prob_Over  = 0.500 / 1.024 = 0.4883 (48.83%)
True_Prob_Under = 0.524 / 1.024 = 0.5117 (51.17%)
```

### Step 2: Calculate Fair Odds

```
Fair_Odds_Over = 1 / 0.4883 = 2.048
```

### Step 3: Calculate Edge

```
Edge = ((2.10 / 2.048) - 1) × 100
     = (1.0254 - 1) × 100
     = 2.54%
```

### Step 4: Calculate Expected Value

```
EV per $100 = (0.4883 × $110) - (0.5117 × $100)
            = $53.71 - $51.17
            = +$2.54 per $100 wagered
```

### Step 5: Calculate Kelly Stake

```
Bankroll: $1,000
Kelly fraction: 25%

b = 2.10 - 1 = 1.10
p = 0.4883
q = 0.5117

Full Kelly = (1.10 × 0.4883 - 0.5117) / 1.10
           = (0.5371 - 0.5117) / 1.10
           = 0.0231 = 2.31%

Fractional (25%) = 2.31% × 0.25 = 0.58%
Recommended stake = $1,000 × 0.58% = $5.80
```

### Final Output

```
+EV Opportunity Found:
  Event: Buffalo Sabres vs Seattle Kraken
  Bet: Over 6.0 @ 2.10 (Unibet)
  Fair Odds: 2.05 (Pinnacle)
  Edge: 2.54%
  True Probability: 48.83%
  Kelly Stake: $5.80 (on $1,000 bankroll)
```

---

## 12. Safety Mechanisms

Edge Scanner includes several safety features:

### Edge Warning Thresholds

| Edge | Warning Level | Meaning |
|------|---------------|---------|
| 1-7% | None | Normal +EV opportunity |
| 7-10% | Caution | Verify odds haven't moved |
| 10-20% | Suspicious | Unusual - double check everything |
| 20%+ | Likely Error | Probably stale odds or data issue |

### Staleness Detection

Odds older than a configurable threshold (default: 5 minutes) are flagged as potentially stale.

### Kelly Safety Cap

Maximum recommended stake is capped at 25% of bankroll regardless of calculated edge.

### Suspicious Flagging

Opportunities meeting any warning criteria are marked as `suspicious` in the database for user awareness.

---

## Summary: The +EV Process Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                      +EV DETECTION FLOW                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  1. FETCH ODDS                                                  │
│     └─→ Get sharp book odds (Pinnacle)                          │
│     └─→ Get soft book odds (DraftKings, FanDuel, etc.)          │
│                                                                 │
│  2. BUILD SHARP REFERENCE                                       │
│     └─→ Remove vig from sharp odds                              │
│     └─→ Calculate true probabilities                            │
│     └─→ Derive fair odds                                        │
│                                                                 │
│  3. COMPARE TO SOFT BOOKS                                       │
│     └─→ For each soft book outcome:                             │
│         └─→ Calculate edge % vs fair odds                       │
│         └─→ If edge > minimum threshold (1%):                   │
│             └─→ Flag as +EV opportunity                         │
│                                                                 │
│  4. CALCULATE STAKE                                             │
│     └─→ Apply Kelly Criterion                                   │
│     └─→ Apply fractional Kelly (25%)                            │
│     └─→ Apply safety cap (max 25% bankroll)                     │
│                                                                 │
│  5. SAFETY CHECKS                                               │
│     └─→ Check for stale odds                                    │
│     └─→ Flag suspicious edges (>7%)                             │
│     └─→ Warn on likely errors (>20%)                            │
│                                                                 │
│  6. OUTPUT                                                      │
│     └─→ Display opportunity with all calculations               │
│     └─→ Save to database for tracking                           │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## Key Formulas Quick Reference

| Concept | Formula |
|---------|---------|
| **Implied Probability** | `1 / odds` |
| **Vig %** | `((1/odds_a + 1/odds_b) - 1) × 100` |
| **True Probability** | `implied_prob / sum_of_implied_probs` |
| **Fair Odds** | `1 / true_probability` |
| **Edge %** | `((soft_odds / fair_odds) - 1) × 100` |
| **EV** | `(prob × win) - ((1-prob) × stake)` |
| **Kelly %** | `(b×p - q) / b` where `b=odds-1` |
| **Exchange Effective Odds** | `1 + (odds-1) × (1-commission)` |

---

## Further Reading

- [Pinnacle's Betting Resources](https://www.pinnacle.com/en/betting-resources/)
- [Kelly Criterion (Wikipedia)](https://en.wikipedia.org/wiki/Kelly_criterion)
- [The Logic Of Sports Betting by Ed Miller](https://www.amazon.com/Logic-Sports-Betting-Ed-Miller/dp/1096929791)
- [Wisdom of Crowds in Betting Markets](https://www.researchgate.net/publication/222404337_The_Favorite-Longshot_Bias_in_Sequential_Parimutuel_Betting_with_Non-Expected_Utility_Players)
