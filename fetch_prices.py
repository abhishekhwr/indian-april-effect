"""
fetch_prices.py
---------------
Pulls 5 years of daily OHLCV data for all Nifty 500 constituents plus
benchmark indices (Nifty 50, Nifty 500) via yfinance.

Caching strategy
----------------
Each ticker is stored as an individual parquet file under data/prices/.
On re-runs only missing or stale files are re-fetched, so partial fetches
resume cleanly.

A master parquet (data/prices_all.parquet) with all tickers merged is
written at the end for convenient downstream loading.

Usage
-----
    python fetch_prices.py                  # incremental — skip already cached
    python fetch_prices.py --force          # re-fetch everything
    python fetch_prices.py --tickers TCS INFY RELIANCE  # specific tickers only
    python fetch_prices.py --workers 8      # parallel downloads (default 5)
"""

from __future__ import annotations

import argparse
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import yfinance as yf

import fetch_nifty500_tickers as tickers_module

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
PRICES_DIR = DATA_DIR / "prices"
PRICES_DIR.mkdir(parents=True, exist_ok=True)

MASTER_PARQUET = DATA_DIR / "prices_all.parquet"
FAILED_LOG = DATA_DIR / "fetch_failures.csv"

# Five full fiscal years: FY2020-21 → FY2024-25
# Grab a little extra on each end for rolling-window calculations
FETCH_START = "2020-01-01"
FETCH_END = date.today().isoformat()

# Benchmark indices
BENCHMARKS: dict[str, str] = {
    "NIFTY50": "^NSEI",
    "NIFTY500": "^CRSLDX",
}

# yfinance rate-limit guard
REQUEST_DELAY_SEC = 0.25      # between individual ticker fetches in a thread
RETRY_ATTEMPTS = 3
RETRY_BACKOFF_SEC = 5         # doubles on each retry

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# suppress yfinance internal noise
logging.getLogger("yfinance").setLevel(logging.WARNING)
logging.getLogger("peewee").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------
class FetchResult(NamedTuple):
    ticker: str          # yf ticker string (e.g. "RELIANCE.NS")
    symbol: str          # NSE symbol (e.g. "RELIANCE")
    success: bool
    rows: int
    error: str | None


# ---------------------------------------------------------------------------
# Per-ticker cache helpers
# ---------------------------------------------------------------------------
def ticker_parquet_path(yf_ticker: str) -> Path:
    safe = yf_ticker.replace(".", "_").replace("^", "IDX_").replace("%", "PCT")
    return PRICES_DIR / f"{safe}.parquet"


def is_ticker_cached(yf_ticker: str, force: bool) -> bool:
    if force:
        return False
    p = ticker_parquet_path(yf_ticker)
    if not p.exists():
        return False
    # Consider fresh if written in the last 24 h
    age = time.time() - p.stat().st_mtime
    return age < 86_400  # 24 hours


# ---------------------------------------------------------------------------
# Single-ticker fetch with retry
# ---------------------------------------------------------------------------
def fetch_single(yf_ticker: str, symbol: str) -> FetchResult:
    """
    Download OHLCV data for one ticker from Yahoo Finance.

    Retries up to RETRY_ATTEMPTS times with exponential back-off.
    Returns a FetchResult indicating success or failure.
    """
    time.sleep(REQUEST_DELAY_SEC)

    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            tkr = yf.Ticker(yf_ticker)
            df = tkr.history(
                start=FETCH_START,
                end=FETCH_END,
                interval="1d",
                auto_adjust=True,   # adjust for splits & dividends
                actions=False,
            )

            if df.empty:
                raise ValueError("Empty DataFrame returned — ticker may be delisted or misnamed")

            # Normalise index to IST calendar date (tz-aware in yfinance ≥1.0)
            idx = pd.to_datetime(df.index)
            if idx.tz is not None:
                # Convert to IST, strip time-of-day → clean calendar dates
                idx = idx.tz_convert("Asia/Kolkata").normalize().tz_localize(None)
            df.index = idx
            df.index.name = "date"

            # Keep standard OHLCV columns only
            ohlcv_cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
            df = df[ohlcv_cols].copy()
            df.columns = df.columns.str.lower()
            df["symbol"] = symbol
            df["yf_ticker"] = yf_ticker

            out = ticker_parquet_path(yf_ticker)
            df.to_parquet(out)
            return FetchResult(yf_ticker, symbol, True, len(df), None)

        except Exception as exc:  # noqa: BLE001
            err_msg = str(exc)
            if attempt < RETRY_ATTEMPTS:
                wait = RETRY_BACKOFF_SEC * (2 ** (attempt - 1))
                log.debug("  %s  attempt %d/%d failed (%s) — retrying in %ds",
                          yf_ticker, attempt, RETRY_ATTEMPTS, err_msg[:60], wait)
                time.sleep(wait)
            else:
                return FetchResult(yf_ticker, symbol, False, 0, err_msg)

    # Should not reach here
    return FetchResult(yf_ticker, symbol, False, 0, "Unknown error")


