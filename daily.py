"""
Daily routine — run after downloadData_v1 has updated.

    python3 daily.py                       # latest bar
    python3 daily.py --as-of 2026-11-25    # a past bar (e.g. download still running)
    python3 daily.py --skip-qualifier      # only update recipe history / today's file
    python3 daily.py --backfill 252        # longer history for new or edited recipes

1. run_qualifier.py  → results/<date>/qualifier_<profile>.csv, history mask + RS
2. recipe history    → every saved recipe (built-in + my_recipes) on each bar it
                       is missing, on that bar's qualified list
                       (results/history/recipes/<profile>/)
3. today's recipes   → results/<date>/recipes_<profile>.csv: one row per
                       qualified ticker, a column per recipe (flagged today),
                       plus days flagged in the last 5 bars
"""
from __future__ import annotations

import argparse
import time

import pandas as pd

import config
import run_qualifier
from sepa import explore as ex, recipe_history as rh, recipes as rc

RECENT = 5


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--as-of')
    ap.add_argument('--profile', default=config.DEFAULT_PROFILE, choices=sorted(config.PROFILES))
    ap.add_argument('--skip-qualifier', action='store_true')
    ap.add_argument('--backfill', type=int, default=126,
                    help='bars of history for recipes that have none or were edited (default 126)')
    args = ap.parse_args(argv)
    t0 = time.time()

    if args.skip_qualifier:
        runs = ex.available_runs()
        runs = runs[runs['profile'] == args.profile]
        date = args.as_of or runs['date'].iloc[0]
    else:
        print('=== 1. qualifier')
        qargs = ['--profile', args.profile] + (['--as-of', args.as_of] if args.as_of else [])
        date = run_qualifier.main(qargs)

    print(f'\n=== 2. recipe history (up to {date})')
    rh.update(args.profile, upto=date, backfill=args.backfill)

    print(f'\n=== 3. recipes on {date}')
    run = ex.load_run(date, args.profile)
    qual = run.index[run['qualified']]
    out = run.loc[qual, ['description', 'sector', 'industry', 'rs']].copy()
    lines = []
    for n in rc.builtin_names() + rc.user_names():
        hist, _meta = rh.load(n, args.profile)
        if hist is None or pd.Timestamp(date) not in hist.index:
            continue
        today = hist.loc[pd.Timestamp(date)].reindex(qual).fillna(False).astype(bool)
        recent = rh.flagged_within(hist, date, RECENT).reindex(qual)
        prev = hist.loc[:pd.Timestamp(date)].iloc[:-1]
        before = (prev.iloc[-1].reindex(qual).fillna(False).astype(bool)
                  if len(prev) else pd.Series(False, index=qual))
        out[n] = today
        out[f'{n} · days of last {RECENT}'] = recent['days_flagged'].fillna(0).astype(int)
        lines.append(f'  {n:42s} {int(today.sum()):4d} flagged · '
                     f'{int((today & ~before).sum()):3d} new today · '
                     f'{int((recent["days_flagged"] > 0).sum()):4d} in the last {RECENT} bars')
    f = config.RESULTS_DIR / date / f'recipes_{args.profile}.csv'
    out.to_csv(f)
    print(f'{len(qual)} qualified')
    print('\n'.join(lines))
    print(f'\nwrote {f.relative_to(config.LAB_ROOT)}   (daily total {time.time() - t0:.0f}s)')


if __name__ == '__main__':
    main()
