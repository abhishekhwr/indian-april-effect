"""
backtest.py
-----------
Evaluates how FY26 screener candidates actually performed in April 2026.

Inputs
------
  screener_output/fy26_candidates_2026-03-22.csv  — ranked candidate list
  data/prices_all.parquet                          — daily OHLCV for all tickers

Methodology
-----------
Returns are calculated close-to-close:
  entry  = close on the last trading day before April 1 (i.e. March 31 or prior)
  h1_exit = close on the last trading day on or before April 15
  h2_exit = close on April 30 (last trading day of April)

  Apr 1-15  return = h1_exit / entry - 1
  Apr 16-30 return = h2_exit / h1_exit - 1
  Full April return = h2_exit / entry - 1

Benchmark: Nifty 50 (^NSEI / symbol NIFTY50) — same windows.

Groups reported
---------------
  • Individual screener candidates (stock-level CSV)
  • Screener portfolio (equal-weight mean of all candidates)
  • Decile 1 portfolio  (worst prior-year losers, Nifty 500 universe)
  • Decile 2 portfolio
  • Decile 10 portfolio (best prior-year winners)

Deciles are assigned on FY26 prior return = Apr 1 2025 → Feb 28 2026.

Outputs
-------
  results/fy26_backtest.csv         — stock-level backtest data
  results/fy26_backtest_report.txt  — narrative summary
"""

from __future__ import annotations

import textwrap
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent
SCREENER_CSV = PROJECT_ROOT / "screener_output" / "fy26_candidates_2026-03-22.csv"
PRICES_PARQUET = PROJECT_ROOT / "data" / "prices_all.parquet"
RESULTS_DIR = PROJECT_ROOT / "results"
RESULTS_DIR.mkdir(exist_ok=True)

BACKTEST_CSV = RESULTS_DIR / "fy26_backtest.csv"
REPORT_TXT = RESULTS_DIR / "fy26_backtest_report.txt"

# ---------------------------------------------------------------------------
# FY26 windows
# ---------------------------------------------------------------------------
FY26_PRIOR_START = "2025-04-01"   # start of prior-performance measurement
FY26_PRIOR_END   = "2026-02-28"   # end   of prior-performance measurement
APRIL_START      = "2026-04-01"
APRIL_MID        = "2026-04-15"   # last trading day on or before this date
APRIL_END        = "2026-04-30"

BENCHMARK_SYMBOL = "NIFTY50"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def last_trading_close(prices: pd.DataFrame, symbol: str, on_or_before: str) -> float | None:
    """Return the closing price of `symbol` on the last trading day ≤ on_or_before."""
    cutoff = pd.Timestamp(on_or_before)
    sub = prices[(prices["symbol"] == symbol) & (prices["date"] <= cutoff)]
    if sub.empty:
        return None
    return float(sub.sort_values("date").iloc[-1]["close"])


def first_trading_close(prices: pd.DataFrame, symbol: str, on_or_after: str) -> float | None:
    """Return the closing price of `symbol` on the first trading day ≥ on_or_after."""
    cutoff = pd.Timestamp(on_or_after)
    sub = prices[(prices["symbol"] == symbol) & (prices["date"] >= cutoff)]
    if sub.empty:
        return None
    return float(sub.sort_values("date").iloc[0]["close"])


def compute_stock_april_returns(prices: pd.DataFrame, symbol: str) -> dict | None:
    """
    Compute April 2026 return windows for a single symbol.

    Returns a dict with keys: entry, h1_exit, h2_exit,
    ret_h1, ret_h2, ret_full (all in %).
    Returns None if price data is insufficient.
    """
    entry   = last_trading_close(prices, symbol, "2026-03-31")
    h1_exit = last_trading_close(prices, symbol, APRIL_MID)
    h2_exit = last_trading_close(prices, symbol, APRIL_END)

    if entry is None or h1_exit is None or h2_exit is None or entry == 0:
        return None

    return {
        "entry_close": round(entry, 2),
        "h1_exit_close": round(h1_exit, 2),
        "h2_exit_close": round(h2_exit, 2),
        "ret_apr1_15":  round((h1_exit / entry - 1) * 100, 4),
        "ret_apr16_30": round((h2_exit / h1_exit - 1) * 100, 4),
        "ret_full_apr": round((h2_exit / entry - 1) * 100, 4),
    }


