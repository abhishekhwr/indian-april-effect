"""
analysis.py
-----------
Core analysis for the Indian Tax-Loss Harvesting April Effect study.

For each fiscal year FY2020-21 through FY2024-25:
  1. Compute each stock's return Apr 1 → Feb 28 (ranking / "prior" period)
  2. Sort into deciles  (Decile 1 = worst losers, Decile 10 = best gainers)
  3. Track performance in four sequential windows:
       W1  Mar  1-15   (early March tax-loss acceleration)
       W2  Mar 16-31   (late March / fiscal year-end dump)
       W3  Apr  1-15   (early April snap-back)
       W4  Apr 16-30   (sustained April recovery)
  4. Compute excess returns vs Nifty 50 for every window
  5. T-test: Decile 1 vs Decile 10 for each window (both per-FY and pooled)
  6. OLS regression: April_Return ~ Prior_Return (per-FY and pooled)

Outputs (results/)
------------------
  stock_level_data.csv          — one row per stock × FY (raw inputs)
  decile_returns_by_fy.csv      — aggregated by decile × FY × window
  decile_returns_pooled.csv     — aggregated pooled across FYs
  ttest_by_fy.csv               — D1 vs D10 t-test per FY × window
  ttest_pooled.csv              — D1 vs D10 t-test pooled across all FYs
  regression_by_fy.csv          — OLS coefficients per FY
  regression_pooled.csv         — OLS on pooled data
  summary_report.txt            — human-readable narrative summary

Usage
-----
    python analysis.py
    python analysis.py --min-stocks 150    # tighten data-quality filter
"""

from __future__ import annotations

import argparse
import logging
import warnings
from pathlib import Path
from datetime import date, timedelta
from typing import Optional

import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm

warnings.filterwarnings("ignore", category=FutureWarning)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent
PRICES_DIR = PROJECT_ROOT / "data" / "prices"
RESULTS_DIR = PROJECT_ROOT / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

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
# Fiscal year definitions
# ---------------------------------------------------------------------------
FISCAL_YEARS: list[dict] = [
    {"fy": "FY21", "rank_start": date(2020, 4,  1), "rank_end": date(2021, 2, 28),
     "w1_end": date(2021, 3, 15), "w2_end": date(2021, 3, 31),
     "w3_end": date(2021, 4, 15), "w4_end": date(2021, 4, 30)},
    {"fy": "FY22", "rank_start": date(2021, 4,  1), "rank_end": date(2022, 2, 28),
     "w1_end": date(2022, 3, 15), "w2_end": date(2022, 3, 31),
     "w3_end": date(2022, 4, 15), "w4_end": date(2022, 4, 30)},
    {"fy": "FY23", "rank_start": date(2022, 4,  1), "rank_end": date(2023, 2, 28),
     "w1_end": date(2023, 3, 15), "w2_end": date(2023, 3, 31),
     "w3_end": date(2023, 4, 15), "w4_end": date(2023, 4, 30)},
    {"fy": "FY24", "rank_start": date(2023, 4,  1), "rank_end": date(2024, 2, 29),  # 2024 is leap year
     "w1_end": date(2024, 3, 15), "w2_end": date(2024, 3, 31),
     "w3_end": date(2024, 4, 15), "w4_end": date(2024, 4, 30)},
    {"fy": "FY25", "rank_start": date(2024, 4,  1), "rank_end": date(2025, 2, 28),
     "w1_end": date(2025, 3, 15), "w2_end": date(2025, 3, 31),
     "w3_end": date(2025, 4, 15), "w4_end": date(2025, 4, 30)},
]

WINDOWS = ["w1_mar1_15", "w2_mar16_31", "w3_apr1_15", "w4_apr16_30"]
WINDOW_LABELS = {
    "w1_mar1_15":  "Mar  1-15",
    "w2_mar16_31": "Mar 16-31",
    "w3_apr1_15":  "Apr  1-15",
    "w4_apr16_30": "Apr 16-30",
}

# ---------------------------------------------------------------------------
# Price loading helpers
# ---------------------------------------------------------------------------

def load_close_series(parquet_path: Path) -> Optional[pd.Series]:
    """Load a single ticker's close price as a date-indexed Series."""
    try:
        df = pd.read_parquet(parquet_path)
        s = df["close"].copy()
        # Normalise index to plain date
        if hasattr(s.index, "tz") and s.index.tz is not None:
            s.index = s.index.tz_convert("Asia/Kolkata").normalize().tz_localize(None)
        s.index = pd.to_datetime(s.index).normalize()
        s = s.sort_index().dropna()
        return s
    except Exception as exc:
        log.debug("Could not load %s: %s", parquet_path.name, exc)
        return None


