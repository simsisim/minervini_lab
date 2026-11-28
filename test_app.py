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
for v in ['Qualified', 'Near misses', 'New / dropped', 'Funnel', 'Sectors', 'Ticker']:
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
for v in ['Qualified', 'Near misses', 'New / dropped', 'Funnel', 'Sectors', 'Ticker']:
    at = boot(v, q_t if v == 'Ticker' else None)
    labels = [e.label for e in at.expander]
    check(f'"{v}" has a How-it-works box', any(lbl.startswith('ℹ️ How') for lbl in labels))

print(f'\n{sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
