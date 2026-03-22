"""
screener.py
-----------
FY26 Tax-Loss Harvesting Screener: identify beaten-down Nifty 500 stocks
that are Decile 1 / Decile 2 based on their Apr 1 2025 → today return, and
pass liquidity / fundamental health / crude-oil-beta filters.

Context from historical analysis
---------------------------------
- The loser snap-back is strongest in the Apr 1-15 window.
- The effect is regime-dependent (works after high-dispersion / correction years;
  FY26 resembles those regimes).
- Pooled regression showed momentum, not mean-reversion, at the index level —
  so we are being *selective* (D1+D2 only), not blanket-buying all losers.
- India has no wash-sale rule, so FY-end harvesting is frictionless.

Screening pipeline
------------------
1. Load cached price parquet files (data/prices/).
2. Compute FY26 return: close Apr 1 2025 → close today (Mar 22 2026).
3. Rank into deciles; retain Decile 1 + Decile 2 (~100 stocks).
4. Filter by:
     a) Market cap > ₹5 000 cr  (yfinance .info)
     b) 90-day avg daily traded value > ₹5 cr  (close × volume from price data)
     c) No negative book value  (yfinance .info — proxy for financial distress)
5. Compute crude-oil beta (60-day rolling OLS vs Brent crude BZ=F).
6. Rank survivors by composite score:
     primary  : FY26 return (most negative first)
     secondary: crude_beta (lower = less oil-exposed, better)
7. Output → screener_output/fy26_candidates_<date>.csv

Usage
-----
    python screener.py                   # uses cached prices, fetches fundamentals
    python screener.py --refresh-prices  # re-fetch price data before screening
    python screener.py --top N           # show only top N candidates (default 50)
"""

from __future__ import annotations

import argparse
import logging
import time
import warnings
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore", category=FutureWarning)

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
PRICES_DIR = DATA_DIR / "prices"
OUTPUT_DIR = PROJECT_ROOT / "screener_output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# FY26 ranking window
RANK_START = date(2025, 4, 1)
RANK_END = date.today()          # Mar 22 2026 as of writing; live on re-run

# Filters
MIN_MARKET_CAP_CR = 5_000        # ₹ crore
MIN_AVG_DAILY_VALUE_CR = 5       # ₹ crore
VOLUME_LOOKBACK_DAYS = 90        # for avg daily traded value

# Crude-oil beta
CRUDE_TICKER = "BZ=F"            # Brent crude on Yahoo Finance
BETA_WINDOW = 60                 # trading days for rolling beta
BETA_MIN_OBS = 40                # minimum valid observations

# Info fetch throttle
INFO_DELAY_SEC = 0.3

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)
logging.getLogger("yfinance").setLevel(logging.WARNING)
logging.getLogger("peewee").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Price loading
# ---------------------------------------------------------------------------
def ticker_parquet_path(yf_ticker: str) -> Path:
    """Return the path to an individual ticker's cached parquet file."""
    safe = yf_ticker.replace(".", "_").replace("^", "IDX_").replace("%", "PCT")
    return PRICES_DIR / f"{safe}.parquet"


def load_ticker_prices(yf_ticker: str) -> pd.DataFrame:
    """Load a single ticker's price data from cache. Returns empty DF if missing."""
    p = ticker_parquet_path(yf_ticker)
    if not p.exists():
        return pd.DataFrame()
    try:
        df = pd.read_parquet(p)
        df.index = pd.to_datetime(df.index)
        return df
    except Exception as exc:
        log.warning("Could not read %s: %s", p.name, exc)
        return pd.DataFrame()


# ---------------------------------------------------------------------------
# FY26 return calculation
# ---------------------------------------------------------------------------
def compute_fy26_return(df: pd.DataFrame) -> Optional[float]:
    """
    Compute the price return from the first available close on/after Apr 1 2025
    to the last available close on/before today.

    Returns None if insufficient data.
    """
    if df.empty or "close" not in df.columns:
        return None

    df = df.sort_index()
    mask = (df.index >= pd.Timestamp(RANK_START)) & (df.index <= pd.Timestamp(RANK_END))
    window = df.loc[mask]

    if len(window) < 5:   # need at least a week of data
        return None

    price_start = window["close"].iloc[0]
    price_end = window["close"].iloc[-1]

    if price_start <= 0:
        return None

    return (price_end / price_start) - 1.0


