"""
App smoke + data tests (Streamlit AppTest). Needs at least one run in results/.

    python3 test_app.py        # PASS/FAIL summary, exit 0/1
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

from sepa import explore as ex  # noqa: E402

APP = str(ROOT / 'app.py')
results = []


def check(name, ok, info=''):
    results.append(ok)
    print(f'{"PASS" if ok else "FAIL"}  {name}' + (f'  — {info}' if info else ''))


def boot(view='Qualified', ticker=None):
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state['view'] = view
    if ticker:
        at.session_state['ticker'] = ticker
    return at.run()


runs = ex.available_runs()
check('results exist', not runs.empty, f'{len(runs)} runs')
latest = runs.iloc[0]
run = ex.load_run(latest['date'], latest['profile'])

# every view boots without exceptions
for v in ['Qualified', 'Near misses', 'New / dropped', 'VCP recipes', 'Funnel', 'Sectors',
          'Ticker']:
    at = boot(v)
    check(f'view "{v}" renders', not at.exception, str(at.exception[0].message)[:200] if at.exception else '')

# Ticker view: a qualified and a non-qualified ticker
q_t = run[run['qualified']].sort_values('rs', ascending=False).index[0]
nq_t = run[(~run['qualified']) & (run['status'] == 'ok')].index[0]
for t in (q_t, nq_t):
    at = boot('Ticker', t)
    md = ' '.join(m.value for m in at.markdown)
    check(f'ticker {t} renders', not at.exception and t in ' '.join(s.value for s in at.subheader),
          'qualified' if t == q_t else 'not qualified')
at = boot('Ticker', 'NOSUCHTICKER')
check('unknown ticker -> warning', not at.exception and len(at.warning) == 1)

# data-level consistency
at = boot('Qualified')
cap = ' '.join(c.value for c in at.caption)
check('caption qualified count matches CSV', f'{int(run["qualified"].sum())} qualified' in cap)
nm = ex.near_misses(run, latest['profile'])
check('near misses are all 7/8 with one failing criterion',
      bool((nm['count'] == 7).all() and (~nm['failing'].astype(str).str.contains(',')).all()), f'{len(nm)}')
mask = ex.load_mask(latest['profile'])
if mask is not None and mask.index.max() >= __import__('pandas').Timestamp(latest['date']):
    ev = ex.events(mask, latest['date'], 1)
    entered = set(ev.loc[ev['event'] == 'entered', 'ticker'])
    new = set(run.index[run['new'] & (run['last_bar'] == latest['date'])])
    check('1-bar "entered" == CSV new (same-day bar)', entered == new,
          f'{len(entered)} vs {len(new)}')

# filter panel: price > $10 AND sector, applied to the Qualified table
from sepa import filters as flt  # noqa: E402
sector = run.loc[run['qualified'], 'sector'].value_counts().index[0]
at = AppTest.from_file(APP, default_timeout=120)
at.session_state['view'] = 'Qualified'
at.session_state['sel_price'] = '> $10'
at.session_state['f_sector'] = [sector]
at.run()
exp = run[run['qualified'] & (run['close'] >= 10) & (run['sector'] == sector)]
heads = ' '.join(s.value for s in at.subheader)
check('filter panel: price>$10 + sector narrows Qualified', not at.exception
      and f'Qualified — {len(exp)} of' in heads, f'{sector}: expect {len(exp)}; got "{heads}"')
m = flt.build_mask(run, {'rs': ('custom', 90, 100)})
check('custom range RS 90-100', bool(((run.loc[m, 'rs'] >= 90) & (run.loc[m, 'rs'] <= 100)).all()), f'{int(m.sum())}')
at = AppTest.from_file(APP, default_timeout=120)
at.session_state['view'] = 'Near misses'
at.session_state['sel_rsi14'] = '> 70'
at.run()
check('filter panel on Near misses renders', not at.exception)

# TradingView export format
import pandas as pd  # noqa: E402
from sepa import tradingview as tv  # noqa: E402
demo = pd.DataFrame({'exchange': ['NASDAQ', 'NYSE', 'NYSE Arca', None, 'NASDAQ'],
                     'industry': ['Semis', 'Banks', 'Semis', None, 'Semis']},
                    index=pd.Index(['NVDA', 'JPM', 'SPY', 'XYZ', 'NVDA'], name='ticker'))
txt = tv.watchlist(demo, 'Demo, list')
check('TV flat: ###title, prefixes, bare unknown, dedup',
      txt == '###Demo  list,NASDAQ:NVDA,NYSE:JPM,AMEX:SPY,XYZ\n', repr(txt))
grp = tv.by_group(demo, 'industry')
check('TV by group: largest first, blank last as Other',
      grp == '###Semis,NASDAQ:NVDA,AMEX:SPY,###Banks,NYSE:JPM,###Other,XYZ\n', repr(grp))
q_rows = run[run['qualified']]
flat = tv.watchlist(q_rows, 'x').strip().split(',')
check('TV export of qualified list has one token per ticker', len(flat) == len(q_rows) + 1,
      f'{len(flat) - 1} vs {len(q_rows)}')

# every view has its "How ... " info box
for v in ['Qualified', 'Near misses', 'New / dropped', 'VCP recipes', 'Funnel', 'Sectors',
          'Ticker']:
    at = boot(v, q_t if v == 'Ticker' else None)
    labels = [e.label for e in at.expander]
    check(f'"{v}" has a How-it-works box', any(lbl.startswith('ℹ️ How') for lbl in labels))

# ---------------------------------------------------- VCP rule recipes ----
import numpy as np  # noqa: E402
from sepa import recipes as rc  # noqa: E402
idx = pd.bdate_range('2025-01-01', periods=300)
up = pd.Series(np.linspace(50, 100, 300), index=idx)           # steady uptrend
syn = {k: pd.DataFrame({'UP': up, 'DN': up[::-1].to_numpy()}, index=idx)
       for k in ('open', 'high', 'low', 'close')}
syn['volume'] = pd.DataFrame({'UP': 1e6, 'DN': 1e6}, index=idx)
ctx = rc.Context(syn, idx[-1], pd.DataFrame({'rs': [90, 10], 'market_cap': [5e9, 1e9]},
                                             index=['UP', 'DN']))
def one(cond):  # noqa: E302
    return rc.evaluate({'name': 't', 'blocks': [{'name': 'b', 'mode': 'all', 'enabled': True,
                                                  'conditions': [cond]}]}, ctx)['pass']
I = lambda ind, **k: {'ind': ind, **k}  # noqa: E731
check('recipe: close > sma(20) only in the uptrend',
      list(one({'left': I('close'), 'op': '>', 'right': I('sma', n=20)})) == [True, False])
check('recipe: close <= range_high(100, 1 ago) false at a new high (UP)',
      not one({'left': I('close'), 'op': '<=', 'right': I('range_high', n=100, ago=1)})['UP'])
check('recipe: within ±1% of yesterday close',
      bool(one({'left': I('close'), 'op': 'within', 'pct': 1, 'right': I('close', ago=1)}).all()))
check('recipe: static operands rs / market_cap',
      list(one({'left': I('rs'), 'op': '>', 'right': {'const': 70}})) == [True, False]
      and list(one({'left': I('market_cap'), 'op': '>', 'right': {'const': 2e9}})) == [True, False])
w = rc.evaluate({'name': 't', 'blocks': [{'name': 'b', 'mode': 'all', 'enabled': True, 'conditions': [
    {'left': I('close', tf='W'), 'op': '>', 'right': I('close', tf='W', ago=1)}]}]}, ctx)
check('recipe: weekly close vs last week', list(w['pass']) == [True, False])
anyb = rc.evaluate({'name': 't', 'blocks': [{'name': 'b', 'mode': 'any', 'enabled': True, 'conditions': [
    {'left': I('rs'), 'op': '>', 'right': {'const': 70}},
    {'left': I('rs'), 'op': '<', 'right': {'const': 20}}]}]}, ctx)
off = rc.evaluate({'name': 't', 'blocks': [{'name': 'b', 'mode': 'all', 'enabled': False, 'conditions': [
    {'left': I('rs'), 'op': '>', 'right': {'const': 999}}]}]}, ctx)
check('recipe: any-block OR, switched-off block ignored',
      bool(anyb['pass'].all()) and bool(off['pass'].all()))

# store round trip
tmp = {'name': 'zz test recipe', 'description': '', 'blocks': [{'name': 'b', 'mode': 'all',
       'enabled': True, 'conditions': [{'left': I('close', tf='D', ago=0), 'op': '>',
                                        'right': {'const': 1.0}}]}]}
rc.save(tmp)
ok = rc.clean(rc.load('zz test recipe')) == rc.clean(tmp)
rc.delete('zz test recipe')
check('recipe: save / load / delete round trip', ok and 'zz test recipe' not in rc.user_names())
try:
    rc.save({**tmp, 'name': rc.DEFAULT})
    check('recipe: cannot overwrite a built-in', False)
except ValueError:
    check('recipe: cannot overwrite a built-in', True)

# app: default recipe on the latest run == CLI evaluation
import run_recipe  # noqa: E402
_r, cli_res, _ = run_recipe.run(rc.DEFAULT, latest['date'], latest['profile'],
                                'qualified', verbose=False)
n_cli = int(cli_res['pass'].sum())
at = boot('VCP recipes')
heads = ' '.join(x.value for x in at.subheader)
check('VCP recipes view: default recipe count == CLI', not at.exception
      and f'{rc.DEFAULT} — {n_cli} pass' in heads, f'{n_cli}; "{heads}"')
# edit: ±7% -> ±1% on the second block's 2nd condition -> fewer names, "(edited)"
struct = at.session_state['rcp_struct']
cid = struct['blocks'][1]['conds'][1]
at.number_input(key=f'rc_{cid}_pct').set_value(1.0).run()
heads2 = ' '.join(x.value for x in at.subheader)
check('VCP recipes view: editing a condition re-evaluates, marked (edited)',
      not at.exception and '(edited)' in heads2 and heads2 != heads, heads2)
# ticker view shows the recipe check for a passing ticker
t_pass = cli_res.index[cli_res['pass']][0]
at = boot('Ticker', t_pass)
md = ' '.join(m.value for m in at.markdown)
check(f'Ticker view: recipe check says {t_pass} passes', not at.exception and 'passes' in md)

# switching views back and forth keeps filters and recipe edits (2026-11-28 bug:
# KeyError rc_<id>_lind after Ticker -> VCP recipes)
at = boot('VCP recipes')
at.selectbox(key='sel_price').set_value('> $10').run()
cid = at.session_state['rcp_struct']['blocks'][1]['conds'][1]
at.number_input(key=f'rc_{cid}_pct').set_value(3.0).run()
h1 = [x.value for x in at.subheader][0]
errs = []
for v in ['Ticker', 'Funnel', 'Sectors', 'VCP recipes', 'Ticker', 'Qualified', 'VCP recipes']:
    at.radio(key='view').set_value(v).run()
    errs += [f'{v}: {e.message[:60]}' for e in at.exception]
check('view switching: no errors', not errs, '; '.join(errs))
check('view switching: price filter kept', at.session_state['sel_price'] == '> $10')
check('view switching: recipe edit kept', at.session_state[f'rc_{cid}_pct'] == 3.0
      and [x.value for x in at.subheader][0] == h1, h1)
at = boot('Qualified')
at.selectbox(key='sel_rsi14').set_value('Custom…').run()
at.slider(key='custslider_rsi14').set_value((50.0, 60.0)).run()
at.radio(key='view').set_value('Funnel').run()
at.radio(key='view').set_value('Qualified').run()
check('custom range slider survives a view switch',
      not at.exception and tuple(at.session_state['custslider_rsi14']) == (50.0, 60.0))

# RS line
from sepa import rsline  # noqa: E402
idx = pd.bdate_range('2024-01-01', periods=400)
bench = pd.Series(100.0, index=idx)
px = pd.Series(np.r_[np.linspace(50, 80, 300), np.linspace(80, 76, 100)], index=idx)
bench.iloc[300:] = np.linspace(100, 90, 100)       # index falls faster than the stock
f = rsline.rs_frame(px, bench)
check('RS line = close / benchmark', abs(f['rs'].iloc[-1] - px.iloc[-1] / bench.iloc[-1]) < 1e-12)
check('RS line: new high while price is below its high = "RS leads"',
      bool(f['rs_new_high'].iloc[-1]) and not bool(f['px_new_high'].iloc[-1])
      and bool(f['rs_lead'].iloc[-1]))
sm = rsline.summary(f)
check('RS summary: lead today, above SMA50', sm['lead_today'] and sm['above_sma50'])
at = boot('Ticker', q_t)
md = ' '.join(m.value for m in at.markdown)
check('Ticker view shows the RS line summary', not at.exception and 'RS line vs S&P 500' in md)
at.radio(key='rs_bench').set_value('Nasdaq 100').run()
md = ' '.join(m.value for m in at.markdown)
check('RS line benchmark switch (Nasdaq 100)', not at.exception and 'RS line vs Nasdaq 100' in md)

# benchmark panel on top of the ticker chart
bdf = rsline.benchmark_frame().loc[:latest['date']]
tdf = ex.ticker_frame(q_t, latest['profile'], latest['date'])
fig = ex.ticker_figure(tdf, q_t, latest['profile'], None, 252,
                       rsline.rs_frame(tdf['Close'], bdf['Close']), 'S&P 500', bdf)
check('chart: benchmark panel on top, then ticker, RS line, volume',
      [fig.layout[a].title.text for a in ('yaxis', 'yaxis2', 'yaxis3')] == ['S&P 500', q_t, 'RS line']
      and fig.layout['yaxis'].domain[1] == 1.0)

# RS-line operands in recipes
bidx = pd.bdate_range('2024-01-01', periods=300)
syn2 = {k: pd.DataFrame({'A': np.linspace(10, 30, 300)}, index=bidx)
        for k in ('open', 'high', 'low', 'close')}
syn2['volume'] = pd.DataFrame({'A': 1e6}, index=bidx)
ctx2 = rc.Context(syn2, bidx[-1], pd.DataFrame({'rs': [80], 'market_cap': [5e9]}, index=['A']))
ctx2._bench = pd.Series(100.0, index=bidx)                   # flat index -> RS line = close / 100
ctx2.benchmark = 'FLAT'
r2 = lambda c: bool(rc.evaluate({'name': 't', 'benchmark': 'FLAT', 'blocks': [{  # noqa: E731
    'name': 'b', 'mode': 'all', 'enabled': True, 'conditions': [c]}]}, ctx2)['pass']['A'])
check('recipe: RS line value = close / benchmark',
      abs(ctx2.value(I('rs_line')).iloc[0] - 0.30) < 1e-9)
check('recipe: RS line at 52w high, above its SMA50, highest close',
      r2({'left': I('rs_line'), 'op': '>=', 'right': I('rs_line_high', n=252)})
      and r2({'left': I('rs_line'), 'op': '>', 'right': I('rs_line_sma', n=50)})
      and r2({'left': I('close'), 'op': '>=', 'right': I('highest_close', n=252)}))
check('recipe: weekly RS line rises week over week',
      r2({'left': I('rs_line', tf='W'), 'op': '>', 'right': I('rs_line', tf='W', ago=1)}))
lead = rc.load('RS line leads price')
_r, lead_res, _ = run_recipe.run('RS line leads price', latest['date'], latest['profile'],
                                 'qualified', verbose=False)
n_lead = int(lead_res['pass'].sum())
check('built-in RS line recipes exist, category RS line',
      set(rc.categories().get('RS line', [])) >= {'RS line leads price', 'RS line uptrend'})

# Qualified view: Pick recipes -> Combine
both = set(lead_res.index[lead_res['pass']]) & set(cli_res.index[cli_res['pass']])
either = set(lead_res.index[lead_res['pass']]) | set(cli_res.index[cli_res['pass']])
at = boot('Qualified')
at.session_state['qp_inc_RS line'] = ['RS line leads price']
at.run()
heads = ' '.join(x.value for x in at.subheader)
check('Qualified + pick "RS line leads price" == CLI count', not at.exception
      and f'Qualified — {n_lead} of' in heads, f'{n_lead}; {heads}')
at.session_state['qp_inc_VCP'] = [rc.DEFAULT]
at.run()
heads = ' '.join(x.value for x in at.subheader)
check('pick two recipes, All (AND) = intersection', f'Qualified — {len(both)} of' in heads,
      f'{len(both)}; {heads}')
at.radio(key='qp_mode').set_value('Any (OR)').run()
heads = ' '.join(x.value for x in at.subheader)
check('Any (OR) = union', not at.exception and f'Qualified — {len(either)} of' in heads,
      f'{len(either)}; {heads}')
at.session_state['qp_inc_VCP'] = []
at.session_state['qp_exc_VCP'] = [rc.DEFAULT]
at.radio(key='qp_mode').set_value('All (AND)').run()
heads = ' '.join(x.value for x in at.subheader)
exp_n = len(set(lead_res.index[lead_res['pass']]) - set(cli_res.index[cli_res['pass']]))
check('Exclude (NOT)', not at.exception and f'Qualified — {exp_n} of' in heads, f'{exp_n}; {heads}')
at.radio(key='view').set_value('Ticker').run()
at.radio(key='view').set_value('Qualified').run()
heads2 = ' '.join(x.value for x in at.subheader)
check('recipe picks survive a view switch', not at.exception and heads2 == heads, heads2)

# recipe history (daily.py)
from sepa import recipe_history as rh  # noqa: E402
lead_h, lead_meta = rh.load('RS line leads price', latest['profile'])
check('recipe history exists and is current', lead_h is not None
      and rh.is_current('RS line leads price', latest['profile']))
if lead_h is not None and pd.Timestamp(latest['date']) in lead_h.index:
    for n in (rc.DEFAULT, 'RS line leads price'):
        h, _m = rh.load(n, latest['profile'])
        _r, live, _ = run_recipe.run(n, latest['date'], latest['profile'], 'qualified', verbose=False)
        hist_today = set(h.columns[h.loc[pd.Timestamp(latest['date'])].fillna(False).astype(bool)])
        check(f'history on {latest["date"]} == live evaluation: {n}',
              hist_today == set(live.index[live['pass']]), f'{len(hist_today)}')
    check('history is NA where the ticker was not qualified',
          bool(lead_h.loc[pd.Timestamp(latest['date'])].isna().sum() > 0))
    edited = rc.load('RS line leads price')
    edited['blocks'][1]['conditions'][1]['pct'] = 10.0
    check('fingerprint changes when a recipe is edited',
          rh.fingerprint(edited) != lead_meta['fingerprint'])
    check('update() is a no-op when history is up to date',
          rh.update(latest['profile'], upto=latest['date'], verbose=False) == {})
    fw = rh.flagged_within(lead_h, latest['date'], 5)
    q_idx = run.index[run['qualified']]
    exp5 = int((fw['days_flagged'].reindex(q_idx).fillna(0) > 0).sum())
    at = boot('Qualified')
    at.session_state['qp_inc_RS line'] = ['RS line leads price']
    at.session_state['qp_days'] = 5
    at.run()
    heads = ' '.join(x.value for x in at.subheader)
    check('Qualified: flagged within last 5 bars == history count', not at.exception
          and f'Qualified — {exp5} of' in heads, f'{exp5}; {heads}')
    at = boot('Ticker', 'TGTX')
    check('Ticker view shows the recipe history strip', not at.exception
          and 'Recipe history' in [x.value for x in at.subheader])

# VCP contraction detector (3.C)
from sepa import vcp  # noqa: E402
from sepa import data as sdata  # noqa: E402
import config  # noqa: E402
zz = vcp.zigzag(np.array([10, 11, 12, 11.3, 11.0, 11.6, 12.5, 12.0]),
                np.array([10, 11, 12, 11.3, 11.0, 11.6, 12.5, 12.0]), 5.0)
check('zig-zag: 5% swings only, last swing unconfirmed',
      [(i, k, c) for i, _p, k, c in zz] == [(0, 'L', True), (2, 'H', True), (4, 'L', True),
                                           (6, 'H', False)], str(zz))
pts = [(0, 60), (60, 100), (80, 75), (100, 99), (115, 87.1), (130, 98.5), (140, 92.6),
       (150, 97.5), (155, 96.0)]
xx = np.arange(156)
cc = np.interp(xx, [p[0] for p in pts], [p[1] for p in pts])
vv = np.r_[np.full(80, 2e6), np.full(35, 1.4e6), np.full(25, 1.0e6), np.full(16, 0.6e6)]
synth = pd.DataFrame({'Open': cc, 'High': cc * 1.005, 'Low': cc * 0.995, 'Close': cc, 'Volume': vv},
                     index=pd.bdate_range('2025-06-02', periods=len(xx)))
vr = vcp.detect(synth, preset='strict')
check('VCP detector: synthetic 25/12/6 base found, footprint 19W 26/7 3T',
      vr.found and vr.footprint == '19W 26/7 3T' and abs(vr.pivot - 98.99) < 0.01, vr.footprint)
up_only = synth.iloc[:61]                                   # still rising: no base
check('VCP detector: no base while price is at its high',
      not vcp.detect(up_only, preset='loose').found)
at = boot('Ticker', q_t)
md = ' '.join(m.value for m in at.markdown)
check('Ticker view: VCP detector section', not at.exception and ('VCP found' in md or 'no VCP' in md))
at.radio(key='vcp_preset').set_value('loose').run()
check('Ticker view: VCP preset switch', not at.exception)

# calibration: known trades (notes/calibration.csv) — some preset must find the
# base on the bar before the buy, with its pivot within 2% of the buy point
import calibrate  # noqa: E402
for row in calibrate.cases().itertuples():
    res = calibrate.check_case(row, count_universe=False)
    hit = [p for p, (r, off) in res['presets'].items() if r.found and off is not None and abs(off) <= 2]
    check(f'calibration {row.ticker} {row.buy_date:%Y-%m-%d}: base + pivot found before the buy',
          bool(hit), ', '.join(hit) or 'no preset')
tf = vcp.detect(synth, preset='tight_flag')
check('tight_flag preset does not take a 19-week VCP (max 6 weeks)', not tf.found)

# contraction detector as recipes ("VCP structure")
check('VCP structure category has the 4 detector presets',
      set(rc.categories().get('VCP structure', [])) == {f'VCP detector ({p})'
                                                       for p in config.VCP_PRESETS})
tf_rec = rc.load('VCP detector (tight_flag)')
_r, tf_res, _ = run_recipe.run('VCP detector (tight_flag)', latest['date'], latest['profile'],
                               'qualified', verbose=False)
direct = {t for t in run.index[run['qualified']]
          if vcp.detect(sdata.load_daily(t), latest['date'], 'tight_flag').found}
check('detector recipe == running the detector directly',
      set(tf_res.index[tf_res['pass']]) == direct, f'{len(direct)}')
at = boot('Qualified')
at.session_state['qp_inc_VCP structure'] = ['VCP detector (tight_flag)']
at.run()
heads = ' '.join(x.value for x in at.subheader)
check('Qualified: pick a detector recipe', not at.exception
      and f'Qualified — {len(direct)} of' in heads, heads)
at = boot('VCP recipes')
at.selectbox(key='rcp_sel').set_value('VCP detector (tight_flag)').run()
heads = ' '.join(x.value for x in at.subheader)
check('VCP recipes view: detector recipe, no editor', not at.exception
      and f'VCP detector (tight_flag) — {len(direct)} pass' in heads
      and not any(e.label.startswith('Edit conditions') for e in at.expander), heads)
at.radio(key='view').set_value('Ticker').run()
check('Ticker view with a detector recipe selected', not at.exception)

print(f'\n{sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
