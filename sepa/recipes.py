"""
Rule recipes — TrendSpider-style condition builder. Spec: notes/vcp.md §B.

A recipe = named blocks (all / any, on / off) of conditions
`left op right`; all enabled blocks must pass. Evaluated on one date for the
tickers in the price matrices; `rs` and `market_cap` come from the step-1 run.

Recipes are JSON: built-ins in recipes/ (read-only), user copies in
my_recipes/.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

BUILTIN_DIR = config.LAB_ROOT / 'recipes'
DEFAULT = 'VCP Pre-Breakout (TrendSpider)'      # opened first in the VCP recipes view
USER_DIR = config.LAB_ROOT / 'my_recipes'

# name -> (label, takes n, static)  static = one value per ticker (no tf / ago)
INDICATORS = {
    'close': ('Close', False, False),
    'open': ('Open', False, False),
    'high': ('High', False, False),
    'low': ('Low', False, False),
    'volume': ('Volume', False, False),
    'sma': ('SMA', True, False),
    'ema': ('EMA', True, False),
    'range_high': ('Range High', True, False),
    'range_low': ('Range Low', True, False),
    'vol_sma': ('Volume SMA', True, False),
    'highest_close': ('Highest Close', True, False),
    'rs_line': ('RS line', False, False),
    'rs_line_high': ('RS line High', True, False),
    'rs_line_sma': ('RS line SMA', True, False),
    'rs': ('RS percentile', False, True),
    'market_cap': ('Market cap', False, True),
}
RS_LINE_INDS = ('rs_line', 'rs_line_high', 'rs_line_sma')
OPS = {'>': '>', '>=': '≥', '<': '<', '<=': '≤', 'within': 'within ±'}
MODES = {'all': 'All of the following', 'any': 'Any of the following'}


# ---------------------------------------------------------------- store ----
def _slug(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')


def builtin_names() -> list:
    return sorted(json.loads(p.read_text())['name'] for p in BUILTIN_DIR.glob('*.json'))


def categories() -> dict:
    """Pick-list groups: built-ins by their `category`, user copies under
    'My recipes'. {category: [names]}."""
    out = {}
    for n in builtin_names():
        out.setdefault(load(n).get('category', 'Other'), []).append(n)
    if user_names():
        out['My recipes'] = user_names()
    return out


def uses_rs_line(recipe: dict) -> bool:
    return any(c[side].get('ind') in RS_LINE_INDS
               for b in recipe['blocks'] for c in b['conditions'] for side in ('left', 'right'))


def user_names() -> list:
    if not USER_DIR.exists():
        return []
    return sorted(json.loads(p.read_text())['name'] for p in USER_DIR.glob('*.json'))


def is_builtin(name: str) -> bool:
    return name in builtin_names()


def load(name: str) -> dict:
    for d in (BUILTIN_DIR, USER_DIR):
        for p in d.glob('*.json') if d.exists() else []:
            r = json.loads(p.read_text())
            if r['name'] == name:
                return r
    raise KeyError(name)


def save(recipe: dict) -> Path:
    """Save to my_recipes/ (never over a built-in name)."""
    if is_builtin(recipe['name']):
        raise ValueError(f'"{recipe["name"]}" is a built-in recipe — use another name')
    USER_DIR.mkdir(exist_ok=True)
    p = USER_DIR / f'{_slug(recipe["name"])}.json'
    p.write_text(json.dumps(clean(recipe), indent=2) + '\n')
    return p


def delete(name: str) -> bool:
    if is_builtin(name):
        return False
    p = USER_DIR / f'{_slug(name)}.json'
    if p.exists():
        p.unlink()
        return True
    return False


def clean(recipe: dict) -> dict:
    """Drop UI-only keys (ids) and normalise operands."""
    r = copy.deepcopy(recipe)
    r['benchmark'] = r.get('benchmark') or config.RS_BENCHMARK
    for b in r['blocks']:
        b.pop('id', None)
        for c in b['conditions']:
            c.pop('id', None)
            for side in ('left', 'right'):
                c[side] = _norm_operand(c[side])
            if c['op'] != 'within':
                c.pop('pct', None)
    return r


def _norm_operand(o: dict) -> dict:
    if 'const' in o:
        return {'const': float(o['const'])}
    ind = o['ind']
    _label, takes_n, static = INDICATORS[ind]
    out = {'ind': ind}
    if takes_n:
        out['n'] = int(o.get('n', 20))
    if not static:
        out['tf'] = o.get('tf', 'D')
        out['ago'] = int(o.get('ago', 0))
    return out


# --------------------------------------------------------------- labels ----
def _fmt_const(v: float) -> str:
    if abs(v) >= 1e9:
        return f'{v / 1e9:g}B'
    if abs(v) >= 1e6:
        return f'{v / 1e6:g}M'
    return f'{v:g}'


def operand_text(o: dict) -> str:
    if 'const' in o:
        return _fmt_const(o['const'])
    label, takes_n, static = INDICATORS[o['ind']]
    if static:
        return label
    s = f'{o.get("tf", "D")} {label}' + (f'({o["n"]})' if takes_n else '')
    ago = int(o.get('ago', 0))
    return s + (f' [{ago} ago]' if ago else '')


def condition_text(c: dict) -> str:
    op = OPS[c['op']]
    if c['op'] == 'within':
        return f'{operand_text(c["left"])} within ±{c.get("pct", 5):g}% of {operand_text(c["right"])}'
    return f'{operand_text(c["left"])} {op} {operand_text(c["right"])}'


# ------------------------------------------------------------- evaluate ----
class Context:
    """Price matrices for the tickers being screened + step-1 per-ticker values.
    Indicator matrices are computed once per (tf, ind, n) and reused."""

    def __init__(self, matrices: dict, date, static: pd.DataFrame,
                 benchmark: str = config.RS_BENCHMARK):
        self.date = pd.Timestamp(date)
        self.d = {k: matrices[k].loc[:self.date] for k in ('open', 'high', 'low', 'close', 'volume')}
        self.tickers = self.d['close'].columns
        self.static = static.reindex(self.tickers)
        self.benchmark = benchmark
        self._bench = None
        self._w = None
        self._cache = {}

    def set_benchmark(self, symbol: str):
        """Switch benchmark; drops cached RS-line matrices."""
        if symbol != self.benchmark:
            self.benchmark, self._bench = symbol, None
            self._cache = {k: v for k, v in self._cache.items() if k[1] not in RS_LINE_INDS}

    def _bench_close(self, tf: str) -> pd.Series:
        """Benchmark close on the matrices' dates (daily) or weeks (weekly)."""
        if self._bench is None:
            from sepa import data as _data
            b = _data.load_daily(self.benchmark)
            if b is None:
                raise ValueError(f'no price file for benchmark {self.benchmark}')
            self._bench = b['Close'].reindex(self.d['close'].index)
        if tf == 'D':
            return self._bench
        return self._bench.resample('W-FRI').last().reindex(self._weekly()['close'].index)

    def _weekly(self) -> dict:
        if self._w is None:
            d = self.d
            # week ending Friday; the current week is the partial week to `date`
            rs = lambda f, how: getattr(f.resample('W-FRI'), how)()   # noqa: E731
            self._w = {'open': rs(d['open'], 'first'), 'high': rs(d['high'], 'max'),
                       'low': rs(d['low'], 'min'), 'close': rs(d['close'], 'last'),
                       'volume': rs(d['volume'], 'sum')}
            # a ticker with no bar in a week -> NaN (not 0 volume)
            has = d['close'].notna().resample('W-FRI').sum() > 0
            self._w = {k: v.where(has) for k, v in self._w.items()}
        return self._w

    def _matrix(self, ind: str, n: int | None, tf: str) -> pd.DataFrame:
        key = (tf, ind, n)
        if key not in self._cache:
            m = self.d if tf == 'D' else self._weekly()
            if ind in ('close', 'open', 'high', 'low', 'volume'):
                out = m[ind]
            elif ind == 'sma':
                out = m['close'].rolling(n, min_periods=n).mean()
            elif ind == 'ema':
                out = m['close'].ewm(span=n, adjust=False, min_periods=n).mean()
            elif ind == 'range_high':
                out = m['high'].rolling(n, min_periods=n).max()
            elif ind == 'range_low':
                out = m['low'].rolling(n, min_periods=n).min()
            elif ind == 'vol_sma':
                out = m['volume'].rolling(n, min_periods=n).mean()
            elif ind == 'highest_close':
                out = m['close'].rolling(n, min_periods=n).max()
            elif ind == 'rs_line':
                out = m['close'].div(self._bench_close(tf), axis=0)
            elif ind == 'rs_line_high':
                out = self._matrix('rs_line', None, tf).rolling(n, min_periods=n).max()
            elif ind == 'rs_line_sma':
                out = self._matrix('rs_line', None, tf).rolling(n, min_periods=n).mean()
            else:
                raise KeyError(ind)
            self._cache[key] = out
        return self._cache[key]

    def value(self, o: dict) -> pd.Series:
        """Operand value per ticker on the evaluation date."""
        if 'const' in o:
            return pd.Series(float(o['const']), index=self.tickers)
        ind = o['ind']
        if INDICATORS[ind][2]:
            col = 'rs' if ind == 'rs' else 'market_cap'
            return self.static[col].astype(float) if col in self.static else \
                pd.Series(np.nan, index=self.tickers)
        m = self._matrix(ind, o.get('n'), o.get('tf', 'D'))
        ago = int(o.get('ago', 0))
        if len(m) <= ago:
            return pd.Series(np.nan, index=self.tickers)
        row = m.iloc[-1 - ago]
        if o.get('tf', 'D') == 'D':
            # stale ticker (no bar on the evaluation date) -> NaN, never a pass
            row = row.where(self.d['close'].iloc[-1].notna())
        return row