def close_on_or_before(series: pd.Series, d: date) -> Optional[float]:
    """Return the most recent close price on or before date d."""
    ts = pd.Timestamp(d)
    sub = series[series.index <= ts]
    if sub.empty:
        return None
    return float(sub.iloc[-1])


def close_on_or_after(series: pd.Series, d: date) -> Optional[float]:
    """Return the first close price on or after date d."""
    ts = pd.Timestamp(d)
    sub = series[series.index >= ts]
    if sub.empty:
        return None
    return float(sub.iloc[0])


# ---------------------------------------------------------------------------
# Load all price data
# ---------------------------------------------------------------------------

def load_all_prices(
    prices_dir: Path,
) -> tuple[dict[str, pd.Series], pd.Series, pd.Series]:
    """
    Load close price series for every stock parquet plus benchmarks.

    Returns
    -------
    stock_prices  : dict {symbol: close Series}
    nifty50       : Nifty 50 close Series
    nifty500      : Nifty 500 close Series
    """
    log.info("Loading price data from %s …", prices_dir)

    stock_prices: dict[str, pd.Series] = {}
    nifty50: Optional[pd.Series] = None
    nifty500: Optional[pd.Series] = None

    for p in sorted(prices_dir.glob("*.parquet")):
        name = p.stem  # e.g. RELIANCE_NS  or  IDX_NSEI

        if name == "IDX_NSEI":
            nifty50 = load_close_series(p)
            log.info("  Loaded Nifty 50 benchmark: %d rows", len(nifty50) if nifty50 is not None else 0)
            continue
        if name == "IDX_CRSLDX":
            nifty500 = load_close_series(p)
            log.info("  Loaded Nifty 500 benchmark: %d rows", len(nifty500) if nifty500 is not None else 0)
            continue

        # Strip trailing _NS suffix to get the symbol
        symbol = name.replace("_NS", "")
        s = load_close_series(p)
        if s is not None and not s.empty:
            stock_prices[symbol] = s

    log.info("Loaded %d stock price series", len(stock_prices))

    if nifty50 is None:
        raise FileNotFoundError("Nifty 50 benchmark (IDX_NSEI.parquet) not found")

    return stock_prices, nifty50, nifty500 if nifty500 is not None else nifty50


# ---------------------------------------------------------------------------
# Per-stock, per-FY return calculation
# ---------------------------------------------------------------------------

def compute_return(series: pd.Series, start_price: float, end_price: float) -> float:
    """Simple price return."""
    return end_price / start_price - 1


