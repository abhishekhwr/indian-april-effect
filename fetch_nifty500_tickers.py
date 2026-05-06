"""
fetch_nifty500_tickers.py
--------------------------
Fetches the current Nifty 500 constituent list and saves it locally.

Primary source : niftyindices.com direct CSV download
Fallback source: NSE India API (requires session/cookie handshake)

Output
------
data/nifty500_tickers.csv   — human-readable, reloaded by other scripts
data/nifty500_tickers.parquet — typed parquet for downstream use

Usage
-----
    python fetch_nifty500_tickers.py           # fetch & cache
    python fetch_nifty500_tickers.py --force   # re-fetch even if cached today
"""

from __future__ import annotations

import argparse
import io
import logging
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import requests

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

TICKERS_CSV = DATA_DIR / "nifty500_tickers.csv"
TICKERS_PARQUET = DATA_DIR / "nifty500_tickers.parquet"

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PRIMARY_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
NSE_API_URL = "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%20500"
NSE_HOME_URL = "https://www.nseindia.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

NSE_API_HEADERS = {
    **HEADERS,
    "Accept": "application/json",
    "Referer": "https://www.nseindia.com/",
}

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Cache check
# ---------------------------------------------------------------------------
def is_cached_today() -> bool:
    """Return True if both output files exist and were written today."""
    if not TICKERS_CSV.exists() or not TICKERS_PARQUET.exists():
        return False
    mtime = datetime.fromtimestamp(TICKERS_CSV.stat().st_mtime).date()
    return mtime == date.today()


# ---------------------------------------------------------------------------
# Primary: niftyindices.com CSV
# ---------------------------------------------------------------------------
def fetch_from_niftyindices() -> pd.DataFrame | None:
    """
    Download the official Nifty 500 constituent CSV from niftyindices.com.

    Returns a DataFrame with columns:
        symbol          — NSE symbol (e.g. RELIANCE)
        company_name    — Full company name
        series          — Exchange series (EQ, BE, …)
        isin            — ISIN code
        yf_ticker       — Yahoo Finance ticker (symbol + '.NS')
    """
    log.info("Trying primary source: niftyindices.com CSV …")
    try:
        resp = requests.get(PRIMARY_URL, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.text))
        log.info("  Downloaded %d rows from niftyindices.com", len(df))
        return _normalise_niftyindices(df)
    except Exception as exc:  # noqa: BLE001
        log.warning("  niftyindices.com failed: %s", exc)
        return None


