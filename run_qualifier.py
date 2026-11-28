"""
Run the Trend Template qualifier over the whole universe.

    python3 run_qualifier.py                          # latest date, minimum profile
    python3 run_qualifier.py --as-of 2026-11-25
    python3 run_qualifier.py --profile book
    python3 run_qualifier.py --limit 200              # quick test (RS only ranks those 200!)
                                                      # -> written under results/_test/

Writes (results/ is git-ignored):
    results/<date>/qualifier_<profile>.csv      one row per ticker: values, margins,
                                                pass per criterion, count, status,
                                                streaks, screener filter columns
                                                (sepa/context.py), universe metadata
    results/<date>/funnel_<profile>.csv         universe -> each criterion -> qualified
    results/history/mask_<profile>.parquet      every date x ticker: criteria bitmask
                                                (bit k-1 = criterion k; 255 = qualified)
    results/history/rs.parquet                  every date x ticker: RS percentile
"""
from __future__ import annotations

import argparse
import time

import pandas as pd

import config
from sepa import context, data, qualifier as q

STALE_WARN = 0.20      # warn when more than this share of tickers has no bar on the date


def main(argv=None):
    """CLI entry; returns the evaluated date (YYYY-MM-DD) — used by daily.py."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--as-of', help='evaluate on this date (YYYY-MM-DD); default: latest bar')
    ap.add_argument('--profile', default=config.DEFAULT_PROFILE, choices=sorted(config.PROFILES))
    ap.add_argument('--limit', type=int, help='first N universe tickers only (testing)')
    args = ap.parse_args(argv)

    t0 = time.time()
    universe = data.load_universe()
    tickers = universe['symbol'].tolist()
    if args.limit:
        tickers = tickers[:args.limit]
        print(f'!! --limit {args.limit}: RS percentile ranks only these tickers')
    d = data.load_matrices(tickers)
    if args.as_of:
        d = data.as_of(d, args.as_of)
    date = d['close'].index.max()

    fresh = data.freshness(d)
    stale = data.stale_tickers(d, date)
    print(f'\nevaluating {date:%Y-%m-%d}  profile={args.profile}')
    print('tickers per last-bar date: ' + ', '.join(
        f'{k:%m-%d}: {v}' for k, v in fresh.head(4).items()))
    if len(stale) > STALE_WARN * d['close'].shape[1]:
        prev = [k for k in fresh.index if k < date]
        hint = f' — consider --as-of {prev[0]:%Y-%m-%d}' if prev else ''
        print(f'!! {len(stale)} tickers have no bar on {date:%Y-%m-%d} '
              f'(excluded from qualifier and RS rank){hint}')

    inp = q.prepare(d['close'], args.profile)
    mask = q.history(inp)
    det = q.detail(inp, date)
    stk = q.streaks(mask, date)
    fun = q.funnel(det)
    ctx = context.evaluate(d, date)

    meta = universe.set_index('symbol')[['description', 'sector', 'industry', 'exchange',
                                         'market_cap', 'index_membership']]
    out = det.join(stk).join(ctx).join(meta)
    front = ['qualified', 'count', 'failing', 'status', 'rs', 'streak_days',
             'qualified_since', 'new', 'dropped', 'sector', 'industry']
    out = out[front + [c for c in out.columns if c not in front]]
    out = out.sort_values(['qualified', 'count', 'rs'], ascending=False)

    base = config.RESULTS_DIR / '_test' if args.limit else config.RESULTS_DIR
    day_dir = base / f'{date:%Y-%m-%d}'
    hist_dir = base / 'history'
    day_dir.mkdir(parents=True, exist_ok=True)
    hist_dir.mkdir(parents=True, exist_ok=True)
    f_det = day_dir / f'qualifier_{args.profile}.csv'
    f_fun = day_dir / f'funnel_{args.profile}.csv'
    f_mask = hist_dir / f'mask_{args.profile}.parquet'
    f_rs = hist_dir / 'rs.parquet'
    out.round(3).to_csv(f_det)
    fun.to_csv(f_fun, index=False)
    mask.to_parquet(f_mask)
    inp.rs.astype('float32').to_parquet(f_rs)           # RS percentile, every date (recipe history)

    live = out[out['status'] != 'stale']
    quald = out[out['qualified']]
    print(f'\nfunnel ({len(live)} tickers with a bar on the date):')
    print(fun.to_string(index=False))
    print(f'\nqualified: {len(quald)}   new today: {int(quald["new"].sum())}   '
          f'dropped today: {int(live["dropped"].fillna(False).sum())}   '
          f'near misses (7/8): {int((live["count"] == 7).sum())}   '
          f'short history: {int((out["status"] == "short_history").sum())}')
    print(f'\nwrote {f_det.relative_to(config.LAB_ROOT)}, {f_fun.relative_to(config.LAB_ROOT)}, '
          f'{f_mask.relative_to(config.LAB_ROOT)}   ({time.time() - t0:.0f}s)')
    return f'{date:%Y-%m-%d}'


if __name__ == '__main__':
    main()