def compute_stock_fy_row(
    symbol: str,
    series: pd.Series,
    fy_def: dict,
    bench50: pd.Series,
    max_gap_days: int = 7,
) -> Optional[dict]:
    """
    Compute all returns for one stock in one fiscal year.

    Returns None if required prices are missing (data quality check).
    max_gap_days: maximum tolerated gap between requested and actual date.
    """
    # ------- Price anchor points -------
    rank_start_px = close_on_or_after(series, fy_def["rank_start"])
    rank_end_px   = close_on_or_before(series, fy_def["rank_end"])
    w1_end_px     = close_on_or_before(series, fy_def["w1_end"])
    w2_end_px     = close_on_or_before(series, fy_def["w2_end"])
    w3_end_px     = close_on_or_before(series, fy_def["w3_end"])
    w4_end_px     = close_on_or_before(series, fy_def["w4_end"])

    # Reject if any anchor is missing
    if any(px is None for px in [rank_start_px, rank_end_px, w1_end_px,
                                   w2_end_px, w3_end_px, w4_end_px]):
        return None

    # Check that the actual dates we got are not too far from requested
    def actual_date_on_or_after(s: pd.Series, d: date) -> Optional[pd.Timestamp]:
        ts = pd.Timestamp(d)
        sub = s[s.index >= ts]
        return sub.index[0] if not sub.empty else None

    def actual_date_on_or_before(s: pd.Series, d: date) -> Optional[pd.Timestamp]:
        ts = pd.Timestamp(d)
        sub = s[s.index <= ts]
        return sub.index[-1] if not sub.empty else None

    # Validate gaps
    rs_actual = actual_date_on_or_after(series, fy_def["rank_start"])
    re_actual = actual_date_on_or_before(series, fy_def["rank_end"])
    if rs_actual is None or re_actual is None:
        return None
    if abs((rs_actual.date() - fy_def["rank_start"]).days) > max_gap_days:
        return None
    if abs((re_actual.date() - fy_def["rank_end"]).days) > max_gap_days:
        return None

    # ------- Stock returns -------
    prior_return   = compute_return(series, rank_start_px, rank_end_px)
    w1_return      = compute_return(series, rank_end_px, w1_end_px)
    w2_return      = compute_return(series, w1_end_px,   w2_end_px)
    w3_return      = compute_return(series, w2_end_px,   w3_end_px)
    w4_return      = compute_return(series, w3_end_px,   w4_end_px)
    april_return   = compute_return(series, w2_end_px,   w4_end_px)   # Mar 31 → Apr 30

    # ------- Benchmark returns (same anchors) -------
    bm_rank_start = close_on_or_after(bench50, fy_def["rank_start"])
    bm_rank_end   = close_on_or_before(bench50, fy_def["rank_end"])
    bm_w1         = close_on_or_before(bench50, fy_def["w1_end"])
    bm_w2         = close_on_or_before(bench50, fy_def["w2_end"])
    bm_w3         = close_on_or_before(bench50, fy_def["w3_end"])
    bm_w4         = close_on_or_before(bench50, fy_def["w4_end"])

    if any(px is None for px in [bm_rank_start, bm_rank_end,
                                   bm_w1, bm_w2, bm_w3, bm_w4]):
        return None

    bm_prior   = compute_return(bench50, bm_rank_start, bm_rank_end)
    bm_w1_ret  = compute_return(bench50, bm_rank_end,   bm_w1)
    bm_w2_ret  = compute_return(bench50, bm_w1,         bm_w2)
    bm_w3_ret  = compute_return(bench50, bm_w2,         bm_w3)
    bm_w4_ret  = compute_return(bench50, bm_w3,         bm_w4)
    bm_april   = compute_return(bench50, bm_w2,         bm_w4)

    return {
        "symbol":          symbol,
        "fy":              fy_def["fy"],
        # Raw returns
        "prior_return":    prior_return,
        "w1_return":       w1_return,
        "w2_return":       w2_return,
        "w3_return":       w3_return,
        "w4_return":       w4_return,
        "april_return":    april_return,
        # Benchmark returns
        "bm_prior":        bm_prior,
        "bm_w1":           bm_w1_ret,
        "bm_w2":           bm_w2_ret,
        "bm_w3":           bm_w3_ret,
        "bm_w4":           bm_w4_ret,
        "bm_april":        bm_april,
        # Excess returns (stock minus benchmark)
        "w1_excess":       w1_return  - bm_w1_ret,
        "w2_excess":       w2_return  - bm_w2_ret,
        "w3_excess":       w3_return  - bm_w3_ret,
        "w4_excess":       w4_return  - bm_w4_ret,
        "april_excess":    april_return - bm_april,
    }


# ---------------------------------------------------------------------------
# Build the full stock-level dataset
# ---------------------------------------------------------------------------

def build_stock_data(
    stock_prices: dict[str, pd.Series],
    bench50: pd.Series,
    fys: list[dict],
) -> pd.DataFrame:
    """
    Compute returns for every stock × fiscal year combination.
    Returns a DataFrame with one row per stock per FY.
    """
    rows = []
    total = len(stock_prices) * len(fys)
    done = 0

    for fy_def in fys:
        fy_label = fy_def["fy"]
        fy_rows = []
        for symbol, series in stock_prices.items():
            row = compute_stock_fy_row(symbol, series, fy_def, bench50)
            if row is not None:
                fy_rows.append(row)
            done += 1

        log.info(
            "%s: %d/%d stocks had sufficient data (%.1f%%)",
            fy_label, len(fy_rows), len(stock_prices),
            100 * len(fy_rows) / len(stock_prices),
        )
        rows.extend(fy_rows)

    df = pd.DataFrame(rows)
    log.info("Stock-level dataset: %d rows", len(df))
    return df


# ---------------------------------------------------------------------------
# Decile assignment
# ---------------------------------------------------------------------------

def assign_deciles(df: pd.DataFrame) -> pd.DataFrame:
    """Assign decile ranks within each FY based on prior_return."""
    df = df.copy()
    df["decile"] = (
        df.groupby("fy")["prior_return"]
        .transform(lambda x: pd.qcut(x, q=10, labels=range(1, 11)))
        .astype(int)
    )
    return df


