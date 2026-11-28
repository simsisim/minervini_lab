"""
Run a rule recipe (notes/vcp.md §B) on step-1 results.

    python3 run_recipe.py --list
    python3 run_recipe.py "VCP Pre-Breakout (TrendSpider)"                 # latest run, qualified
    python3 run_recipe.py "VCP Pre-Breakout (TrendSpider)" --date 2026-11-25 --source universe

Input: results/<date>/qualifier_<profile>.csv (run run_qualifier.py first).
Output: results/<date>/recipe_<slug>_<source>.csv — every input ticker with
per-condition values, block results and `pass`.
"""
from __future__ import annotations

import argparse
import time

import config
from sepa import data, explore as ex, recipes as rc


def run(name: str, date: str, profile: str, source: str, verbose=True):
    t0 = time.time()
    run_df = ex.load_run(date, profile)
    if source == 'qualified':
        tickers = run_df.index[run_df['qualified']].tolist()
    else:
        tickers = run_df.index[run_df['status'] != 'stale'].tolist()
    recipe = rc.load(name)
    d = data.load_matrices(tickers, verbose=False)
    ctx = rc.Context(d, date, run_df[['rs', 'market_cap']])
    res = rc.evaluate(recipe, ctx)
    if verbose:
        print(f'{name}  ·  {date}  ·  source={source} ({len(tickers)} tickers)')
        print(rc.block_counts(recipe, res).to_string(index=False))
        print(f'pass: {int(res["pass"].sum())}   ({time.time() - t0:.0f}s)')
    return recipe, res, run_df


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('recipe', nargs='?')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--date', help='results date (default: latest run)')
    ap.add_argument('--profile', default=config.DEFAULT_PROFILE)
    ap.add_argument('--source', default='qualified', choices=['qualified', 'universe'])
    args = ap.parse_args(argv)
    if args.list or not args.recipe:
        print('built-in:', *rc.builtin_names(), sep='\n  ')
        print('mine:', *(rc.user_names() or ['—']), sep='\n  ')
        return
    runs = ex.available_runs()
    date = args.date or runs.loc[runs['profile'] == args.profile, 'date'].iloc[0]
    recipe, res, run_df = run(args.recipe, date, args.profile, args.source)
    out = res.join(run_df[['description', 'sector', 'industry', 'exchange']])
    f = config.RESULTS_DIR / date / f'recipe_{rc._slug(args.recipe)}_{args.source}.csv'
    out.sort_values('pass', ascending=False).round(4).to_csv(f)
    print('passing:', ', '.join(res.index[res['pass']]) or '—')
    print(f'wrote {f.relative_to(config.LAB_ROOT)}')


if __name__ == '__main__':
    main()
