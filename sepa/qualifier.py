"""
Trend Template qualifier — spec: notes/trend_template.md.

Three outputs, all from one `Inputs` bundle computed once over every date:

- `history(inp)`    -> per criterion pass/fail for EVERY date, packed into one
                       bitmask matrix (Date x ticker, bit i = criterion i+1),
                       NaN where the ticker has no bar that day.
- `detail(inp, d)`  -> one date, one row per ticker: value, margin and pass for
                       each criterion, count, qualified, status.
- `streaks(mask, d)`-> one date: qualified since / days in a row / new / dropped.

Pass/fail uses the same comparisons as dashboard-screener (strict `>` for
1-5, `>=` for 6-8; NaN -> fail), so the `minimum` profile matches it exactly.
Margins are a separate, display-only number: % distance to the threshold
(RS: points), positive = passes with room.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from sepa import indicators as ind  # noqa: E402

CRITERIA = {
    1: 'Close > SMA150 and SMA200',
    2: 'SMA150 > SMA200',
    3: 'SMA200 trending up',
    4: 'SMA50 > SMA150 and SMA200',
    5: 'Close > SMA50',
    6: 'Close >= x * 52w low',
    7: 'Close within y of 52w high',
    8: 'RS percentile >= min',
}
ALL_PASS = (1 << len(CRITERIA)) - 1          # 255


@dataclass
class Inputs:
    profile: str
    p: dict
    close: pd.DataFrame
    sma50: pd.DataFrame
    sma150: pd.DataFrame
    sma200: pd.DataFrame
    slope: pd.DataFrame          # min segment % change of SMA200 (= net % change if 1 segment)
    low52: pd.DataFrame
    high52: pd.DataFrame
    rs: pd.DataFrame


def _segment_slope(sma200: pd.DataFrame, window: int, segments: int) -> pd.DataFrame:
    """Smallest % change of SMA200 over `segments` consecutive sub-windows of
    `window` bars. segments=1 -> plain net % change over `window`."""
    step = window // segments
    out = None
    for i in range(segments):
        part = ind.slope_pct(sma200.shift(i * step), step)
        out = part if out is None else np.fmin(out, part).where(part.notna() & out.notna())
    return out


def prepare(close: pd.DataFrame, profile: str = config.DEFAULT_PROFILE,
            rs: pd.DataFrame | None = None) -> Inputs:
    """Compute every indicator the template needs, for all dates.
    `rs`: optional precomputed RS percentile matrix (else from `close`)."""
    p = config.PROFILES[profile]
    sma200 = ind.sma(close, p['sma_long'])
    return Inputs(
        profile=profile, p=p, close=close,
        sma50=ind.sma(close, p['sma_short']),
        sma150=ind.sma(close, p['sma_med']),
        sma200=sma200,
        slope=_segment_slope(sma200, p['slope_window'], p['slope_segments']),
        low52=ind.rolling_low(close, config.BARS_52W),
        high52=ind.rolling_high(close, config.BARS_52W),
        rs=ind.rs_percentile(close) if rs is None else rs,
    )


def _passes(inp: Inputs, rows=slice(None)) -> dict:
    """{criterion number: bool frame} for the selected rows (dates)."""
    p = inp.p
    c, s50, s150, s200 = (x.loc[rows] for x in (inp.close, inp.sma50, inp.sma150, inp.sma200))
    lo, hi, sl, rs = (x.loc[rows] for x in (inp.low52, inp.high52, inp.slope, inp.rs))
    return {
        1: (c > s150) & (c > s200),
        2: s150 > s200,
        3: sl > 0,
        4: (s50 > s150) & (s50 > s200),
        5: c > s50,
        6: c >= lo * p['above_52w_low'],
        7: c >= hi * p['from_52w_high'],
        8: rs >= p['min_rs'],
    }


# ------------------------------------------------------------- history ----
def history(inp: Inputs) -> pd.DataFrame:
    """Bitmask per date x ticker (nullable UInt8): bit (k-1) set when
    criterion k passes. <NA> where the ticker has no Close that day.
    Qualified (all 8) == ALL_PASS; count == popcount."""
    passes = _passes(inp)
    mask = np.zeros(inp.close.shape, dtype=np.uint8)
    for k, frame in passes.items():
        mask |= (frame.to_numpy(dtype=bool) << np.uint8(k - 1)).astype(np.uint8)
    out = pd.DataFrame(mask, index=inp.close.index, columns=inp.close.columns).astype('UInt8')
    return out.mask(inp.close.isna())


def count_from_mask(mask: pd.DataFrame) -> pd.DataFrame:
    """Number of criteria passed (0-8), NaN where no bar."""
    m = mask.astype('float')
    n = sum(((m // (1 << b)) % 2) for b in range(len(CRITERIA)))
    return n.where(m.notna())


# -------------------------------------------------------------- detail ----
def detail(inp: Inputs, date=None) -> pd.DataFrame:
    """One row per ticker for `date` (default: last row of the matrices)."""
    date = inp.close.index[-1] if date is None else pd.Timestamp(date)
    p = inp.p
    g = lambda f: f.loc[date]                       # noqa: E731
    c, s50, s150, s200 = g(inp.close), g(inp.sma50), g(inp.sma150), g(inp.sma200)
    lo, hi, sl, rs = g(inp.low52), g(inp.high52), g(inp.slope), g(inp.rs)
    pct = lambda x: (x - 1.0) * 100.0               # noqa: E731

    out = pd.DataFrame(index=inp.close.columns)
    out.index.name = 'ticker'
    out['close'] = c
    out['sma50'], out['sma150'], out['sma200'] = s50, s150, s200
    out['low52'], out['high52'] = lo, hi
    out['rs'] = rs

    # values a human reads
    out['v1_close_vs_ma150_200'] = pct(np.fmin(c / s150, c / s200))
    out['v2_ma150_vs_ma200'] = pct(s150 / s200)
    out['v3_ma200_slope'] = sl
    out['v4_ma50_vs_ma150_200'] = pct(np.fmin(s50 / s150, s50 / s200))
    out['v5_close_vs_ma50'] = pct(c / s50)
    out['v6_above_52w_low'] = pct(c / lo)
    out['v7_from_52w_high'] = pct(c / hi)
    out['v8_rs'] = rs

    # margins: distance to the threshold (positive = room to spare)
    out['m1'] = out['v1_close_vs_ma150_200']
    out['m2'] = out['v2_ma150_vs_ma200']
    out['m3'] = sl
    out['m4'] = out['v4_ma50_vs_ma150_200']
    out['m5'] = out['v5_close_vs_ma50']
    out['m6'] = pct(c / (lo * p['above_52w_low']))
    out['m7'] = pct(c / (hi * p['from_52w_high']))
    out['m8'] = rs - p['min_rs']

    passes = _passes(inp, rows=[date])
    for k, frame in passes.items():
        out[f'c{k}'] = frame.iloc[0].astype(bool)
    crit_cols = [f'c{k}' for k in CRITERIA]
    out['count'] = out[crit_cols].sum(axis=1).astype(int)
    out['qualified'] = out['count'] >= p['min_pass']
    out['failing'] = out[crit_cols].apply(
        lambda r: ','.join(str(k) for k in CRITERIA if not r[f'c{k}']), axis=1)

    needed = [s50, s150, s200, lo, hi, sl, rs]
    has_all = pd.concat(needed, axis=1).notna().all(axis=1)
    out['status'] = np.where(c.isna(), 'stale', np.where(has_all, 'ok', 'short_history'))
    return out


# ------------------------------------------------------------- streaks ----
def streaks(mask: pd.DataFrame, date=None) -> pd.DataFrame:
    """
    Per ticker, over its OWN bars up to `date` (so a ticker whose data stops a
    day early is judged on its last bar, not marked as dropped):
    last_bar, qualified (on last_bar), streak_days, qualified_since,
    new (streak_days == 1), dropped (not qualified now, qualified on the
    previous bar), days_qualified_252 (in its last 252 bars).
    """
    date = mask.index[-1] if date is None else pd.Timestamp(date)
    m = mask.loc[:date]
    q = (m == ALL_PASS)
    rows = {}
    for t in m.columns:
        s = q[t][m[t].notna()]
        if s.empty:
            continue
        v = s.to_numpy(dtype=bool)
        now = bool(v[-1])
        if now:
            breaks = np.flatnonzero(~v)
            start = breaks[-1] + 1 if len(breaks) else 0
            streak = len(v) - start
            since = s.index[start]
        else:
            streak, since = 0, pd.NaT
        rows[t] = {
            'last_bar': s.index[-1],
            'streak_days': streak,
            'qualified_since': since,
            'new': now and streak == 1,
            'dropped': (not now) and len(v) > 1 and bool(v[-2]),
            'days_qualified_252': int(v[-252:].sum()),
        }
    out = pd.DataFrame.from_dict(rows, orient='index')
    out.index.name = 'ticker'
    return out


def funnel(det: pd.DataFrame) -> pd.DataFrame:
    """Universe -> passing each criterion alone, and cumulatively 1..k
    (only tickers with a bar on the date)."""
    live = det[det['status'] != 'stale']
    rows, cum = [], pd.Series(True, index=live.index)
    rows.append({'step': 'universe (bar on date)', 'alone': len(live), 'cumulative': len(live)})
    for k, name in CRITERIA.items():
        cum &= live[f'c{k}']
        rows.append({'step': f'{k}. {name}', 'alone': int(live[f'c{k}'].sum()),
                     'cumulative': int(cum.sum())})
    return pd.DataFrame(rows)