# ---------------------------------------------------------------------------
# Batch fetch with thread pool
# ---------------------------------------------------------------------------
def fetch_all(
    ticker_df: pd.DataFrame,
    force: bool = False,
    max_workers: int = 5,
) -> tuple[list[FetchResult], list[FetchResult]]:
    """
    Fetch prices for all tickers in ticker_df concurrently.

    Parameters
    ----------
    ticker_df  : DataFrame with at least 'yf_ticker' and 'symbol' columns
    force      : Skip cache check and re-download everything
    max_workers: Thread pool size (keep ≤8 to stay within yfinance rate limits)

    Returns
    -------
    (successes, failures) — lists of FetchResult
    """
    jobs: list[tuple[str, str]] = []
    skipped = 0

    for _, row in ticker_df.iterrows():
        yf_ticker = str(row["yf_ticker"])
        symbol = str(row["symbol"])
        if is_ticker_cached(yf_ticker, force):
            skipped += 1
        else:
            jobs.append((yf_ticker, symbol))

    log.info(
        "Tickers total=%d  cached/skipped=%d  to_fetch=%d",
        len(ticker_df), skipped, len(jobs),
    )

    successes: list[FetchResult] = []
    failures: list[FetchResult] = []

    if not jobs:
        log.info("Nothing new to fetch — all tickers cached.")
        return successes, failures

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(fetch_single, yf_ticker, symbol): (yf_ticker, symbol)
            for yf_ticker, symbol in jobs
        }

        done = 0
        total = len(jobs)
        for future in as_completed(future_map):
            result = future.result()
            done += 1
            if result.success:
                successes.append(result)
                if done % 50 == 0 or done == total:
                    log.info(
                        "Progress: %d/%d fetched  (ok=%d  fail=%d)",
                        done, total, len(successes), len(failures),
                    )
            else:
                failures.append(result)
                log.warning("FAIL  %-20s  %s", result.ticker, (result.error or "")[:80])

    return successes, failures


# ---------------------------------------------------------------------------
# Build master parquet
# ---------------------------------------------------------------------------
def build_master(ticker_df: pd.DataFrame) -> pd.DataFrame:
    """
    Read all individual ticker parquet files and concatenate into one
    master DataFrame.  Saves to data/prices_all.parquet.
    """
    log.info("Building master parquet from individual files …")
    frames: list[pd.DataFrame] = []

    for _, row in ticker_df.iterrows():
        p = ticker_parquet_path(str(row["yf_ticker"]))
        if p.exists():
            try:
                frames.append(pd.read_parquet(p))
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not read %s: %s", p.name, exc)

    if not frames:
        log.warning("No price files found — master parquet not written")
        return pd.DataFrame()

    master = pd.concat(frames, axis=0)
    master = master.sort_values(["symbol", "date"]).reset_index()
    master.to_parquet(MASTER_PARQUET, index=False)
    log.info(
        "Master parquet: %d rows × %d cols → %s",
        len(master), master.shape[1], MASTER_PARQUET,
    )
    return master


# ---------------------------------------------------------------------------
# Failure log
# ---------------------------------------------------------------------------
def save_failures(failures: list[FetchResult]) -> None:
    if not failures:
        return
    df = pd.DataFrame(failures, columns=FetchResult._fields)
    df.to_csv(FAILED_LOG, index=False)
    log.warning(
        "%d tickers failed — see %s for details",
        len(failures), FAILED_LOG,
    )