def _compare(left: pd.Series, op: str, right: pd.Series, pct: float) -> pd.Series:
    if op == '>':
        r = left > right
    elif op == '>=':
        r = left >= right
    elif op == '<':
        r = left < right
    elif op == '<=':
        r = left <= right
    elif op == 'within':
        r = (left - right).abs() <= right.abs() * pct / 100.0
    else:
        raise KeyError(op)
    return r & left.notna() & right.notna()


def is_detector(recipe: dict) -> bool:
    return recipe.get('type') == 'detector'


def _evaluate_detector(recipe: dict, ctx: Context) -> pd.DataFrame:
    """A 'VCP structure' recipe: run the contraction detector (sepa/vcp.py)
    with `recipe['preset']` on every ticker. One block (b0) = found."""
    from sepa import vcp
    rows = {}
    for t in ctx.tickers:
        df = pd.DataFrame({k.capitalize(): ctx.d[k][t] for k in ('open', 'high', 'low', 'close', 'volume')})
        if pd.isna(df['Close'].iloc[-1]):              # no bar on the evaluation date
            rows[t] = {'b0': False, 'footprint': None, 'pivot': np.nan, 'pct_to_pivot': np.nan}
            continue
        r = vcp.detect(df.dropna(subset=['Close']), ctx.date, recipe['preset'])
        rows[t] = {'b0': bool(r.found), 'footprint': r.footprint if r.contractions else None,
                   'pivot': r.pivot if r.pivot else np.nan,
                   'pct_to_pivot': r.pct_to_pivot if r.pivot else np.nan}
    out = pd.DataFrame.from_dict(rows, orient='index')
    out.index.name = 'ticker'
    out['pass'] = out['b0'].astype(bool)
    return out