def portfolio_stats(returns: list[float]) -> dict:
    """Mean, median, hit-rate, and t-stat for a list of % returns."""
    if not returns:
        return {"mean": np.nan, "median": np.nan, "hit_rate": np.nan,
                "t_stat": np.nan, "p_value": np.nan, "n": 0}
    arr = np.array(returns, dtype=float)
    n = len(arr)
    mean = float(np.mean(arr))
    median = float(np.median(arr))
    hit_rate = float(np.mean(arr > 0) * 100)
    if n > 1 and np.std(arr) > 0:
        t_stat, p_value = stats.ttest_1samp(arr, 0)
    else:
        t_stat, p_value = np.nan, np.nan
    return {
        "mean": round(mean, 4),
        "median": round(median, 4),
        "hit_rate_pct": round(hit_rate, 1),
        "t_stat": round(float(t_stat), 3) if not np.isnan(t_stat) else np.nan,
        "p_value": round(float(p_value), 4) if not np.isnan(p_value) else np.nan,
        "n": n,
    }


def assign_fy26_deciles(prices: pd.DataFrame) -> pd.DataFrame:
    """
    Compute FY26 prior-period returns (Apr 1 2025 → Feb 28 2026) for every
    symbol in the universe and assign deciles (1 = worst, 10 = best).

    Returns a DataFrame with columns: symbol, prior_return_pct, decile.
    """
    sub = prices[
        (prices["date"] >= FY26_PRIOR_START) &
        (prices["date"] <= FY26_PRIOR_END)
    ].copy()

    # Use the earliest and latest available close within the window
    entry_prices = (
        sub.sort_values("date")
           .groupby("symbol")["close"]
           .first()
           .rename("entry")
    )
    exit_prices = (
        sub.sort_values("date")
           .groupby("symbol")["close"]
           .last()
           .rename("exit")
    )
    merged = pd.concat([entry_prices, exit_prices], axis=1).dropna()
    merged = merged[merged["entry"] > 0]
    merged["prior_return_pct"] = (merged["exit"] / merged["entry"] - 1) * 100

    # Drop benchmark indices before decile assignment
    non_index = merged[~merged.index.str.startswith("NIFTY")]
    non_index = non_index[~non_index.index.isin(["NIFTY50", "NIFTY500"])]

    # qcut into 10 deciles — label 1=worst, 10=best
    non_index = non_index.copy()
    non_index["decile"] = pd.qcut(
        non_index["prior_return_pct"],
        q=10,
        labels=range(1, 11),
        duplicates="drop",
    ).astype(int)

    return non_index[["prior_return_pct", "decile"]].reset_index().rename(
        columns={"index": "symbol"}
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run_backtest() -> None:
    # -----------------------------------------------------------------------
    # Load data
    # -----------------------------------------------------------------------
    print("Loading price data …")
    prices = pd.read_parquet(PRICES_PARQUET)
    prices["date"] = pd.to_datetime(prices["date"])

    print("Loading screener candidates …")
    candidates = pd.read_csv(SCREENER_CSV)

    # -----------------------------------------------------------------------
    # Benchmark returns
    # -----------------------------------------------------------------------
    print("Computing benchmark (Nifty 50) returns …")
    bm = compute_stock_april_returns(prices, BENCHMARK_SYMBOL)
    if bm is None:
        raise RuntimeError("Could not compute benchmark returns — check NIFTY50 data")
    bm_h1  = bm["ret_apr1_15"]
    bm_h2  = bm["ret_apr16_30"]
    bm_full = bm["ret_full_apr"]
    print(f"  Nifty 50: Apr 1-15 = {bm_h1:+.2f}%  Apr 16-30 = {bm_h2:+.2f}%  "
          f"Full Apr = {bm_full:+.2f}%")

    # -----------------------------------------------------------------------
    # Stock-level returns for screener candidates
    # -----------------------------------------------------------------------
    print(f"\nComputing returns for {len(candidates)} screener candidates …")
    rows: list[dict] = []

    for _, cand in candidates.iterrows():
        symbol = str(cand["symbol"])
        result = compute_stock_april_returns(prices, symbol)
        if result is None:
            print(f"  WARNING: insufficient price data for {symbol} — skipping")
            continue

        row = {
            "symbol":           symbol,
            "company_name":     cand.get("company_name", ""),
            "industry":         cand.get("industry", ""),
            "screener_decile":  int(cand["decile"]),
            "prior_return_pct": round(float(cand["fy26_return_pct"]), 2),
            "market_cap_cr":    cand.get("market_cap_cr", np.nan),
            "composite_score":  cand.get("composite_score", np.nan),
            **result,
            "excess_apr1_15":  round(result["ret_apr1_15"]  - bm_h1,  4),
            "excess_apr16_30": round(result["ret_apr16_30"] - bm_h2,  4),
            "excess_full_apr": round(result["ret_full_apr"] - bm_full, 4),
        }
        rows.append(row)

    stock_df = pd.DataFrame(rows)

    # -----------------------------------------------------------------------
    # Assign FY26 deciles to the full Nifty 500 universe
    # -----------------------------------------------------------------------
    print("\nAssigning FY26 deciles to full Nifty 500 universe …")
    universe_deciles = assign_fy26_deciles(prices)
    print(f"  Universe: {len(universe_deciles)} stocks, decile distribution:")
    print("  ", universe_deciles["decile"].value_counts().sort_index().to_dict())

    # Compute April returns for every universe stock
    print("  Computing April returns for full universe …")
    universe_rows: list[dict] = []
    for _, row in universe_deciles.iterrows():
        symbol = str(row["symbol"])
        result = compute_stock_april_returns(prices, symbol)
        if result is None:
            continue
        universe_rows.append({
            "symbol": symbol,
            "decile": int(row["decile"]),
            "prior_return_pct": round(float(row["prior_return_pct"]), 4),
            **result,
            "excess_apr1_15":  round(result["ret_apr1_15"]  - bm_h1,  4),
            "excess_apr16_30": round(result["ret_apr16_30"] - bm_h2,  4),
            "excess_full_apr": round(result["ret_full_apr"] - bm_full, 4),
        })
    universe_df = pd.DataFrame(universe_rows)

    # -----------------------------------------------------------------------
    # Save stock-level CSV
    # -----------------------------------------------------------------------
    stock_df_sorted = stock_df.sort_values(
        ["screener_decile", "prior_return_pct"]
    ).reset_index(drop=True)
    stock_df_sorted.to_csv(BACKTEST_CSV, index=False)
    print(f"\nStock-level results saved → {BACKTEST_CSV}")

    # -----------------------------------------------------------------------
    # Build group-level summary
    # -----------------------------------------------------------------------
    def group_stats(df: pd.DataFrame, label: str, n_prior: int | None = None) -> dict:
        """Summarise a group across all three windows."""
        d = {"group": label, "n": len(df)}
        if n_prior is not None:
            d["n_prior"] = n_prior
        for col, window in [
            ("ret_apr1_15",  "Apr 1-15"),
            ("ret_apr16_30", "Apr 16-30"),
            ("ret_full_apr", "Full April"),
            ("excess_apr1_15",  "Excess Apr 1-15"),
            ("excess_apr16_30", "Excess Apr 16-30"),
            ("excess_full_apr", "Excess Full Apr"),
        ]:
            s = portfolio_stats(df[col].dropna().tolist())
            prefix = window.replace(" ", "_").replace("-", "_")
            d[f"{prefix}_mean"]     = s["mean"]
            d[f"{prefix}_median"]   = s["median"]
            d[f"{prefix}_hit_rate"] = s["hit_rate_pct"]
            d[f"{prefix}_t_stat"]   = s["t_stat"]
            d[f"{prefix}_p_value"]  = s["p_value"]
        return d

    screener_all_stats = group_stats(
        stock_df, "Screener Candidates (all)",
        n_prior=len(candidates)
    )
    screener_d1 = stock_df[stock_df["screener_decile"] == 1]
    screener_d1_stats = group_stats(screener_d1, "Screener D1 (worst losers)")
    screener_d2 = stock_df[stock_df["screener_decile"] == 2]
    screener_d2_stats = group_stats(screener_d2, "Screener D2")

    universe_d1 = universe_df[universe_df["decile"] == 1]
    universe_d1_stats = group_stats(universe_d1, "Universe Decile 1")
    universe_d2 = universe_df[universe_df["decile"] == 2]
    universe_d2_stats = group_stats(universe_d2, "Universe Decile 2")
    universe_d10 = universe_df[universe_df["decile"] == 10]
    universe_d10_stats = group_stats(universe_d10, "Universe Decile 10")
    universe_all_stats = group_stats(universe_df, "Full Universe")

    bm_stats = {
        "group": "Nifty 50 Benchmark",
        "n": 1,
        "Apr_1_15_mean":   bm_h1,
        "Apr_16_30_mean":  bm_h2,
        "Full_April_mean": bm_full,
    }

    # -----------------------------------------------------------------------
    # Write narrative report
    # -----------------------------------------------------------------------
    def fmt(val: float, width: int = 7) -> str:
        if np.isnan(val):
            return " " * width + "N/A"
        return f"{val:+{width}.2f}%"

    def fmt_pval(val: float) -> str:
        if np.isnan(val):
            return "N/A"
        if val < 0.001:
            return "<0.001"
        return f"{val:.3f}"

    def section_bar(title: str) -> str:
        return f"\n{'='*70}\n{title}\n{'='*70}"

    def group_block(stats: dict) -> str:
        n = stats.get("n", "?")
        lines = [
            f"  N = {n}",
            f"  {'Window':<18}  {'Mean':>8}  {'Median':>8}  {'Hit%':>6}  {'t-stat':>7}  {'p-val':>7}",
            f"  {'-'*60}",
        ]
        windows = [
            ("Apr 1-15",   "Apr_1_15"),
            ("Apr 16-30",  "Apr_16_30"),
            ("Full April", "Full_April"),
        ]
        for label, key in windows:
            mean   = stats.get(f"{key}_mean",     np.nan)
            median = stats.get(f"{key}_median",   np.nan)
            hit    = stats.get(f"{key}_hit_rate", np.nan)
            tstat  = stats.get(f"{key}_t_stat",   np.nan)
            pval   = stats.get(f"{key}_p_value",  np.nan)
            hit_s  = f"{hit:.1f}%" if not np.isnan(hit) else " N/A"
            tstat_s = f"{tstat:+.2f}" if not np.isnan(tstat) else "  N/A"
            lines.append(
                f"  {label:<18}  {fmt(mean, 7)}  {fmt(median, 7)}  "
                f"{hit_s:>6}  {tstat_s:>7}  {fmt_pval(pval):>7}"
            )
        # Excess returns
        lines.append(f"\n  {'vs Nifty 50 (excess)':}")
        for label, key in [
            ("Apr 1-15",   "Excess_Apr_1_15"),
            ("Apr 16-30",  "Excess_Apr_16_30"),
            ("Full April", "Excess_Full_Apr"),
        ]:
            mean   = stats.get(f"{key}_mean",   np.nan)
            median = stats.get(f"{key}_median", np.nan)
            hit    = stats.get(f"{key}_hit_rate", np.nan)
            hit_s  = f"{hit:.1f}%" if not np.isnan(hit) else " N/A"
            lines.append(f"    {label:<16}  excess mean {fmt(mean, 7)}  median {fmt(median, 7)}  hit {hit_s}")
        return "\n".join(lines)

    # Build top/bottom performers table
    if not stock_df_sorted.empty:
        top5 = stock_df_sorted.nlargest(5, "ret_full_apr")[
            ["symbol", "company_name", "prior_return_pct", "ret_full_apr", "excess_full_apr"]
        ]
        bot5 = stock_df_sorted.nsmallest(5, "ret_full_apr")[
            ["symbol", "company_name", "prior_return_pct", "ret_full_apr", "excess_full_apr"]
        ]

        def table_row(r: pd.Series) -> str:
            return (
                f"  {r['symbol']:<12}  prior {r['prior_return_pct']:+6.1f}%  "
                f"Apr {r['ret_full_apr']:+7.2f}%  excess {r['excess_full_apr']:+7.2f}%  "
                f"{str(r['company_name'])[:30]}"
            )

    report_lines = [
        "FY26 APRIL EFFECT BACKTEST — SCREENER CANDIDATES vs UNIVERSE",
        f"Generated: {date.today().isoformat()}",
        f"Price data through: {prices['date'].max().date()}",
        "=" * 70,
        "",
        "METHODOLOGY",
        "-" * 40,
        textwrap.fill(
            "Returns are close-to-close. Entry = last close before April 1 "
            "(Mar 31 or prior trading day). H1 exit = last close on or before "
            "Apr 15. H2 exit = last close of April (Apr 30). "
            "Benchmark = Nifty 50 (^NSEI).",
            width=70,
        ),
        "",
        "BENCHMARK (Nifty 50)",
        "-" * 40,
        f"  Apr 1-15  : {bm_h1:+.2f}%",
        f"  Apr 16-30 : {bm_h2:+.2f}%",
        f"  Full April: {bm_full:+.2f}%",
    ]

    report_lines += [
        section_bar("SCREENER CANDIDATES — ALL (equal-weight portfolio)"),
        group_block(screener_all_stats),
        section_bar("SCREENER D1 — WORST LOSERS (screener decile 1)"),
        group_block(screener_d1_stats),
    ]

    if len(screener_d2) > 0:
        report_lines += [
            section_bar("SCREENER D2 (screener decile 2)"),
            group_block(screener_d2_stats),
        ]

    report_lines += [
        section_bar("UNIVERSE DECILE 1 — Full Nifty 500 bottom decile by FY26 prior return"),
        group_block(universe_d1_stats),
        section_bar("UNIVERSE DECILE 2 — Full Nifty 500 second-worst decile"),
        group_block(universe_d2_stats),
        section_bar("UNIVERSE DECILE 10 — Full Nifty 500 best performers (prior year)"),
        group_block(universe_d10_stats),
        section_bar("FULL UNIVERSE — All Nifty 500 stocks"),
        group_block(universe_all_stats),
    ]

    # Top / bottom performers
    if not stock_df_sorted.empty:
        report_lines += [
            section_bar("TOP 5 SCREENER CANDIDATES BY FULL APRIL RETURN"),
            *[table_row(r) for _, r in top5.iterrows()],
            section_bar("BOTTOM 5 SCREENER CANDIDATES BY FULL APRIL RETURN"),
            *[table_row(r) for _, r in bot5.iterrows()],
        ]

    # Narrative interpretation
    cand_full_mean = screener_all_stats.get("Full_April_mean", np.nan)
    cand_excess    = screener_all_stats.get("Excess_Full_Apr_mean", np.nan)
    d1_full_mean   = universe_d1_stats.get("Full_April_mean", np.nan)
    d10_full_mean  = universe_d10_stats.get("Full_April_mean", np.nan)
    d1_excess_mean = universe_d1_stats.get("Excess_Full_Apr_mean", np.nan)

    def direction(val: float) -> str:
        if np.isnan(val): return "N/A"
        return "outperformed" if val > 0 else "underperformed"

    report_lines += [
        section_bar("NARRATIVE SUMMARY"),
        "",
        f"Screener candidates (n={screener_all_stats['n']}) delivered a mean full-April",
        f"return of {cand_full_mean:+.2f}% vs Nifty 50 at {bm_full:+.2f}%, implying a",
        f"mean excess return of {cand_excess:+.2f}% ({direction(cand_excess)} the benchmark).",
        "",
        f"Universe Decile 1 (n={universe_d1_stats['n']}) mean full-April return: "
        f"{d1_full_mean:+.2f}% (excess {d1_excess_mean:+.2f}%).",
        f"Universe Decile 10 (n={universe_d10_stats['n']}) mean full-April return: "
        f"{d10_full_mean:+.2f}%.",
        "",
    ]

    # April Effect assessment
    if not np.isnan(d1_full_mean) and not np.isnan(d10_full_mean):
        spread = d1_full_mean - d10_full_mean
        verdict = (
            "PRESENT — Decile 1 outperformed Decile 10 in April 2026."
            if spread > 0
            else "NOT DETECTED — Decile 1 did NOT outperform Decile 10 in April 2026."
        )
        report_lines += [
            f"April Effect verdict: {verdict}",
            f"  D1 vs D10 spread: {spread:+.2f}pp",
        ]

    d1_pval = universe_d1_stats.get("Full_April_p_value", np.nan)
    report_lines += [
        f"  D1 excess return p-value (vs 0): {fmt_pval(d1_pval)}",
        "",
        textwrap.fill(
            "Note: April 2026 coincides with elevated global uncertainty "
            "(US tariff escalation, FII outflows). Interpret results in this macro context.",
            width=70,
        ),
        "",
        "=" * 70,
        f"Outputs: {BACKTEST_CSV.name}, {REPORT_TXT.name}",
        "=" * 70,
    ]

    report_text = "\n".join(str(l) for l in report_lines)
    REPORT_TXT.write_text(report_text, encoding="utf-8")
    print(f"Report saved → {REPORT_TXT}")

    # Print report to console as well
    print("\n" + report_text)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    run_backtest()