# ---------------------------------------------------------------------------
# Summary report
# ---------------------------------------------------------------------------
def print_summary(
    ticker_df: pd.DataFrame,
    successes: list[FetchResult],
    failures: list[FetchResult],
) -> None:
    total = len(ticker_df)
    ok = len(successes)
    fail = len(failures)
    cached = total - ok - fail

    print("\n" + "=" * 60)
    print("FETCH SUMMARY")
    print("=" * 60)
    print(f"  Total tickers  : {total}")
    print(f"  Freshly fetched: {ok}")
    print(f"  Already cached : {cached}")
    print(f"  Failed         : {fail}")
    if ok:
        avg_rows = sum(r.rows for r in successes) / ok
        print(f"  Avg rows/ticker: {avg_rows:,.0f}")
    if fail:
        print(f"\n  Failed tickers ({min(fail, 10)} shown):")
        for r in failures[:10]:
            print(f"    {r.ticker:<25} {(r.error or '')[:55]}")
        if fail > 10:
            print(f"    … and {fail - 10} more (see {FAILED_LOG})")
    print("=" * 60)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def fetch(
    symbols: list[str] | None = None,
    force: bool = False,
    max_workers: int = 5,
    skip_master: bool = False,
) -> pd.DataFrame:
    """
    Fetch prices for Nifty 500 + benchmarks.

    Parameters
    ----------
    symbols    : Restrict to these NSE symbols (None = all Nifty 500)
    force      : Re-download even if cached
    max_workers: Parallel threads for yfinance calls
    skip_master: If True, skip writing the combined master parquet

    Returns
    -------
    master DataFrame (or empty if skip_master=True)
    """
    # --- Load ticker list ---------------------------------------------------
    ticker_df = tickers_module.fetch()

    if symbols:
        symbols_upper = [s.upper() for s in symbols]
        ticker_df = ticker_df[ticker_df["symbol"].isin(symbols_upper)].reset_index(drop=True)
        log.info("Filtered to %d specified tickers", len(ticker_df))

    # --- Add benchmarks to the fetch list -----------------------------------
    benchmark_rows = pd.DataFrame([
        {"symbol": sym, "yf_ticker": yf_code, "company_name": f"Index: {sym}",
         "industry": "Index", "series": "IDX", "isin": "", "fetched_date": ""}
        for sym, yf_code in BENCHMARKS.items()
    ])
    all_df = pd.concat([ticker_df, benchmark_rows], ignore_index=True)

    log.info(
        "Fetching prices: %d stocks + %d benchmarks | %s → %s",
        len(ticker_df), len(BENCHMARKS), FETCH_START, FETCH_END,
    )

    # --- Fetch ---------------------------------------------------------------
    successes, failures = fetch_all(all_df, force=force, max_workers=max_workers)
    save_failures(failures)
    print_summary(all_df, successes, failures)

    # --- Build master --------------------------------------------------------
    if skip_master:
        return pd.DataFrame()
    return build_master(all_df)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Nifty 500 daily prices via yfinance")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch all tickers even if cached within 24 h",
    )
    parser.add_argument(
        "--tickers",
        nargs="+",
        metavar="SYMBOL",
        help="Fetch only these NSE symbols (e.g. TCS INFY RELIANCE)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=5,
        metavar="N",
        help="Number of parallel download threads (default 5, max ~8)",
    )
    parser.add_argument(
        "--no-master",
        action="store_true",
        help="Skip writing the combined master parquet (faster for quick checks)",
    )
    args = parser.parse_args()

    master = fetch(
        symbols=args.tickers,
        force=args.force,
        max_workers=min(args.workers, 8),
        skip_master=args.no_master,
    )

    if not master.empty:
        print(f"\nMaster parquet ready: {len(master):,} rows, "
              f"{master['symbol'].nunique()} unique tickers")
        print(f"Date range: {master['date'].min()} → {master['date'].max()}")


if __name__ == "__main__":
    main()