def evaluate(recipe: dict, ctx: Context) -> pd.DataFrame:
    """One row per ticker: `pass`, per block `b{i}`, per condition `b{i}c{j}`
    (+ `_l` / `_r` values). Disabled blocks are reported but not required."""
    if is_detector(recipe):
        return _evaluate_detector(recipe, ctx)
    ctx.set_benchmark(recipe.get('benchmark') or config.RS_BENCHMARK)
    out = pd.DataFrame(index=ctx.tickers)
    out.index.name = 'ticker'
    total = pd.Series(True, index=ctx.tickers)
    for i, b in enumerate(recipe['blocks']):
        conds = []
        for j, c in enumerate(b['conditions']):
            lv, rv = ctx.value(c['left']), ctx.value(c['right'])
            ok = _compare(lv, c['op'], rv, float(c.get('pct', 5)))
            out[f'b{i}c{j}'], out[f'b{i}c{j}_l'], out[f'b{i}c{j}_r'] = ok, lv, rv
            conds.append(ok)
        if not conds:
            bp = pd.Series(True, index=ctx.tickers)
        elif b.get('mode', 'all') == 'any':
            bp = pd.concat(conds, axis=1).any(axis=1)
        else:
            bp = pd.concat(conds, axis=1).all(axis=1)
        out[f'b{i}'] = bp
        if b.get('enabled', True):
            total &= bp
    out['pass'] = total
    return out


def block_counts(recipe: dict, res: pd.DataFrame) -> pd.DataFrame:
    """Tickers passing each block alone, and cumulatively (enabled blocks)."""
    rows, cum = [], pd.Series(True, index=res.index)
    rows.append({'block': 'input', 'mode': '', 'alone': len(res), 'cumulative': len(res)})
    for i, b in enumerate(recipe['blocks']):
        on = b.get('enabled', True)
        if on:
            cum &= res[f'b{i}']
        rows.append({'block': b['name'] + ('' if on else ' (off)'), 'mode': b.get('mode', 'all'),
                     'alone': int(res[f'b{i}'].sum()),
                     'cumulative': int(cum.sum()) if on else None})
    return pd.DataFrame(rows)


def explain(recipe: dict, res: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Condition-by-condition table for one ticker."""
    rows = []
    for i, b in enumerate(recipe['blocks']):
        for j, c in enumerate(b['conditions']):
            rows.append({'block': b['name'] + ('' if b.get('enabled', True) else ' (off)'),
                         'mode': b.get('mode', 'all'), 'condition': condition_text(c),
                         'left': res.at[ticker, f'b{i}c{j}_l'],
                         'right': res.at[ticker, f'b{i}c{j}_r'],
                         'pass': bool(res.at[ticker, f'b{i}c{j}']),
                         'block pass': bool(res.at[ticker, f'b{i}'])})
    return pd.DataFrame(rows)
