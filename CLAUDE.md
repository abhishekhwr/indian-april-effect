# Indian Tax-Loss Harvesting & April Effect Study

## Project Purpose
Quantitative study to test whether stocks beaten down through February in the Indian market experience accelerated selling in March (fiscal year-end tax-loss harvesting) followed by a snap-back in April. India's fiscal year ends March 31. There is no wash-sale rule in India, making harvesting completely frictionless.

The project has two phases:
1. **Historical backtesting (2020-2025)**: Statistical validation of the April Effect across 5 fiscal years
2. **Live screening (current year)**: Identify beaten-down stocks for opportunistic April positioning

## Hypothesis
Indian investors and mutual funds sell losing positions in March to book capital losses before FY close (and for NAV window-dressing). This creates artificial selling pressure. Once the calendar flips to April, these stocks should mean-revert and outperform the broader market (Nifty 50 / Nifty 500).

## Key Structural Differences from US January Effect
- India has NO wash-sale rule (sell March 30, buy back April 1)
- LTCG exemption threshold (₹1.25 lakh) creates specific retail incentive structures
- Mutual fund NAV window-dressing adds institutional selling pressure in March
- FII flows often reverse in April after March rebalancing

## Data
- **Universe**: Nifty 500 constituents (or BSE 500)
- **Timeframe**: FY2020-21 through FY2024-25 (5 fiscal years)
- **Data Source**: yfinance (`.NS` suffix for NSE tickers) as primary. Fallback: Jugaad Data or NSE bhavcopy
- **Benchmark**: Nifty 50 (`^NSEI`) and Nifty 500 (`^CRSLDX`)
- **Currency**: All figures in INR, large numbers in crores/lakhs

## Analysis Pipeline
1. `fetch_nifty500_tickers.py` — Scrape/maintain list of Nifty 500 constituents
2. `fetch_prices.py` — Pull daily OHLCV for all tickers + benchmarks
3. `analysis.py` (or `.R`) — Core analysis:
   - Calculate returns Apr 1 to Feb 28 for each FY
   - Sort into deciles (Decile 1 = worst losers, Decile 10 = best winners)
   - Track performance in windows: Mar 1-15, Mar 16-31, Apr 1-15, Apr 16-30
   - Run t-tests (Decile 1 vs Decile 10) and regression (Apr return ~ prior return)
4. `screener.py` — Current year: identify stocks down >20% YTD with screening filters
5. `visualizations.py` — Charts: decile bar charts, trajectory plots, heatmaps

## Screening Criteria for Live Positioning (Phase 2)
Stocks must pass ALL filters:
- Down >20% from Apr 1 to Feb 28 of current FY
- Market cap > ₹5,000 crore (avoid illiquid microcaps)
- Average daily volume > ₹5 crore
- Not in financial distress (no negative book value, no debt restructuring)
- Exclude stocks with genuine fundamental deterioration (earnings downgrades >30%)
- Bonus: low beta to crude oil (relevant given current Iran war selloff)

## Code Standards
- Python 3.10+
- Use pandas for data manipulation, scipy/statsmodels for statistical tests
- matplotlib/seaborn for visualizations
- All monetary values displayed in lakhs/crores
- Type hints preferred
- Docstrings for all functions
- Data cached locally as parquet files to avoid re-fetching

## Output Files
- `data/` — Raw and processed price data (parquet)
- `results/` — Statistical test outputs, regression tables
- `plots/` — All visualizations (PNG)
- `screener_output/` — Current year candidate lists (CSV)