# ---------------------------------------------------------------------------
# Decile aggregation
# ---------------------------------------------------------------------------

def aggregate_by_decile(df: pd.DataFrame, groupby_cols: list[str]) -> pd.DataFrame:
    """
    Aggregate return metrics by the given groupby columns (e.g. ['fy','decile']).
    Returns mean raw return, mean excess return, and count.
    """
    agg_cols = {
        "prior_return":  ["mean", "median"],
        "w1_return":     ["mean", "median"],
        "w2_return":     ["mean", "median"],
        "w3_return":     ["mean", "median"],
        "w4_return":     ["mean", "median"],
        "april_return":  ["mean", "median"],
        "w1_excess":     ["mean", "median"],
        "w2_excess":     ["mean", "median"],
        "w3_excess":     ["mean", "median"],
        "w4_excess":     ["mean", "median"],
        "april_excess":  ["mean", "median"],
        "symbol":        "count",
    }
    agg = df.groupby(groupby_cols).agg(agg_cols)
    agg.columns = ["_".join(c).strip("_") for c in agg.columns.values]
    agg = agg.rename(columns={"symbol_count": "n_stocks"}).reset_index()
    return agg


# ---------------------------------------------------------------------------
# T-tests: Decile 1 vs Decile 10
# ---------------------------------------------------------------------------

def run_ttests(df: pd.DataFrame, groupby_fy: bool = True) -> pd.DataFrame:
    """
    Run independent t-tests comparing Decile 1 vs Decile 10 for each window.

    Parameters
    ----------
    df         : stock-level DataFrame with 'decile', 'fy', and return columns
    groupby_fy : if True, run per-FY; if False, run pooled across all FYs
    """
    windows_map = {
        "w1_mar1_15":  ("w1_excess",    "Mar  1-15"),
        "w2_mar16_31": ("w2_excess",    "Mar 16-31"),
        "w3_apr1_15":  ("w3_excess",    "Apr  1-15"),
        "w4_apr16_30": ("w4_excess",    "Apr 16-30"),
        "april_full":  ("april_excess", "Apr  1-30"),
    }

    rows = []
    iterator = df["fy"].unique() if groupby_fy else ["POOLED"]

    for fy in iterator:
        sub = df[df["fy"] == fy] if groupby_fy else df

        for win_key, (col, label) in windows_map.items():
            d1 = sub.loc[sub["decile"] == 1,  col].dropna().values
            d10 = sub.loc[sub["decile"] == 10, col].dropna().values

            if len(d1) < 5 or len(d10) < 5:
                continue

            t_stat, p_val = stats.ttest_ind(d1, d10, equal_var=False)

            rows.append({
                "fy":           fy,
                "window":       win_key,
                "window_label": label,
                "d1_mean_excess":  float(np.mean(d1)),
                "d10_mean_excess": float(np.mean(d10)),
                "d1_minus_d10":    float(np.mean(d1) - np.mean(d10)),
                "d1_n":            len(d1),
                "d10_n":           len(d10),
                "t_stat":          float(t_stat),
                "p_value":         float(p_val),
                "significant_5pct": p_val < 0.05,
                "significant_10pct": p_val < 0.10,
            })

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Regression: April_Return ~ Prior_Return
# ---------------------------------------------------------------------------

