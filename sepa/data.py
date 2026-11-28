"""
Data loading — universe + daily bars from downloadData_v1 into wide
Date x ticker matrices (one per OHLCV field).

Behaviour matches dashboard-screener's loader on purpose (same files, same
merge order) so the compare step is apples to apples:

- per ticker: archive/{SYM}.csv + current/{SYM}.csv, `current` wins on overlap;
  symbol fallback 'BRK.A' -> 'BRK-A'.
- optionally extended by market_data_batch/daily/prices_1d_*.csv bars that are
  newer than the file tail.
- NO forward-fill. A ticker without a bar on a date is NaN on that date, so
  rolling indicators and the RS rank skip it (= dashboard behaviour).

Ragged ends (some files updated to a later date than others) are reported by
`freshness()` / `stale_tickers()` rather than hidden.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

OHLCV = ('Open', 'High', 'Low', 'Close', 'Volume')


# ------------------------------------------------------------ universe ----
def load_universe(path: Path = config.UNIVERSE_CSV) -> pd.DataFrame:
    """Universe with metadata, one row per symbol:
    symbol, description, sector, industry, exchange, market_cap,
    index_membership (comma-separated index names)."""
    df = pd.read_csv(path)
    df = df.rename(columns={
        'Symbol': 'symbol', 'Description': 'description', 'Sector': 'sector',
        'Industry': 'industry', 'Exchange': 'exchange',
        'Market capitalization': 'market_cap', 'Index': 'index_membership',
    })
    df['symbol'] = df['symbol'].astype(str).str.strip()
    keep = [c for c in ('symbol', 'description', 'sector', 'industry',
                        'exchange', 'market_cap', 'index_membership') if c in df.columns]
    return df[keep].drop_duplicates(subset='symbol').reset_index(drop=True)


# ---------------------------------------------------------- one ticker ----
def _stems(symbol: str) -> tuple:
    return (symbol, symbol.replace('.', '-'))


def _read_daily_file(path: Path) -> pd.DataFrame | None:
    try:
        df = pd.read_csv(path, usecols=['Date', *OHLCV], low_memory=False)
    except (ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return None
    df['Date'] = pd.to_datetime(df['Date'], utc=True, errors='coerce')
    df = df.dropna(subset=['Date'])
    df['Date'] = df['Date'].dt.tz_localize(None).dt.normalize()
    df = df.drop_duplicates(subset='Date').set_index('Date').sort_index()
    for col in OHLCV:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def load_daily(symbol: str) -> pd.DataFrame | None:
    """One ticker's daily OHLCV (archive + current, current wins); None if no file."""
    for stem in _stems(symbol):
        parts = [_read_daily_file(base / f'{stem}.csv')
                 for base in (config.DAILY_ARCHIVE, config.DAILY_CURRENT)
                 if (base / f'{stem}.csv').exists()]
        parts = [p for p in parts if p is not None]
        if parts:
            df = pd.concat(parts)
            return df[~df.index.duplicated(keep='last')].sort_index()
    return None


# --------------------------------------------------------------- batch ----
def _load_batch(batch_dir: Path = config.DAILY_BATCH) -> pd.DataFrame | None:
    """All prices_1d_*.csv rows, MultiIndex (Date, Symbol)."""
    if not batch_dir.exists():
        return None
    frames = []
    for f in sorted(batch_dir.glob('prices_1d_*.csv')):
        try:
            b = pd.read_csv(f, low_memory=False)
        except Exception:
            continue
        if 'Symbol' not in b.columns:
            continue
        date_col = 'Date' if 'Date' in b.columns else b.columns[0]
        b = b.rename(columns={date_col: 'Date'})
        b['Date'] = pd.to_datetime(b['Date'], utc=True, errors='coerce')
        b['Date'] = b['Date'].dt.tz_localize(None).dt.normalize()
        keep = [c for c in ('Date', 'Symbol', *OHLCV) if c in b.columns]
        b = b[keep].dropna(subset=['Date']).drop_duplicates(subset=['Date', 'Symbol'])
        frames.append(b.set_index(['Date', 'Symbol']))
    return pd.concat(frames).sort_index() if frames else None


def _batch_tail(batch: pd.DataFrame, symbol: str, after: pd.Timestamp) -> pd.DataFrame | None:
    for stem in (symbol.replace('.', '-'), symbol):
        try:
            b = batch.xs(stem, level='Symbol')
        except KeyError:
            continue
        b = b[b.index > after]
        if len(b):
            return b.reindex(columns=list(OHLCV)).astype(float)
        return None
    return None


# ------------------------------------------------------------ matrices ----
def load_matrices(tickers: list, use_batch: bool = True, verbose: bool = True) -> dict:
    """
    Wide OHLCV matrices for `tickers`.

    Returns {'open','high','low','close','volume': Date x ticker DataFrame,
             'meta': DataFrame(ticker -> bars, first, last),
             'missing': [tickers without a file],
             'short': [tickers with < config.MIN_BARS bars]}.
    """
    batch = _load_batch() if use_batch else None
    cols = {k: {} for k in OHLCV}
    meta, missing, short = {}, [], []

    for sym in tickers:
        df = load_daily(sym)
        if df is None or df.empty:
            missing.append(sym)
            continue
        if batch is not None:
            tail = _batch_tail(batch, sym, df.index.max())
            if tail is not None:
                df = pd.concat([df, tail])
        if len(df) < config.MIN_BARS:
            short.append(sym)
        for k in OHLCV:
            cols[k][sym] = df[k]
        meta[sym] = {'bars': len(df), 'first': df.index.min(), 'last': df.index.max()}

    m = {k.lower(): pd.DataFrame(v).sort_index() for k, v in cols.items()}
    m['meta'] = pd.DataFrame.from_dict(meta, orient='index')
    m['meta'].index.name = 'ticker'
    m['missing'], m['short'] = missing, short
    if verbose:
        print(f'loaded {len(meta)} tickers ({len(missing)} no file, '
              f'{len(short)} short history < {config.MIN_BARS} bars)')
        if meta:
            print(f'date span: {m["meta"]["first"].min():%Y-%m-%d} -> '
                  f'{m["meta"]["last"].max():%Y-%m-%d}')
    return m


def as_of(data: dict, date) -> dict:
    """Matrices truncated to bars <= `date` (meta 'last' clipped too)."""
    date = pd.Timestamp(date)
    out = dict(data)
    for k in ('open', 'high', 'low', 'close', 'volume'):
        out[k] = data[k].loc[:date]
    meta = data['meta'].copy()
    meta['last'] = meta['last'].clip(upper=date)
    out['meta'] = meta
    return out


# ----------------------------------------------------------- freshness ----
def freshness(data: dict) -> pd.Series:
    """Number of tickers per last-bar date, newest first — shows ragged ends."""
    return data['meta']['last'].value_counts().sort_index(ascending=False)


def stale_tickers(data: dict, date=None) -> list:
    """Tickers with no Close on `date` (default: latest date in the matrix).
    They are NaN there, so they drop out of qualification and the RS rank."""
    close = data['close']
    date = close.index.max() if date is None else pd.Timestamp(date)
    if date not in close.index:
        return list(close.columns)
    return close.columns[close.loc[date].isna()].tolist()
