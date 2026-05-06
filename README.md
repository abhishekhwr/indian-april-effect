# Tax-Loss Harvesting & The April Effect in Indian Equities

Does tax-loss selling before India's March 31 fiscal year-end create a tradeable bounce in April?

This project tests whether stocks beaten down through February face accelerated selling pressure in March (from tax-loss harvesting and mutual fund NAV window-dressing), followed by a snap-back in early April once the calendar-driven selling lifts.

## Why India Is Different from the US

The classic "January Effect" has been studied extensively in US markets. India's version has structural features that make it potentially more pronounced:

- **No wash-sale rule.** Sell on March 30, buy back on April 1. Zero restrictions. This means more participants harvest losses, which should amplify both the selling pressure and the subsequent bounce.
- **LTCG exemption threshold (₹1.25 lakh)** creates specific retail incentive structures around the fiscal year boundary.
- **Mutual fund NAV window-dressing** adds institutional selling pressure in March.
- **FII flows** often reverse in April after March-end rebalancing.

## Key Findings (FY21–FY25)

**1. March selling pressure is real and statistically significant.**
Beaten-down stocks (Decile 1) underperform winners (Decile 10) by 3.51% in the last two weeks of March (p<0.01). A clear staircase pattern: the worse a stock performed during the year, the more it gets hammered in late March.

**2. The April bounce exists but is inconsistent.**
Losers outperformed winners in early April (Apr 1–15) in 4 out of 5 years. But the effect fades by late April. Full-month results favour losers only 40% of the time.

**3. It's regime-dependent, not a calendar trade.**
Mean-reversion worked after high-dispersion or correction years (FY22, FY25). In trending bull markets (FY21, FY23, FY24), momentum dominated and winners kept winning. The pooled regression beta is positive (+0.016, p<0.01), indicating momentum, not reversion, as the dominant force.

**4. The actionable window is Apr 1–15.**
The first two weeks of April show the most consistent loser bounce. Holding through full April dilutes the edge as momentum reasserts itself.

## FY26 Out-of-Sample Backtest (April 2026)

The screener was built on March 22, 2026, during the Iran–Israel war selloff that hammered Indian equities through February and March. The thesis: FY26's high-dispersion, panic-driven selling resembled FY22 and FY25 — the two years where mean-reversion worked historically.

**Result: the April Effect was strongly present in FY26.**

| Group | Full April Return | Excess vs Nifty 50 | Hit Rate |
|-------|------------------:|-------------------:|---------:|
| Screener candidates (n=45) | +23.10% | +15.64% | 100% |
| Screener D1 only (n=38) | +24.25% | +16.79% | 100% |
| Universe Decile 1 (n=50) | +23.29% | +15.83% | 100% |
| Universe Decile 10 (n=50) | +14.52% | +7.06% | 98% |
| Nifty 50 benchmark | +7.46% | — | — |

The D1 vs D10 spread was +8.77 percentage points (p < 0.001). Every single screener candidate posted a positive return in April. The top performers — Ola Electric (+60%), Cohance (+60%), Reliance Power (+41%) — showed the sharpest reversals, consistent with the tax-loss harvesting snap-back thesis.

FY26 confirms the regime-dependence finding: the April Effect works after high-dispersion, correction-heavy years (now 3 out of 3 such setups: FY22, FY25, FY26), and doesn't work in trending bull markets (FY21, FY23, FY24). The pattern is not a calendar trade — it's a conditional bet on the market regime.

## Data & Methodology

| Parameter | Value |
|-----------|-------|
| Universe | Nifty 500 constituents (NSE) |
| Timeframe | FY2020-21 through FY2024-25 (5 fiscal years) |
| Benchmark | Nifty 50 (^NSEI) |
| Data Source | yfinance (.NS tickers) |
| Coverage | 2,107 stock-year observations |

### Analysis Pipeline

1. Calculate each stock's return from Apr 1 to Feb 28 for each fiscal year
2. Sort into deciles (Decile 1 = worst losers, Decile 10 = best winners)
3. Track performance in four windows: Mar 1–15, Mar 16–31, Apr 1–15, Apr 16–30
4. Calculate excess returns vs Nifty 50
5. Run t-tests (D1 vs D10) and OLS regression (April return ~ prior return) with HC3 robust standard errors

### Screener (Current Year)

`screener.py` identifies FY26 candidates for early April positioning with filters:
- Decile 1 or 2 (down >28% YTD)
- Market cap > ₹5,000 crore
- Average daily trading volume > ₹5 crore
- Positive book value (no financial distress)
- Crude oil beta calculated for each stock (lower = less exposure to oil-driven selloff)

## Project Structure

```
├── CLAUDE.md                  # Project spec and context for Claude Code
├── fetch_nifty500_tickers.py  # Fetches current Nifty 500 constituent list
├── fetch_prices.py            # Pulls daily OHLCV data via yfinance
├── analysis.py                # Core statistical analysis (deciles, t-tests, regression)
├── screener.py                # Current-year candidate screening
├── plots/
│   └── dashboard.jsx          # Interactive visualization dashboard
├── results/
│   ├── summary_report.txt     # Full narrative report
│   ├── stock_level_data.csv   # 2,107 rows — all returns per stock × FY
│   ├── decile_returns_*.csv   # Decile aggregates (pooled and by FY)
│   ├── ttest_*.csv            # D1 vs D10 t-test results
│   └── regression_*.csv       # OLS regression outputs
└── screener_output/
    └── fy26_candidates_*.csv  # Current year candidate list
```

## Usage

### 1. Fetch Data

```bash
python fetch_nifty500_tickers.py          # Get Nifty 500 constituent list
python fetch_prices.py --workers 8        # Pull 5+ years of daily prices
```

### 2. Run Analysis

```bash
python analysis.py                        # Generates all results/ files
```

### 3. Run Screener

```bash
python screener.py                        # Outputs to screener_output/
```

Data files are excluded from the repo (see `.gitignore`) since they can be regenerated by running the fetch scripts. You'll need an internet connection for yfinance to pull NSE data.

## Limitations

- **Small sample size.** 5 fiscal years is thin for drawing robust conclusions about a seasonal anomaly. The R² values (1–4%) confirm that prior returns explain almost nothing about April performance.
- **Survivorship bias.** The analysis uses current Nifty 500 constituents applied retroactively. Stocks that were in the index 5 years ago but dropped out are missing.
- **No transaction costs.** Real-world implementation would face brokerage, impact cost, and STT.
- **Regime dependence.** The effect's inconsistency means any single year's outcome is highly uncertain.

## Built With

This project was built collaboratively using [Claude Code](https://docs.anthropic.com/en/docs/claude-code) as an AI pair programmer, with [Claude.ai](https://claude.ai) for analysis interpretation and visualization. The entire pipeline — from data fetching to statistical analysis to the interactive dashboard — was developed across four working sessions.

## License

MIT