def run_regression(df: pd.DataFrame, groupby_fy: bool = True) -> pd.DataFrame:
    """
    OLS regression of April (and sub-window) excess returns on prior return.

    Model: excess_return = α + β × prior_return + ε

    A significant positive β supports the mean-reversion hypothesis:
    stocks beaten down most (most negative prior_return) rebound most in April.
    Note: a positive β here means less-beaten-down stocks do better —
    what we WANT to see for the hypothesis is a NEGATIVE β on excess returns
    (stocks with worse prior returns have HIGHER excess returns in April).
    """
    targets = {
        "april_excess":  "Apr Full (excess)",
        "w3_excess":     "Apr 1-15 (excess)",
        "w4_excess":     "Apr 16-30 (excess)",
        "april_return":  "Apr Full (raw)",
    }

    rows = []
    iterator = df["fy"].unique() if groupby_fy else ["POOLED"]

    for fy in iterator:
        sub = df[df["fy"] == fy].copy() if groupby_fy else df.copy()

        for target_col, target_label in targets.items():
            reg_df = sub[["prior_return", target_col]].dropna()
            if len(reg_df) < 30:
                continue

            X = sm.add_constant(reg_df["prior_return"].values)
            y = reg_df[target_col].values

            try:
                model = sm.OLS(y, X).fit(cov_type="HC3")  # heteroskedasticity-robust SEs
            except Exception as exc:
                log.warning("OLS failed for %s %s: %s", fy, target_col, exc)
                continue

            rows.append({
                "fy":              fy,
                "target":          target_col,
                "target_label":    target_label,
                "n":               len(reg_df),
                "alpha":           float(model.params[0]),
                "beta":            float(model.params[1]),
                "alpha_pval":      float(model.pvalues[0]),
                "beta_pval":       float(model.pvalues[1]),
                "beta_tstat":      float(model.tvalues[1]),
                "r_squared":       float(model.rsquared),
                "adj_r_squared":   float(model.rsquared_adj),
                "f_pval":          float(model.f_pvalue),
                "beta_significant_5pct":  model.pvalues[1] < 0.05,
                "beta_significant_10pct": model.pvalues[1] < 0.10,
                "hypothesis_supported":   (model.params[1] < 0) and (model.pvalues[1] < 0.10),
                # negative beta = mean reversion (losers outperform in April)
            })

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Summary report
# ---------------------------------------------------------------------------

def format_pct(x: float) -> str:
    return f"{x * 100:+.2f}%"


def format_pval(p: float) -> str:
    if p < 0.01:
        return "p<0.01 ***"
    if p < 0.05:
        return "p<0.05 **"
    if p < 0.10:
        return "p<0.10 *"
    return f"p={p:.3f}"


