"""
Indicators on wide Date x ticker matrices (vectorized over the universe).

Formulas match dashboard-screener's src/indicators.py for the pieces the
Trend Template uses; see notes/trend_template.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402


def sma(close: pd.DataFrame, n: int) -> pd.DataFrame:
    """Simple moving average; NaN until n full bars."""
    return close.rolling(n, min_periods=n).mean()


def rolling_high(close: pd.DataFrame, window: int = config.BARS_52W) -> pd.DataFrame:
    """Rolling max of Close (52w high by default — Close, not intraday High)."""
    return close.rolling(window, min_periods=window).max()


def rolling_low(close: pd.DataFrame, window: int = config.BARS_52W) -> pd.DataFrame:
    """Rolling min of Close (52w low by default)."""
    return close.rolling(window, min_periods=window).min()


def roc(close: pd.DataFrame, n: int) -> pd.DataFrame:
    """Rate of change in % over n bars."""
    base = close.shift(n)
    return (close - base) / base.replace(0, np.nan) * 100.0


def slope_pct(series: pd.DataFrame, window: int) -> pd.DataFrame:
    """% change of a series over `window` bars: (new / old - 1) * 100."""
    return (series / series.shift(window) - 1.0) * 100.0


def rising_segments(series: pd.DataFrame, window: int, segments: int) -> pd.DataFrame:
    """
    True where the series rose over the last `window` bars AND over each of
    `segments` equal consecutive sub-windows (the `book` reading of
    "200-day MA trending up for 4-5 months"). segments=1 -> plain net change > 0.
    NaN where any needed value is missing.
    """
    step = window // segments
    ok = None
    valid = None
    for i in range(segments):
        new = series.shift(i * step)
        old = series.shift((i + 1) * step)
        part = new > old
        v = new.notna() & old.notna()
        ok = part if ok is None else ok & part
        valid = v if valid is None else valid & v
    return ok.where(valid)


def ibd_rs_raw(close: pd.DataFrame) -> pd.DataFrame:
    """IBD-style weighted blend of 3/6/9/12-month ROC (latest quarter x2)."""
    total = sum(config.IBD_RS_WEIGHTS)
    rs = None
    for n, w in zip(config.IBD_RS_LOOKBACKS, config.IBD_RS_WEIGHTS):
        part = roc(close, n) * (w / total)
        rs = part if rs is None else rs + part
    return rs


def cross_sectional_percentile(raw: pd.DataFrame, scale: float = 100.0) -> pd.DataFrame:
    """Percentile rank of each row across tickers (0..scale]; NaN stays NaN
    and is not counted in the rank."""
    return raw.rank(axis=1, pct=True) * scale


def rs_percentile(close: pd.DataFrame) -> pd.DataFrame:
    """IBD RS percentile for every date (Date x ticker)."""
    return cross_sectional_percentile(ibd_rs_raw(close))
