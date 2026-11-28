"""
TradingView watchlist export — ported from dashboard-screener's
dashboard_filters.py (tradingview_watchlist / tradingview_by_group).

TradingView's "Upload list…" wants a .txt of EXCHANGE:SYMBOL tokens, comma
separated, with optional ###section dividers; <= 1000 symbols per file.
https://www.tradingview.com/support/solutions/43000487233
"""
from __future__ import annotations

import pandas as pd

TV_LIMIT = 1000

TV_EXCHANGE_MAP = {
    'NASDAQ': 'NASDAQ',
    'NYSE': 'NYSE',
    'NYSE ARCA': 'AMEX',
    'NYSEARCA': 'AMEX',
    'NYSE AMERICAN': 'AMEX',
    'AMEX': 'AMEX',
    'BATS': 'AMEX',
    'CBOE': 'CBOE',
    'OTC': 'OTC',
}


def watchlist(frame: pd.DataFrame, section: str | None = None) -> str:
    """`frame` indexed by ticker (its `exchange` column gives the prefix;
    unknown exchange -> bare symbol, which TradingView resolves for US names).
    `section` -> a leading ###section divider."""
    exch = frame['exchange'] if 'exchange' in frame.columns else pd.Series(index=frame.index)
    seen, toks = set(), []
    if section:
        toks.append('###' + str(section).replace(',', ' ').strip())
    for t, e in zip(frame.index, exch):
        sym = str(t).strip().upper()
        if not sym or sym == 'NAN' or sym in seen:
            continue
        seen.add(sym)
        e = '' if e is None or e != e else str(e)
        pfx = TV_EXCHANGE_MAP.get(e.strip().upper())
        toks.append(f'{pfx}:{sym}' if pfx else sym)
    return ','.join(toks) + '\n'


def by_group(frame: pd.DataFrame, group_col: str, other: str = 'Other') -> str:
    """One ###section per `group_col` value, largest group first (ties A-Z);
    blank group last under `other`."""
    labels = (frame[group_col].astype(object).where(frame[group_col].notna(), '')
              .map(lambda v: str(v).replace(',', ' ').strip()))
    sizes = labels.value_counts()
    order = sorted((g for g in sizes.index if g), key=lambda g: (-sizes[g], g.lower()))
    parts = [watchlist(frame[labels == g], section=g or other).strip()
             for g in order + ([''] if '' in sizes.index else [])]
    return ','.join(parts) + '\n'