# ---------------------------------------------------------------------------
# Average daily traded value filter
# ---------------------------------------------------------------------------
def avg_daily_value_cr(df: pd.DataFrame) -> Optional[float]:
    """
    Return the 90-day average daily traded value in ₹ crore (close × volume / 1e7).

    1 crore = 1e7.
    """
    if df.empty or "close" not in df.columns or "volume" not in df.columns:
        return None

    df = df.sort_index()
    cutoff = pd.Timestamp(RANK_END) - pd.Timedelta(days=VOLUME_LOOKBACK_DAYS + 14)
    recent = df.loc[df.index >= cutoff].tail(VOLUME_LOOKBACK_DAYS)

    if len(recent) < 20:
        return None

    daily_value = recent["close"] * recent["volume"]
    return daily_value.mean() / 1e7   # convert to crore


# ---------------------------------------------------------------------------
# Build universe with returns
# ---------------------------------------------------------------------------
def build_universe(ticker_df: pd.DataFrame) -> pd.DataFrame:
    """
    Load prices for all Nifty 500 constituents, compute FY26 return,
    and calculate avg daily traded value.

    Returns a DataFrame with columns:
        symbol, yf_ticker, company_name, industry, fy26_return, avg_daily_value_cr
    """
    records = []
    total = len(ticker_df)

    log.info("Loading prices and computing FY26 returns for %d tickers …", total)

    for i, (_, row) in enumerate(ticker_df.iterrows(), 1):
        yf_ticker = str(row["yf_ticker"])
        symbol = str(row["symbol"])

        df = load_ticker_prices(yf_ticker)
        fy26_ret = compute_fy26_return(df)
        adv = avg_daily_value_cr(df)

        records.append({
            "symbol": symbol,
            "yf_ticker": yf_ticker,
            "company_name": row.get("company_name", ""),
            "industry": row.get("industry", ""),
            "fy26_return": fy26_ret,
            "avg_daily_value_cr": adv,
        })

        if i % 100 == 0:
            log.info("  Processed %d / %d tickers", i, total)

    universe = pd.DataFrame(records)
    universe = universe.dropna(subset=["fy26_return"])
    log.info("Universe with valid FY26 returns: %d stocks", len(universe))
    return universe


# ---------------------------------------------------------------------------
# Decile assignment
# ---------------------------------------------------------------------------
def assign_deciles(universe: pd.DataFrame) -> pd.DataFrame:
    """
    Assign decile ranks based on FY26 return.
    Decile 1 = worst losers (most negative return).
    Decile 10 = best winners.
    """
    universe = universe.copy()
    universe["decile"] = pd.qcut(
        universe["fy26_return"],
        q=10,
        labels=list(range(1, 11)),
        duplicates="drop",
    ).astype(int)
    return universe


# ---------------------------------------------------------------------------
# Fundamental quality check via yfinance
# ---------------------------------------------------------------------------
def fetch_fundamentals(candidates: pd.DataFrame) -> pd.DataFrame:
    """
    For each candidate stock, fetch market cap and book value from yfinance.

    Adds columns:
        market_cap_cr       — market capitalisation in ₹ crore
        book_value_ps       — book value per share (₹)
        negative_book_value — True if book value is negative (distress flag)
    """
    market_caps = []
    book_values = []
    negative_bvs = []

    log.info("Fetching fundamentals for %d D1+D2 candidates …", len(candidates))

    for i, (_, row) in enumerate(candidates.iterrows(), 1):
        yf_ticker = row["yf_ticker"]
        mc_cr = None
        bvps = None
        neg_bv = False

        try:
            time.sleep(INFO_DELAY_SEC)
            info = yf.Ticker(yf_ticker).info

            # Market cap: yfinance returns in local currency (INR for .NS)
            mc = info.get("marketCap")
            if mc and mc > 0:
                mc_cr = mc / 1e7   # convert ₹ → ₹ crore

            # Book value per share
            bvps = info.get("bookValue")
            if bvps is not None:
                neg_bv = bvps < 0

        except Exception as exc:
            log.debug("Info fetch failed for %s: %s", yf_ticker, exc)

        market_caps.append(mc_cr)
        book_values.append(bvps)
        negative_bvs.append(neg_bv)

        if i % 20 == 0:
            log.info("  Fundamentals: %d / %d done", i, len(candidates))

    candidates = candidates.copy()
    candidates["market_cap_cr"] = market_caps
    candidates["book_value_ps"] = book_values
    candidates["negative_book_value"] = negative_bvs

    return candidates


