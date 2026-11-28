"""
Check the VCP detector presets against known trades (notes/calibration.csv).

    python3 calibrate.py              # every case
    python3 calibrate.py TGTX         # one ticker
"""
from __future__ import annotations

import sys

import pandas as pd

import config
from sepa import data, explore as ex, vcp

CASES = config.LAB_ROOT / 'notes' / 'calibration.csv'


def cases() -> pd.DataFrame:
    return pd.read_csv(CASES, parse_dates=['buy_date'])


def check_case(row, count_universe: bool = True) -> dict:
    """Detector on the bar before the buy + what the buy day looked like."""
    df = data.load_daily(row.ticker)
    before = df.index[df.index < row.buy_date][-1]
    out = {'ticker': row.ticker, 'buy_date': row.buy_date, 'bar_before': before, 'presets': {}}
    for p in config.VCP_PRESETS:
        r = vcp.detect(df, before, p)
        off = (r.pivot / row.buy_point - 1) * 100 if r.pivot and pd.notna(row.buy_point) else None
        out['presets'][p] = (r, off)
    if row.buy_date in df.index:
        v50 = df['Volume'].loc[:before].iloc[-50:].mean()
        out['buy_close'] = float(df.at[row.buy_date, 'Close'])
        out['buy_vol_x'] = float(df.at[row.buy_date, 'Volume'] / v50)
    if count_universe:
        runs = ex.available_runs()
        dates = sorted(runs['date'])
        d = f'{before:%Y-%m-%d}'
        if d in dates:
            run = ex.load_run(d, config.DEFAULT_PROFILE)
            q = run.index[run['qualified']]
            dfs = {t: data.load_daily(t) for t in q}
            out['flagged'] = {p: sum(vcp.detect(x, d, p).found for x in dfs.values() if x is not None)
                              for p in config.VCP_PRESETS}
            out['qualified'] = len(q)
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cs = cases()
    if argv:
        cs = cs[cs['ticker'].isin([a.upper() for a in argv])]
    for row in cs.itertuples():
        res = check_case(row)
        print(f'\n{row.ticker} — bought {row.buy_date:%Y-%m-%d} above {row.buy_point} '
              f'({row.setup}; {row.source})')
        print(f'  detector on {res["bar_before"]:%Y-%m-%d} (bar before the buy):')
        for p, (r, off) in res['presets'].items():
            fails = [n for n, ok, _ in r.checks if not ok]
            piv = f'pivot {r.pivot:.2f} ({off:+.1f}% vs buy point)' if r.pivot else 'no pivot'
            print(f'    {p:10s} {"✅" if r.found else "❌"} {r.footprint:14s} {piv}'
                  + (f'   fails: {", ".join(fails)}' if fails else ''))
        if 'buy_close' in res:
            print(f'  buy day: close {res["buy_close"]:.2f}, volume {res["buy_vol_x"]:.1f}× 50-day avg')
        if 'flagged' in res:
            print(f'  qualifiers flagged that day ({res["qualified"]}): '
                  + ' · '.join(f'{p} {n}' for p, n in res['flagged'].items()))


if __name__ == '__main__':
    main()
