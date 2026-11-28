"""
Recipe history — every saved recipe evaluated on each past bar, on THAT
bar's qualified list (step 1 → step 2, as it would have looked that day).

Stored per recipe and profile:

    results/history/recipes/<profile>/<slug>.parquet   Date x ticker, nullable bool
        True  = flagged that day
        False = qualified that day, not flagged
        <NA>  = not qualified that day (recipe not run)
    results/history/recipes/<profile>/<slug>.json      name, fingerprint, first, last

The fingerprint is a hash of the recipe's JSON: when a saved recipe is edited,
its history no longer matches and is rebuilt. Each day is evaluated with the
bars up to that day only (weekly = partial current week, as TrendSpider).
`rs` comes from results/history/rs.parquet (that day's percentile);
`market_cap` is today's universe snapshot (no history available).
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from sepa import data, explore as ex, qualifier as q, recipes as rc  # noqa: E402

LOOKBACK_BARS = 700          # bars of price history kept for indicators (100-week range ≈ 500)


def hist_dir(profile: str) -> Path:
    return config.RESULTS_DIR / 'history' / 'recipes' / profile


def fingerprint(recipe: dict) -> str:
    r = rc.clean(recipe)
    r.pop('description', None)
    r.pop('category', None)
    if rc.is_detector(r):                       # preset settings live in config.py
        r['preset_settings'] = config.VCP_PRESETS[r['preset']]
    return hashlib.sha1(json.dumps(r, sort_keys=True).encode()).hexdigest()[:12]


def load(name: str, profile: str) -> tuple[pd.DataFrame | None, dict | None]:
    d = hist_dir(profile)
    slug = rc._slug(name)
    f, m = d / f'{slug}.parquet', d / f'{slug}.json'
    if not (f.exists() and m.exists()):
        return None, None
    return pd.read_parquet(f), json.loads(m.read_text())


def is_current(name: str, profile: str) -> bool:
    _h, meta = load(name, profile)
    return meta is not None and meta.get('fingerprint') == fingerprint(rc.load(name))


def _save(name: str, profile: str, hist: pd.DataFrame, recipe: dict):
    d = hist_dir(profile)
    d.mkdir(parents=True, exist_ok=True)
    slug = rc._slug(name)
    hist = hist.sort_index()
    hist.to_parquet(d / f'{slug}.parquet')
    (d / f'{slug}.json').write_text(json.dumps({
        'name': name, 'fingerprint': fingerprint(recipe), 'profile': profile,
        'first': f'{hist.index.min():%Y-%m-%d}', 'last': f'{hist.index.max():%Y-%m-%d}',
    }, indent=2) + '\n')


def update(profile: str = config.DEFAULT_PROFILE, upto: str | None = None,
           backfill: int = 126, names: list | None = None, verbose: bool = True) -> dict:
    """Evaluate every saved recipe (or `names`) on the bars it is missing, up
    to `upto` (default: last date of the qualifier history). A recipe without
    history, or whose fingerprint changed, gets the last `backfill` bars.
    Returns {name: number of bars evaluated}."""
    t0 = time.time()
    mask = pd.read_parquet(config.RESULTS_DIR / 'history' / f'mask_{profile}.parquet')
    rs_hist = pd.read_parquet(config.RESULTS_DIR / 'history' / 'rs.parquet')
    upto = pd.Timestamp(upto) if upto else mask.index.max()
    bars = mask.index[mask.index <= upto]
    names = names or rc.builtin_names() + rc.user_names()

    todo = {}                                     # name -> (recipe, existing hist, dates)
    for n in names:
        recipe = rc.load(n)
        hist, meta = load(n, profile)
        if hist is None or meta.get('fingerprint') != fingerprint(recipe):
            hist, dates = None, bars[-backfill:]
        else:
            dates = bars[bars > hist.index.max()]
        if len(dates):
            todo[n] = (recipe, hist, dates)
    if not todo:
        if verbose:
            print(f'recipe history up to date ({upto:%Y-%m-%d})')
        return {}

    all_dates = sorted({d for _r, _h, ds in todo.values() for d in ds})
    qual = (mask.loc[all_dates] == q.ALL_PASS)
    tickers = qual.columns[qual.any(axis=0)].tolist()
    if verbose:
        print(f'recipe history: {len(todo)} recipe(s), {len(all_dates)} bar(s) '
              f'{all_dates[0]:%Y-%m-%d} → {all_dates[-1]:%Y-%m-%d}, {len(tickers)} tickers')
    m = data.load_matrices(tickers, verbose=False)
    start = m['close'].index.searchsorted(all_dates[0])
    m = {k: m[k].iloc[max(0, start - LOOKBACK_BARS):] for k in ('open', 'high', 'low', 'close', 'volume')}
    mcap = data.load_universe().set_index('symbol')['market_cap']

    new = {n: {} for n in todo}
    rules = {n: v for n, v in todo.items() if not rc.is_detector(v[0])}
    detectors = {n: v for n, v in todo.items() if rc.is_detector(v[0])}

    # rule recipes: one Context per bar (indicator matrices shared by all recipes)
    rule_dates = sorted({d for _r, _h, ds in rules.values() for d in ds})
    for i, d in enumerate(rule_dates):
        qd = [t for t in qual.columns[qual.loc[d]] if t in m['close'].columns]
        if not qd:
            continue
        sub = {k: v[qd] for k, v in m.items()}
        static = pd.DataFrame({'rs': rs_hist.loc[d].reindex(qd) if d in rs_hist.index else None,
                               'market_cap': mcap.reindex(qd)}, index=qd)
        ctx = rc.Context(sub, d, static)
        for n, (recipe, _h, dates) in rules.items():
            if d in dates:
                new[n][d] = rc.evaluate(recipe, ctx)['pass']
        if verbose and (i + 1) % 25 == 0:
            print(f'  rules {i + 1}/{len(rule_dates)} bars  ({time.time() - t0:.0f}s)')

    # detector recipes: one price frame per ticker, reused for every bar and preset
    if detectors:
        from sepa import vcp
        det_dates = sorted({d for _r, _h, ds in detectors.values() for d in ds})
        qsub = qual.loc[det_dates]
        cols = [t for t in qsub.columns[qsub.any(axis=0)] if t in m['close'].columns]
        for j, t in enumerate(cols):
            f = pd.DataFrame({k.capitalize(): m[k][t] for k in m}).dropna(subset=['Close'])
            for d in qsub.index[qsub[t]]:
                if d not in f.index:
                    continue
                for n, (recipe, _h, dates) in detectors.items():
                    if d in dates:
                        new[n].setdefault(d, {})[t] = vcp.detect(f, d, recipe['preset']).found
            if verbose and (j + 1) % 200 == 0:
                print(f'  detectors {j + 1}/{len(cols)} tickers  ({time.time() - t0:.0f}s)')
        for n, (_r, _h, dates) in detectors.items():           # qualified, no bar -> False
            for d in dates:
                qd = [t for t in qual.columns[qual.loc[d]] if t in m['close'].columns]
                row = pd.Series(False, index=qd)
                row.update(pd.Series(new[n].get(d, {}), dtype=bool))
                new[n][d] = row

    done = {}
    for n, (recipe, hist, dates) in todo.items():
        rows = pd.DataFrame(new[n]).T.astype('boolean') if new[n] else pd.DataFrame()
        rows.index.name = 'Date'
        merged = rows if hist is None else pd.concat([hist, rows])
        merged = merged[~merged.index.duplicated(keep='last')].astype('boolean')
        _save(n, profile, merged, recipe)
        done[n] = len(dates)
    if verbose:
        print(f'recipe history updated ({time.time() - t0:.0f}s)')
    return done


# ------------------------------------------------------------ read side ----
def window(hist: pd.DataFrame, date, n: int) -> pd.DataFrame:
    """The last `n` bars of history up to `date`."""
    h = hist.loc[:pd.Timestamp(date)]
    return h.iloc[-n:]


def flagged_within(hist: pd.DataFrame, date, n: int) -> pd.DataFrame:
    """Per ticker over the last n bars: days_flagged and last_flagged (date)."""
    w = window(hist, date, n)
    f = w.fillna(False).astype(bool)
    out = pd.DataFrame({'days_flagged': f.sum(axis=0).astype(int)})
    last = f[::-1].idxmax().where(f.any(axis=0))
    out['last_flagged'] = last
    return out