def write_summary_report(
    stock_df: pd.DataFrame,
    decile_by_fy: pd.DataFrame,
    decile_pooled: pd.DataFrame,
    ttest_by_fy: pd.DataFrame,
    ttest_pooled: pd.DataFrame,
    reg_by_fy: pd.DataFrame,
    reg_pooled: pd.DataFrame,
    out_path: Path,
) -> None:
    """Write a human-readable summary report."""
    lines: list[str] = []
    W = 80

    def sep(char: str = "=") -> None:
        lines.append(char * W)

    def h1(title: str) -> None:
        sep()
        lines.append(f"  {title}")
        sep()

    def h2(title: str) -> None:
        lines.append("")
        sep("-")
        lines.append(f"  {title}")
        sep("-")

    h1("INDIAN TAX-LOSS HARVESTING — APRIL EFFECT ANALYSIS")
    lines.append(f"  Generated: {date.today().isoformat()}")
    lines.append(f"  Universe:  Nifty 500 constituents (NSE, .NS tickers)")
    lines.append(f"  Period:    FY2020-21 through FY2024-25 (5 fiscal years)")
    lines.append(f"  Benchmark: Nifty 50 (^NSEI)")

    # --- Data coverage ---
    h2("DATA COVERAGE")
    coverage = stock_df.groupby("fy")["symbol"].count()
    lines.append(f"  {'FY':<8} {'Stocks':>8}")
    lines.append(f"  {'-'*16}")
    for fy, n in coverage.items():
        lines.append(f"  {fy:<8} {n:>8,d}")
    lines.append(f"  {'TOTAL':<8} {coverage.sum():>8,d}")

    # --- Decile returns (pooled) ---
    h2("POOLED DECILE RETURNS (Excess vs Nifty 50) — ALL FYs")
    cols_show = ["w1_excess_mean", "w2_excess_mean", "w3_excess_mean",
                 "w4_excess_mean", "april_excess_mean", "n_stocks"]
    pool = decile_pooled[["decile"] + [c for c in cols_show if c in decile_pooled.columns]].copy()
    header = f"  {'Decile':>6}  {'Mar1-15':>9}  {'Mar16-31':>9}  {'Apr1-15':>9}  {'Apr16-30':>9}  {'Apr Full':>9}  {'N':>6}"
    lines.append(header)
    lines.append("  " + "-" * (len(header) - 2))
    for _, row in pool.iterrows():
        w1 = format_pct(row.get("w1_excess_mean", 0))
        w2 = format_pct(row.get("w2_excess_mean", 0))
        w3 = format_pct(row.get("w3_excess_mean", 0))
        w4 = format_pct(row.get("w4_excess_mean", 0))
        ap = format_pct(row.get("april_excess_mean", 0))
        n  = int(row.get("n_stocks", 0))
        lines.append(f"  {int(row['decile']):>6}  {w1:>9}  {w2:>9}  {w3:>9}  {w4:>9}  {ap:>9}  {n:>6,d}")

    # --- Benchmark returns for reference ---
    h2("BENCHMARK RETURNS (Nifty 50) — POOLED")
    bm_cols = ["bm_w1", "bm_w2", "bm_w3", "bm_w4", "bm_april"]
    bm_vals = stock_df.groupby("fy")[bm_cols].first().reset_index()
    lines.append(f"  {'FY':<6}  {'Mar1-15':>9}  {'Mar16-31':>9}  {'Apr1-15':>9}  {'Apr16-30':>9}  {'Apr Full':>9}")
    lines.append("  " + "-" * 58)
    for _, row in bm_vals.iterrows():
        lines.append(
            f"  {row['fy']:<6}  "
            f"{format_pct(row['bm_w1']):>9}  "
            f"{format_pct(row['bm_w2']):>9}  "
            f"{format_pct(row['bm_w3']):>9}  "
            f"{format_pct(row['bm_w4']):>9}  "
            f"{format_pct(row['bm_april']):>9}"
        )

    # --- T-test results (pooled) ---
    h2("T-TEST: DECILE 1 vs DECILE 10 — POOLED EXCESS RETURNS")
    lines.append(
        f"  H0: Mean excess return of Decile 1 == Decile 10\n"
        f"  A negative D1−D10 value means D1 UNDERPERFORMS D10.\n"
        f"  A positive D1−D10 value means D1 OUTPERFORMS D10 (mean-reversion).\n"
    )
    lines.append(
        f"  {'Window':<14}  {'D1 Mean':>9}  {'D10 Mean':>9}  "
        f"{'D1-D10':>9}  {'t-stat':>7}  {'Sig':>12}"
    )
    lines.append("  " + "-" * 70)
    for _, row in ttest_pooled.iterrows():
        lines.append(
            f"  {row['window_label']:<14}  "
            f"{format_pct(row['d1_mean_excess']):>9}  "
            f"{format_pct(row['d10_mean_excess']):>9}  "
            f"{format_pct(row['d1_minus_d10']):>9}  "
            f"{row['t_stat']:>7.3f}  "
            f"{format_pval(row['p_value']):>12}"
        )

    # --- T-test by FY ---
    h2("T-TEST: DECILE 1 vs DECILE 10 — BY FISCAL YEAR (April windows only)")
    for win in ["w3_apr1_15", "w4_apr16_30", "april_full"]:
        sub = ttest_by_fy[ttest_by_fy["window"] == win]
        if sub.empty:
            continue
        lines.append(f"\n  Window: {sub.iloc[0]['window_label']}")
        lines.append(f"  {'FY':<6}  {'D1 Mean':>9}  {'D10 Mean':>9}  {'D1-D10':>9}  {'t-stat':>7}  {'Sig':>12}")
        lines.append("  " + "-" * 62)
        for _, row in sub.iterrows():
            lines.append(
                f"  {row['fy']:<6}  "
                f"{format_pct(row['d1_mean_excess']):>9}  "
                f"{format_pct(row['d10_mean_excess']):>9}  "
                f"{format_pct(row['d1_minus_d10']):>9}  "
                f"{row['t_stat']:>7.3f}  "
                f"{format_pval(row['p_value']):>12}"
            )

    # --- Regression results ---
    h2("REGRESSION: April Excess Return ~ Prior Return (Apr 1 – Feb 28)")
    lines.append(
        "  Model: April_Excess = α + β × Prior_Return + ε  (HC3 robust SEs)\n"
        "  Hypothesis: β < 0 (beaten-down stocks recover MORE in April)\n"
    )
    # Pooled regression
    h2_pool = reg_pooled[reg_pooled["target"] == "april_excess"]
    if not h2_pool.empty:
        r = h2_pool.iloc[0]
        lines.append(f"  POOLED (all FYs combined, N={int(r['n'])})")
        lines.append(f"    α (intercept) = {r['alpha']:+.4f}  ({format_pval(r['alpha_pval'])})")
        lines.append(f"    β (prior ret)  = {r['beta']:+.4f}  ({format_pval(r['beta_pval'])})  t={r['beta_tstat']:.3f}")
        lines.append(f"    R² = {r['r_squared']:.4f}  |  Adj-R² = {r['adj_r_squared']:.4f}")
        hyp = "SUPPORTED" if r["hypothesis_supported"] else "NOT supported"
        lines.append(f"    Mean-reversion hypothesis: {hyp}")

    # Per-FY
    lines.append(f"\n  Per-FY results (target: April Excess Return):")
    lines.append(f"  {'FY':<6}  {'N':>5}  {'alpha':>8}  {'beta':>8}  {'beta_p':>12}  {'R²':>6}  {'H0'}  ")
    lines.append("  " + "-" * 68)
    by_fy_april = reg_by_fy[reg_by_fy["target"] == "april_excess"]
    for _, r in by_fy_april.iterrows():
        hyp = "SUPPORT" if r["hypothesis_supported"] else "      -"
        lines.append(
            f"  {r['fy']:<6}  {int(r['n']):>5}  "
            f"{r['alpha']:>+8.4f}  {r['beta']:>+8.4f}  "
            f"{format_pval(r['beta_pval']):>12}  "
            f"{r['r_squared']:>6.4f}  {hyp}"
        )

    # --- Interpretation ---
    h2("INTERPRETATION")
    # Count how many pooled windows show positive D1-D10 excess
    if not ttest_pooled.empty:
        april_wins = ttest_pooled[ttest_pooled["window"].isin(["w3_apr1_15", "w4_apr16_30", "april_full"])]
        positive = (april_wins["d1_minus_d10"] > 0).sum()
        sig_positive = ((april_wins["d1_minus_d10"] > 0) & (april_wins["p_value"] < 0.10)).sum()
        lines.append(
            f"  April windows showing D1 outperformance: {positive}/{len(april_wins)}\n"
            f"  Of which statistically significant (p<10%): {sig_positive}/{len(april_wins)}"
        )
    if not reg_pooled.empty:
        r = reg_pooled[reg_pooled["target"] == "april_excess"]
        if not r.empty:
            r = r.iloc[0]
            lines.append(
                f"\n  Pooled regression β = {r['beta']:+.4f} "
                f"({'negative → mean-reversion' if r['beta'] < 0 else 'positive → momentum'}), "
                f"{format_pval(r['beta_pval'])}"
            )

    sep()
    lines.append("  END OF REPORT")
    sep()

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("Summary report written to %s", out_path)


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run_analysis(
    min_stocks: int = 100,
    selected_fys: Optional[list[str]] = None,
) -> None:
    """
    Run the full analysis pipeline.

    Parameters
    ----------
    min_stocks  : Minimum number of stocks per FY decile bucket to keep
    selected_fys: Restrict to these FY labels (e.g. ['FY22','FY23'])
    """
    # ---- Load prices ----
    stock_prices, bench50, bench500 = load_all_prices(PRICES_DIR)

    fys = FISCAL_YEARS
    if selected_fys:
        fys = [f for f in fys if f["fy"] in selected_fys]
        log.info("Restricted to FYs: %s", [f["fy"] for f in fys])

    # ---- Build stock-level dataset ----
    df = build_stock_data(stock_prices, bench50, fys)

    if df.empty:
        log.error("No data produced — check that price files exist and cover the required dates.")
        return

    # ---- Assign deciles ----
    df = assign_deciles(df)
    log.info("Decile counts:\n%s", df.groupby(["fy", "decile"]).size().to_string())

    # ---- Save stock-level data ----
    out_stock = RESULTS_DIR / "stock_level_data.csv"
    # Convert returns to percentages for readability in CSV
    ret_cols = [c for c in df.columns if "return" in c or "excess" in c or c.startswith("bm_")]
    df_pct = df.copy()
    for col in ret_cols:
        df_pct[col] = (df_pct[col] * 100).round(4)
    df_pct.to_csv(out_stock, index=False)
    log.info("Saved stock-level data: %s (%d rows)", out_stock, len(df_pct))

    # ---- Aggregate by decile ----
    decile_by_fy = aggregate_by_decile(df, ["fy", "decile"])
    decile_pooled = aggregate_by_decile(df, ["decile"])

    # Convert to pct for output
    def to_pct_df(d: pd.DataFrame) -> pd.DataFrame:
        d = d.copy()
        for col in d.columns:
            if any(kw in col for kw in ["return", "excess"]):
                d[col] = (d[col] * 100).round(4)
        return d

    decile_by_fy_pct = to_pct_df(decile_by_fy)
    decile_pooled_pct = to_pct_df(decile_pooled)

    decile_by_fy_pct.to_csv(RESULTS_DIR / "decile_returns_by_fy.csv", index=False)
    decile_pooled_pct.to_csv(RESULTS_DIR / "decile_returns_pooled.csv", index=False)
    log.info("Saved decile aggregations")

    # ---- T-tests ----
    ttest_by_fy = run_ttests(df, groupby_fy=True)
    ttest_pooled = run_ttests(df, groupby_fy=False)

    def pct_ttest(d: pd.DataFrame) -> pd.DataFrame:
        d = d.copy()
        for col in ["d1_mean_excess", "d10_mean_excess", "d1_minus_d10"]:
            if col in d.columns:
                d[col] = (d[col] * 100).round(4)
        return d

    pct_ttest(ttest_by_fy).to_csv(RESULTS_DIR / "ttest_by_fy.csv", index=False)
    pct_ttest(ttest_pooled).to_csv(RESULTS_DIR / "ttest_pooled.csv", index=False)
    log.info("Saved t-test results")

    # ---- Regressions ----
    reg_by_fy = run_regression(df, groupby_fy=True)
    reg_pooled = run_regression(df, groupby_fy=False)

    reg_by_fy.to_csv(RESULTS_DIR / "regression_by_fy.csv", index=False)
    reg_pooled.to_csv(RESULTS_DIR / "regression_pooled.csv", index=False)
    log.info("Saved regression results")

    # ---- Summary report ----
    write_summary_report(
        df, decile_by_fy, decile_pooled,
        ttest_by_fy, ttest_pooled,
        reg_by_fy, reg_pooled,
        out_path=RESULTS_DIR / "summary_report.txt",
    )

    # Print key findings to console
    print("\n" + "=" * 70)
    print("ANALYSIS COMPLETE — KEY RESULTS")
    print("=" * 70)
    print(f"\nOutputs written to: {RESULTS_DIR}/")
    print("\nFiles produced:")
    for f in sorted(RESULTS_DIR.glob("*.csv")):
        print(f"  {f.name}")
    for f in sorted(RESULTS_DIR.glob("*.txt")):
        print(f"  {f.name}")

    # Quick preview: pooled t-test (use pct-converted version for display)
    ttest_pooled_pct = pct_ttest(ttest_pooled)
    if not ttest_pooled_pct.empty:
        print("\nPooled T-Test Summary (Decile 1 vs Decile 10 — Excess Returns):")
        april_rows = ttest_pooled_pct[ttest_pooled_pct["window"].isin(
            ["w1_mar1_15", "w2_mar16_31", "w3_apr1_15", "w4_apr16_30", "april_full"]
        )]
        for _, row in april_rows.iterrows():
            sig = "**" if row["p_value"] < 0.05 else ("*" if row["p_value"] < 0.10 else "")
            print(
                f"  {row['window_label']}:  D1={row['d1_mean_excess']:+.2f}%  "
                f"D10={row['d10_mean_excess']:+.2f}%  "
                f"diff={row['d1_minus_d10']:+.2f}%  "
                f"t={row['t_stat']:.2f}  {format_pval(row['p_value'])} {sig}"
            )

    if not reg_pooled.empty:
        print("\nPooled Regression: April Excess Return ~ Prior Return:")
        r = reg_pooled[reg_pooled["target"] == "april_excess"]
        if not r.empty:
            r = r.iloc[0]
            print(f"  β = {r['beta']:+.4f} (per unit)  {format_pval(r['beta_pval'])}  R²={r['r_squared']:.4f}  N={int(r['n'])}")
            hyp = "SUPPORTED" if r["hypothesis_supported"] else "NOT supported"
            print(f"  Mean-reversion hypothesis: {hyp}")

    print("=" * 70)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indian Tax-Loss Harvesting — April Effect Analysis"
    )
    parser.add_argument(
        "--fy",
        nargs="+",
        choices=["FY21", "FY22", "FY23", "FY24", "FY25"],
        metavar="FY",
        help="Restrict analysis to specific fiscal years (e.g. --fy FY22 FY23)",
    )
    parser.add_argument(
        "--min-stocks",
        type=int,
        default=100,
        metavar="N",
        help="Minimum stock count per decile-FY bucket (default 100)",
    )
    args = parser.parse_args()

    run_analysis(
        min_stocks=args.min_stocks,
        selected_fys=args.fy,
    )


if __name__ == "__main__":
    main()