# ---------------------------------------------------------------------------
# Apply liquidity & quality filters
# ---------------------------------------------------------------------------
def apply_filters(candidates: pd.DataFrame) -> pd.DataFrame:
    """
    Apply:
      1. Market cap > MIN_MARKET_CAP_CR (₹5 000 cr)
      2. 90-day avg daily traded value > MIN_AVG_DAILY_VALUE_CR (₹5 cr)
      3. No negative book value (financial distress proxy)

    Logs how many stocks are dropped at each stage.
    """
    n0 = len(candidates)

    # Filter: market cap
    cap_mask = (
        candidates["market_cap_cr"].notna() &
        (candidates["market_cap_cr"] >= MIN_MARKET_CAP_CR)
    )
    candidates = candidates[cap_mask].copy()
    log.info(
        "After market cap ≥ ₹%d cr : %d / %d remain",
        MIN_MARKET_CAP_CR, len(candidates), n0,
    )

    # Filter: avg daily traded value
    vol_mask = (
        candidates["avg_daily_value_cr"].notna() &
        (candidates["avg_daily_value_cr"] >= MIN_AVG_DAILY_VALUE_CR)
    )
    candidates = candidates[vol_mask].copy()
    log.info(
        "After avg daily value ≥ ₹%d cr : %d remain",
        MIN_AVG_DAILY_VALUE_CR, len(candidates),
    )

    # Filter: no negative book value
    dist_mask = ~candidates["negative_book_value"].fillna(False)
    candidates = candidates[dist_mask].copy()
    log.info(
        "After excluding negative book value: %d remain",
        len(candidates),
    )

    return candidates


# ---------------------------------------------------------------------------
# Crude-oil beta
# ---------------------------------------------------------------------------
def fetch_crude_prices(start: date, end: date) -> pd.Series:
    """
    Download Brent crude daily close prices from yfinance.
    Returns a Series indexed by date.
    """
    log.info("Fetching Brent crude prices (%s → %s) …", start, end)
    try:
        crude_df = yf.download(
            CRUDE_TICKER,
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            interval="1d",
            auto_adjust=True,
            progress=False,
        )
        if crude_df.empty:
            log.warning("Brent crude data empty — beta will be NaN for all stocks")
            return pd.Series(dtype=float)

        idx = pd.to_datetime(crude_df.index)
        if idx.tz is not None:
            idx = idx.tz_convert("Asia/Kolkata").normalize().tz_localize(None)
        crude_df.index = idx

        close_col = "Close" if "Close" in crude_df.columns else crude_df.columns[0]
        return crude_df[close_col].squeeze().sort_index()

    except Exception as exc:
        log.warning("Could not fetch crude prices: %s", exc)
        return pd.Series(dtype=float)


def compute_crude_beta(
    stock_prices: pd.DataFrame,
    crude_returns: pd.Series,
) -> Optional[float]:
    """
    Compute the stock's beta to Brent crude over the last BETA_WINDOW trading days.

    Beta = Cov(stock_ret, crude_ret) / Var(crude_ret)

    Returns None if insufficient overlapping observations.
    """
    if stock_prices.empty or crude_returns.empty or "close" not in stock_prices.columns:
        return None

    stock_ret = stock_prices["close"].sort_index().pct_change().dropna()

    # Align on common dates, take last BETA_WINDOW observations
    combined = pd.DataFrame({"stock": stock_ret, "crude": crude_returns}).dropna()
    combined = combined.tail(BETA_WINDOW)

    if len(combined) < BETA_MIN_OBS:
        return None

    cov = combined["stock"].cov(combined["crude"])
    var = combined["crude"].var()

    if var == 0:
        return None

    return cov / var