def _normalise_niftyindices(raw: pd.DataFrame) -> pd.DataFrame:
    """Standardise column names from the niftyindices CSV format."""
    # Typical columns: Company Name, Industry, Symbol, Series, ISIN Code
    raw.columns = [c.strip().lower().replace(" ", "_") for c in raw.columns]

    col_map: dict[str, str] = {}
    for col in raw.columns:
        if "symbol" in col:
            col_map[col] = "symbol"
        elif "company" in col or "name" in col:
            col_map[col] = "company_name"
        elif "series" in col:
            col_map[col] = "series"
        elif "isin" in col:
            col_map[col] = "isin"
        elif "industry" in col or "sector" in col:
            col_map[col] = "industry"

    df = raw.rename(columns=col_map)
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df["yf_ticker"] = df["symbol"] + ".NS"
    df["fetched_date"] = date.today().isoformat()

    keep = [c for c in ["symbol", "company_name", "industry", "series", "isin", "yf_ticker", "fetched_date"] if c in df.columns]
    return df[keep].dropna(subset=["symbol"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Fallback: NSE API
# ---------------------------------------------------------------------------
def fetch_from_nse_api() -> pd.DataFrame | None:
    """
    Use the NSE India JSON API as a fallback.
    Requires a cookie handshake (visit homepage first).
    """
    log.info("Trying fallback: NSE India API …")
    session = requests.Session()
    session.headers.update(NSE_API_HEADERS)
    try:
        # Warm up — NSE requires an initial page visit to set cookies
        log.info("  Warming up NSE session …")
        session.get(NSE_HOME_URL, timeout=15)
        time.sleep(2)

        resp = session.get(NSE_API_URL, timeout=30)
        resp.raise_for_status()
        payload = resp.json()

        # Payload shape: {"data": [{"symbol": "...", "companyName": "...", ...}]}
        records = payload.get("data", [])
        if not records:
            log.warning("  NSE API returned empty data list")
            return None

        df = pd.DataFrame(records)
        log.info("  Downloaded %d records from NSE API", len(df))
        return _normalise_nse_api(df)

    except Exception as exc:  # noqa: BLE001
        log.warning("  NSE API failed: %s", exc)
        return None


def _normalise_nse_api(raw: pd.DataFrame) -> pd.DataFrame:
    """Standardise column names from the NSE API JSON format."""
    col_map = {
        "symbol": "symbol",
        "companyName": "company_name",
        "industry": "industry",
        "series": "series",
        "isin": "isin",
    }
    df = raw.rename(columns={k: v for k, v in col_map.items() if k in raw.columns})
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    df["yf_ticker"] = df["symbol"] + ".NS"
    df["fetched_date"] = date.today().isoformat()

    keep = [c for c in ["symbol", "company_name", "industry", "series", "isin", "yf_ticker", "fetched_date"] if c in df.columns]
    return df[keep].dropna(subset=["symbol"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Known ticker overrides
# ---------------------------------------------------------------------------
# A small number of NSE symbols don't map cleanly to Yahoo Finance.
# Add entries here as you discover failures during price fetching.
TICKER_OVERRIDES: dict[str, str] = {
    # NSE symbol  → correct yfinance ticker
    "M&M": "M%26M.NS",          # ampersand breaks URL parsers
    "L&TFH": "L%26TFH.NS",
    # Add more as needed
}


def apply_overrides(df: pd.DataFrame) -> pd.DataFrame:
    """Replace known bad yf_ticker values with correct ones."""
    for nse_sym, correct_yf in TICKER_OVERRIDES.items():
        mask = df["symbol"] == nse_sym
        if mask.any():
            df.loc[mask, "yf_ticker"] = correct_yf
            log.info("  Applied override: %s → %s", nse_sym, correct_yf)
    return df


# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------
def save(df: pd.DataFrame) -> None:
    df.to_csv(TICKERS_CSV, index=False)
    df.to_parquet(TICKERS_PARQUET, index=False)
    log.info("Saved %d tickers → %s", len(df), TICKERS_CSV)
    log.info("Saved %d tickers → %s", len(df), TICKERS_PARQUET)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def load_cached() -> pd.DataFrame:
    """Load tickers from local parquet cache (no network call)."""
    if not TICKERS_PARQUET.exists():
        raise FileNotFoundError(
            f"No cached ticker file at {TICKERS_PARQUET}. "
            "Run fetch_nifty500_tickers.py first."
        )
    return pd.read_parquet(TICKERS_PARQUET)


def fetch(force: bool = False) -> pd.DataFrame:
    """
    Fetch (or load from cache) the Nifty 500 constituent list.

    Parameters
    ----------
    force:
        If True, re-fetch even if a fresh cache exists for today.

    Returns
    -------
    DataFrame with columns: symbol, company_name, industry, series, isin,
    yf_ticker, fetched_date
    """
    if not force and is_cached_today():
        log.info("Cache is current (today). Loading from disk …")
        return load_cached()

    df = fetch_from_niftyindices()
    if df is None:
        df = fetch_from_nse_api()
    if df is None:
        if TICKERS_PARQUET.exists():
            log.warning(
                "Both live sources failed — falling back to cached ticker file (%s)",
                TICKERS_PARQUET,
            )
            return pd.read_parquet(TICKERS_PARQUET)
        elif TICKERS_CSV.exists():
            log.warning(
                "Both live sources failed — falling back to cached ticker CSV (%s)",
                TICKERS_CSV,
            )
            return pd.read_csv(TICKERS_CSV)
        raise RuntimeError(
            "Both niftyindices.com and NSE API failed, and no local cache exists. "
            "Check your internet connection or try again later."
        )

    df = apply_overrides(df)
    save(df)
    return df


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Nifty 500 constituent tickers")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch even if cached today",
    )
    args = parser.parse_args()

    df = fetch(force=args.force)

    print(f"\nNifty 500 — {len(df)} constituents (fetched {df['fetched_date'].iloc[0]})")
    print(df[["symbol", "company_name", "yf_ticker"]].head(10).to_string(index=False))
    if len(df) > 10:
        print(f"  … and {len(df) - 10} more")


if __name__ == "__main__":
    main()