# ---------------------------------------------------------------------------
# Composite ranking score
# ---------------------------------------------------------------------------
def compute_ranking_score(df: pd.DataFrame) -> pd.DataFrame:
    """
    Rank candidates for April bounce positioning.

    Score logic (lower = better candidate):
      - Percentile rank on FY26 return (0 = lowest / most beaten = best)
      - Percentile rank on crude_beta (0 = least oil-exposed = safer)
    Composite score = 0.7 × return_rank + 0.3 × crude_rank
    """
    df = df.copy()

    # Return rank: lowest return → rank 0 (best)
    df["return_pct_rank"] = df["fy26_return"].rank(pct=True, ascending=True)

    # Crude beta rank: lower beta → rank 0 (preferred)
    # Fill NaN beta with median before ranking (neutral assumption)
    median_beta = df["crude_beta"].median()
    df["crude_beta_filled"] = df["crude_beta"].fillna(median_beta)
    df["crude_pct_rank"] = df["crude_beta_filled"].rank(pct=True, ascending=True)

    df["composite_score"] = (
        0.7 * df["return_pct_rank"] + 0.3 * df["crude_pct_rank"]
    )

    # Final rank: 1 = best candidate
    df["rank"] = df["composite_score"].rank(method="min", ascending=True).astype(int)
    df = df.sort_values("rank")

    return df


# ---------------------------------------------------------------------------
# Main screening function
# ---------------------------------------------------------------------------
def run_screener(top_n: int = 50, refresh_prices: bool = False) -> pd.DataFrame:
    """
    Full screening pipeline for FY26 April bounce candidates.

    Parameters
    ----------
    top_n          : Return only the top N candidates in output
    refresh_prices : Re-fetch price data before screening

    Returns
    -------
    DataFrame of ranked candidates with all screening columns.
    """
    # ---- Optionally refresh prices ----------------------------------------
    if refresh_prices:
        import fetch_prices as fp
        log.info("Refreshing price data …")
        fp.fetch()

    # ---- Load ticker universe -----------------------------------------------
    tickers_path = DATA_DIR / "nifty500_tickers.parquet"
    if not tickers_path.exists():
        tickers_path = DATA_DIR / "nifty500_tickers.csv"
        if not tickers_path.exists():
            raise FileNotFoundError(
                "Nifty 500 ticker list not found. "
                "Run: python fetch_nifty500_tickers.py"
            )
        ticker_df = pd.read_csv(tickers_path)
    else:
        ticker_df = pd.read_parquet(tickers_path)

    log.info(
        "Universe: %d tickers | Ranking period: %s → %s",
        len(ticker_df), RANK_START, RANK_END,
    )

    # ---- Build returns -------------------------------------------------------
    universe = build_universe(ticker_df)

    # Descriptive stats
    ret_stats = universe["fy26_return"].describe()
    log.info(
        "FY26 return stats — median: %.1f%%  min: %.1f%%  max: %.1f%%",
        ret_stats["50%"] * 100,
        ret_stats["min"] * 100,
        ret_stats["max"] * 100,
    )

    # ---- Assign deciles -------------------------------------------------------
    universe = assign_deciles(universe)
    decile_counts = universe["decile"].value_counts().sort_index()
    log.info("Decile counts:\n%s", decile_counts.to_string())

    # ---- Keep D1 + D2 --------------------------------------------------------
    candidates = universe[universe["decile"].isin([1, 2])].copy()
    log.info("D1+D2 candidates before filters: %d", len(candidates))

    # ---- Fetch fundamentals & apply filters ----------------------------------
    candidates = fetch_fundamentals(candidates)
    candidates = apply_filters(candidates)

    if candidates.empty:
        log.warning("No candidates survived the filters. Loosening market-cap filter?")
        return pd.DataFrame()

    # ---- Crude oil beta -------------------------------------------------------
    # Fetch crude prices for the beta window (last BETA_WINDOW trading days ≈ 90 calendar days)
    beta_start = RANK_END - timedelta(days=int(BETA_WINDOW * 1.6))
    crude_closes = fetch_crude_prices(beta_start, RANK_END)
    crude_returns = crude_closes.pct_change().dropna()

    log.info("Computing crude-oil beta for %d candidates …", len(candidates))
    crude_betas = []
    for _, row in candidates.iterrows():
        df_stock = load_ticker_prices(row["yf_ticker"])
        beta = compute_crude_beta(df_stock, crude_returns)
        crude_betas.append(beta)

    candidates["crude_beta"] = crude_betas

    beta_available = candidates["crude_beta"].notna().sum()
    log.info(
        "Crude beta computed for %d / %d candidates (rest set to NaN)",
        beta_available, len(candidates),
    )

    # ---- Composite ranking ---------------------------------------------------
    candidates = compute_ranking_score(candidates)

    # ---- Trim to top N -------------------------------------------------------
    output = candidates.head(top_n).copy()

    # ---- Format for output ---------------------------------------------------
    display_cols = [
        "rank",
        "symbol",
        "company_name",
        "industry",
        "decile",
        "fy26_return_pct",
        "market_cap_cr",
        "avg_daily_value_cr",
        "crude_beta",
        "book_value_ps",
        "composite_score",
        "yf_ticker",
    ]

    output["fy26_return_pct"] = (output["fy26_return"] * 100).round(2)
    output["market_cap_cr"] = output["market_cap_cr"].round(0)
    output["avg_daily_value_cr"] = output["avg_daily_value_cr"].round(2)
    output["crude_beta"] = output["crude_beta"].round(3)
    output["composite_score"] = output["composite_score"].round(4)

    output = output[[c for c in display_cols if c in output.columns]]

    return output


# ---------------------------------------------------------------------------
# Save & print results
# ---------------------------------------------------------------------------
def save_results(output: pd.DataFrame) -> Path:
    """Save results to screener_output/ and return the file path."""
    fname = OUTPUT_DIR / f"fy26_candidates_{RANK_END.isoformat()}.csv"
    output.to_csv(fname, index=False)
    log.info("Results saved → %s", fname)
    return fname


def print_results(output: pd.DataFrame, top_n: int = 30) -> None:
    """Print a formatted summary table to stdout."""
    print("\n" + "=" * 90)
    print(f"  FY26 APRIL BOUNCE CANDIDATES  |  Ranking period: {RANK_START} → {RANK_END}")
    print(f"  D1+D2 Nifty 500 losers passing: mkt cap ≥ ₹{MIN_MARKET_CAP_CR:,}cr, "
          f"vol ≥ ₹{MIN_AVG_DAILY_VALUE_CR}cr, no distress")
    print("=" * 90)

    show = output.head(top_n)

    header = (
        f"{'Rk':>3}  {'Symbol':<16} {'Industry':<26} "
        f"{'FY26 Ret%':>9}  {'Decile':>6}  {'MktCap(cr)':>11}  "
        f"{'AvgVol(cr)':>10}  {'CrudeBeta':>9}"
    )
    print(header)
    print("-" * 90)

    for _, row in show.iterrows():
        crude_b = f"{row['crude_beta']:.3f}" if pd.notna(row.get("crude_beta")) else "  N/A "
        industry = str(row.get("industry", ""))[:25]
        print(
            f"{row['rank']:>3}  {row['symbol']:<16} {industry:<26} "
            f"{row['fy26_return_pct']:>9.1f}  {int(row['decile']):>6}  "
            f"{row['market_cap_cr']:>11,.0f}  "
            f"{row['avg_daily_value_cr']:>10.1f}  "
            f"{crude_b:>9}"
        )

    print("=" * 90)
    print(f"\n  Total candidates shown: {len(show)}  |  Full list in screener_output/")
    print(
        "\n  ⚡ Context: loser snap-back strongest in Apr 1-15 window. "
        "Low crude beta = lower Iran-war-selloff re-risk.\n"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Screen Nifty 500 for FY26 April bounce candidates (D1+D2 tax-loss harvesting)"
    )
    parser.add_argument(
        "--refresh-prices",
        action="store_true",
        help="Re-fetch price data before screening (runs fetch_prices.py)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=50,
        metavar="N",
        help="Number of candidates to include in output (default 50)",
    )
    parser.add_argument(
        "--print",
        type=int,
        default=30,
        metavar="N",
        dest="print_n",
        help="Number of top candidates to print to terminal (default 30)",
    )
    args = parser.parse_args()

    output = run_screener(top_n=args.top, refresh_prices=args.refresh_prices)

    if output.empty:
        print("No candidates found after filtering. Check price data freshness.")
        return

    print_results(output, top_n=args.print_n)
    save_results(output)


if __name__ == "__main__":
    main()
