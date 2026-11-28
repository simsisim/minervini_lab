"""
minervini_lab — Trend Template qualifier explorer.

    streamlit run app.py

Reads only what run_qualifier.py wrote to results/ (plus one ticker's price
file for the Ticker view). Click a row in any table to open that ticker.
"""
from __future__ import annotations

from functools import partial

import pandas as pd
import streamlit as st

import config
from sepa import explore as ex
from sepa import data as sdata
from sepa import filters as flt
from sepa import recipe_ui as rui
from sepa import recipe_history as rh
from sepa import recipes as rc
from sepa import rsline
from sepa import tradingview as tv
from sepa import vcp as svcp

st.set_page_config(page_title='Minervini lab', layout='wide')

# Widget state is deleted by Streamlit in any run where the widget is not drawn
# (e.g. the filter panel or the recipe editor while the Ticker view is open).
# Re-assigning the keys at the top of every run keeps them (documented
# workaround), so switching views never loses filters or recipe edits.
_PERSIST = ('rc_', 'rb_', 'sel_', 'f_', 'custslider_', 'rcp_', 'rs_bench', 'qp_', 'vcp_')
_NOT_SETTABLE = ('_del', '_add', '_clear')  # buttons: cannot be set via session state
for _k in list(st.session_state.keys()):
    if (str(_k).startswith(_PERSIST) and not str(_k).endswith(_NOT_SETTABLE)
            and _k != 'rcp_add_block'):
        st.session_state[_k] = st.session_state[_k]

VIEWS = ['Qualified', 'Near misses', 'New / dropped', 'VCP recipes', 'Funnel', 'Sectors',
         'Ticker']


# ------------------------------------------------------------ cached io ----
@st.cache_data
def _runs():
    return ex.available_runs()


@st.cache_data
def _run(date, profile):
    return ex.load_run(date, profile)


@st.cache_data
def _funnel(date, profile):
    return ex.load_funnel(date, profile)


@st.cache_data
def _mask(profile):
    return ex.load_mask(profile)


@st.cache_data
def _bench(symbol):
    return rsline.benchmark_frame(symbol)


@st.cache_data
def _ticker_frame(ticker, profile, date):
    return ex.ticker_frame(ticker, profile, date)


@st.cache_resource(max_entries=4)
def _recipe_matrices(date, profile, source):
    """Price matrices for a recipe's input (qualified ≈ 7 s, universe ≈ 1 min)."""
    r = ex.load_run(date, profile)
    tickers = (r.index[r['qualified']] if source == 'qualified'
               else r.index[r['status'] != 'stale']).tolist()
    return sdata.load_matrices(tickers, verbose=False)


@st.cache_data(max_entries=32)
def _recipe_eval(recipe_json, date, profile, source):
    import json
    r = ex.load_run(date, profile)
    recipe = json.loads(recipe_json)
    ctx = rc.Context(_recipe_matrices(date, profile, source), date, r[['rs', 'market_cap']],
                     recipe.get('benchmark') or config.RS_BENCHMARK)
    return rc.evaluate(recipe, ctx)


def _hist_file_stamp(name, profile):
    f = rh.hist_dir(profile) / f'{rc._slug(name)}.parquet'
    return f.stat().st_mtime if f.exists() else 0


@st.cache_data(max_entries=32)
def _recipe_hist(name, profile, _stamp):
    """(history frame, is current) — `_stamp` = file mtime, so a new daily
    run is picked up without restarting the app."""
    h, meta = rh.load(name, profile)
    if h is None:
        return None, False
    return h, meta.get('fingerprint') == rh.fingerprint(rc.load(name))


def recipe_hist(name):
    return _recipe_hist(name, profile, _hist_file_stamp(name, profile))


@st.cache_data(max_entries=64)
def _recipe_eval_subset(recipe_json, date, profile, tickers):
    """A recipe on some of the qualified tickers only (those left after the
    Filters panel) — prices come from the cached qualified matrices."""
    import json
    recipe = json.loads(recipe_json)
    m = _recipe_matrices(date, profile, 'qualified')
    cols = [t for t in tickers if t in m['close'].columns]
    sub = {k: m[k][cols] for k in ('open', 'high', 'low', 'close', 'volume')}
    r = ex.load_run(date, profile)
    return rc.evaluate(recipe, rc.Context(sub, date, r[['rs', 'market_cap']],
                                          recipe.get('benchmark') or config.RS_BENCHMARK))


@st.cache_data(max_entries=64)
def _recipe_eval_one(recipe_json, ticker, date, profile):
    import json
    r = ex.load_run(date, profile)
    d = sdata.load_matrices([ticker], verbose=False)
    if d['close'].empty:
        return None
    return rc.evaluate(json.loads(recipe_json), rc.Context(d, date, r[['rs', 'market_cap']]))


# --------------------------------------------------------------- helpers ----
def _open_ticker(table_key: str, tickers: list):
    """Row-click callback: remember the ticker and switch to the Ticker view."""
    rows = st.session_state[table_key].selection.rows
    if rows:
        st.session_state.ticker = tickers[rows[0]]
        st.session_state.view = 'Ticker'


def _color_margin(v):
    if pd.isna(v):
        return ''
    return f'color: {ex.GREEN}' if v > 0 else f'color: {ex.RED}'


def table(df: pd.DataFrame, key: str, margin_cols=(), fmt=None, height=None):
    """Clickable table; `df` index = ticker."""
    shown = df.reset_index()
    sty = shown.style
    if margin_cols:
        sty = sty.map(_color_margin, subset=[c for c in margin_cols if c in shown.columns])
    sty = sty.format(fmt or {}, na_rep='—')
    st.dataframe(sty, key=key, on_select=partial(_open_ticker, key, shown.iloc[:, 0].tolist()),
                 selection_mode='single-row', hide_index=True,
                 use_container_width=True, height=height)


def num_fmt(cols, digits=1):
    return {c: f'{{:.{digits}f}}' for c in cols}



@st.cache_data
def _universe_size():
    return len(sdata.load_universe())


def how_built(title: str, lines: list):
    """Collapsed info box, one grey italic line per rule (as in dashboard-screener)."""
    with st.expander(title):
        for line in lines:
            st.markdown(f'<div style="color:gray;font-style:italic;'
                        f'margin-bottom:0.4rem">{line}</div>', unsafe_allow_html=True)


def export_row(tickers, name: str, key: str):
    """Download buttons for a ticker list: TradingView .txt (flat / by
    industry / by sector) and CSV. Rows come from `run` (exchange, sector,
    industry and every computed column)."""
    rows = run.loc[[t for t in tickers if t in run.index]]
    if rows.empty:
        return
    slug = ''.join(ch if ch.isalnum() else '_' for ch in name).strip('_').lower()
    base = f'minervini_{slug}_{date}'
    title = f'{name} — {date}'
    c = st.columns(4)
    c[0].download_button('⭳ TradingView .txt', tv.watchlist(rows, title).encode(),
                         file_name=f'{base}.txt', mime='text/plain', key=f'{key}_tv',
                         help=TV_HELP, use_container_width=True)
    c[1].download_button('⭳ TradingView .txt (by industry)',
                         tv.by_group(rows, 'industry').encode(),
                         file_name=f'{base}_by_industry.txt', mime='text/plain',
                         key=f'{key}_tvi', help=TV_GROUP_HELP, use_container_width=True)
    c[2].download_button('⭳ TradingView .txt (by sector)',
                         tv.by_group(rows, 'sector').encode(),
                         file_name=f'{base}_by_sector.txt', mime='text/plain',
                         key=f'{key}_tvs', help=TV_GROUP_HELP, use_container_width=True)
    c[3].download_button('Download CSV', rows.round(3).to_csv().encode(),
                         file_name=f'{base}.csv', key=f'{key}_csv', use_container_width=True)
    if len(rows) > tv.TV_LIMIT:
        st.caption(f'⚠ {len(rows)} names — TradingView imports at most {tv.TV_LIMIT} '
                   'per list; split the file or narrow the filters.')


TV_HELP = ('EXCHANGE:SYMBOL, comma-separated, with a ###title line — '
           'paste-ready for TradingView “Upload list…” (max 1000 names).')
TV_GROUP_HELP = ('EXCHANGE:SYMBOL with one ###section per industry / sector, '
                 'largest first — paste-ready for TradingView “Upload list…”.')

# --------------------------------------------------------------- sidebar ----
runs = _runs()
st.sidebar.title('Minervini lab')
if runs.empty:
    st.warning('No results yet. Run `python3 run_qualifier.py` first.')
    st.stop()

profiles = sorted(runs['profile'].unique(), key=lambda p: (p != config.DEFAULT_PROFILE, p))
profile = st.sidebar.selectbox('Profile', profiles)
dates = runs.loc[runs['profile'] == profile, 'date'].tolist()
date = st.sidebar.selectbox('Bar date', dates, help='The bar evaluated (results/<date>/).')

run = _run(date, profile)
mlab = ex.margin_labels(profile)
clab = ex.criterion_labels(profile)

st.sidebar.divider()
st.sidebar.text_input('Ticker', key='ticker', placeholder='e.g. NVDA',
                      on_change=lambda: st.session_state.update(view='Ticker'))


# ---------------------------------------------------------- filter panel ----
# Ported 1:1 from dashboard-screener's Screener grid (rows 1-4) + a row of
# simple extras; no Advanced filters, no Combine screens. One shared state for
# every view that lists tickers.
for _k in flt.SPEC_BY_KEY:
    st.session_state.setdefault(f'sel_{_k}', 'All')
for _k in (*flt.MULTI, 'index'):
    st.session_state.setdefault(f'f_{_k}', [])


def _reset_filters():
    for k in flt.SPEC_BY_KEY:
        st.session_state[f'sel_{k}'] = 'All'
    for k in (*flt.MULTI, 'index'):
        st.session_state[f'f_{k}'] = []


def _thresh_widget(key: str):
    label, _col, fam = flt.SPEC_BY_KEY[key]
    options = [lbl for lbl, _rng in flt.THRESHOLD_FAMILIES[fam]] + ['Custom…']
    if st.selectbox(label, options, key=f'sel_{key}') == 'Custom…':
        lo, hi, step = flt.CUSTOM_RANGE[fam]
        st.session_state.setdefault(f'custslider_{key}', (lo, hi))
        st.slider(f'{label} range', lo, hi, step=step, key=f'custslider_{key}')


def _selections() -> dict:
    out = {}
    for k, (_l, _c, fam) in flt.SPEC_BY_KEY.items():
        v = st.session_state[f'sel_{k}']
        if v == 'Custom…':
            lo, hi, _step = flt.CUSTOM_RANGE[fam]
            v = ('custom', *st.session_state.get(f'custslider_{k}', (lo, hi)))
        out[k] = v
    return out


def filter_panel(df: pd.DataFrame) -> pd.Series:
    """Draw the grid, return the boolean mask over `df` (index = ticker)."""
    with st.expander('Filters', expanded=True):
        c = st.columns(5)
        with c[0]:
            _thresh_widget('mktcap')
        c[1].multiselect('Sector', sorted(df['sector'].dropna().unique()), key='f_sector')
        c[2].multiselect('Industry Group', sorted(df['industry'].dropna().unique()),
                         key='f_industry')
        with c[3]:
            _thresh_widget('price')
        with c[4]:
            _thresh_widget('vs10')
        for row in (flt.ROW2, flt.ROW3):
            for col, k in zip(st.columns(5), row):
                with col:
                    _thresh_widget(k)
        c = st.columns(5)
        for col, k in zip(c, flt.ROW4):
            with col:
                _thresh_widget(k)
        c[2].multiselect('Exchange', sorted(df['exchange'].dropna().unique())
                         if 'exchange' in df else [], key='f_exchange')
        c[3].multiselect('Index membership', flt.index_choices(df), key='f_index')
        c[4].button('Reset filters', on_click=_reset_filters, use_container_width=True)
        for col, k in zip(st.columns(5), flt.ROW5):
            with col:
                _thresh_widget(k)
    sel = _selections()
    multi = {k: st.session_state[f'f_{k}'] for k in flt.MULTI}
    idx = st.session_state['f_index']
    missing = [flt.SPEC_BY_KEY[k][0] for k, v in sel.items()
               if v != 'All' and flt.SPEC_BY_KEY[k][1] not in df.columns]
    if missing:
        st.warning(f'This run has no data for: {", ".join(missing)} — '
                   f're-run `run_qualifier.py --as-of {date}`.')
    n = flt.active_count(sel, multi, idx)
    m = flt.build_mask(df, sel, multi, idx)
    if n:
        st.caption(f'{n} filter(s) active — {int(m.sum())} of {len(df)} tickers in the universe pass.')
    return m


def pick_recipes(tickers: list):
    """Dashboard-style 'Pick screens → Combine' for recipes, on `tickers`
    (what is left after the Filters panel). Returns (mask, hits, include, expr)
    or None when nothing is picked."""
    import json as _json
    cats = rc.categories()
    names = {n for v in cats.values() for n in v}
    for k in [k for k in st.session_state if str(k).startswith(('qp_inc_', 'qp_exc_'))]:
        st.session_state[k] = [x for x in (st.session_state[k] or []) if x in names]
    if st.session_state.get('qp_cat') not in cats:
        st.session_state['qp_cat'] = next(iter(cats))
    st.session_state.setdefault('qp_as', 'Include')
    st.session_state.setdefault('qp_mode', 'All (AND)')

    st.markdown('**1&nbsp;&nbsp;Pick recipes** — run on the tickers left after the Filters')
    with st.container(border=True):
        a, b = st.columns([1, 2])
        cat = a.radio('Category', list(cats), key='qp_cat', horizontal=True)
        pick_as = a.radio('Clicking a recipe adds it to', ['Include', 'Exclude (NOT)'],
                          key='qp_as', horizontal=True)
        pref = 'qp_inc_' if pick_as == 'Include' else 'qp_exc_'
        b.pills(f'Recipes in {cat}' + ('' if pick_as == 'Include' else ' — excluding'),
                cats[cat], selection_mode='multi', key=pref + cat,
                help='Built and edited in the VCP recipes view. Click again to remove.')
    include = [x for c in cats for x in st.session_state.get('qp_inc_' + c) or []]
    exclude = [x for c in cats for x in st.session_state.get('qp_exc_' + c) or []]

    def _clear():
        for k in [k for k in st.session_state if str(k).startswith(('qp_inc_', 'qp_exc_'))]:
            st.session_state[k] = []

    st.markdown('**2&nbsp;&nbsp;Combine**')
    with st.container(border=True):
        if not (include or exclude):
            st.caption('No recipe picked — the table shows every ticker left after the Filters.')
            return None
        st.session_state.setdefault('qp_days', 1)
        days = st.slider('Flagged within the last N bars', 1, 20, key='qp_days',
                         help='1 = flagged on this bar (live). N > 1 uses the recipe history '
                              'written by daily.py: a stock counts if the recipe flagged it on '
                              'any of the last N bars (while it was qualified).')
        hits = pd.DataFrame(index=pd.Index(tickers, name='ticker'))
        recent = {}                      # name -> flagged_within frame (N > 1 only)
        details = {}                     # detector recipes: footprint / pivot per ticker
        no_hist = []
        with st.spinner('Evaluating recipes…'):
            for n in dict.fromkeys(include + exclude):
                rj = _json.dumps(rc.clean(rc.load(n)), sort_keys=True)
                res = _recipe_eval_subset(rj, date, profile, tuple(tickers))
                if 'footprint' in res:                    # contraction detector recipe
                    details[n] = res[['footprint', 'pivot', 'pct_to_pivot']]
                today = res['pass'].reindex(hits.index, fill_value=False).astype(bool)
                h, current = recipe_hist(n) if days > 1 else (None, False)
                if days > 1 and h is not None and current and pd.Timestamp(date) in h.index:
                    fw = rh.flagged_within(h, date, days).reindex(hits.index)
                    recent[n] = fw
                    hits[n] = fw['days_flagged'].fillna(0).gt(0) | today
                else:
                    if days > 1:
                        no_hist.append(n)
                    hits[n] = today
        if no_hist:
            st.warning('No up-to-date history for ' + ', '.join(f'`{n}`' for n in no_hist)
                       + f' on {date} — using this bar only. Run `python3 daily.py'
                       + (f' --as-of {date}' if date != ex.available_runs()['date'].iloc[0] else '')
                       + '` to build it.')
        mode = st.session_state['qp_mode']
        if include:
            inc = hits[include]
            m = inc.all(axis=1) if mode.startswith('All') else inc.any(axis=1)
        else:
            m = pd.Series(True, index=hits.index)
        for n in exclude:
            m &= ~hits[n]
        c1, c2 = st.columns([4, 1])
        c2.radio('Match', ['All (AND)', 'Any (OR)'], key='qp_mode', disabled=len(include) < 2)
        join = ' · AND · ' if mode.startswith('All') else ' · OR · '
        expr = join.join(f'`{n}` ({int(hits[n].sum())})' for n in include)
        if exclude:
            expr += (' · ' if expr else '') + ' · '.join(f'NOT `{n}` ({int(hits[n].sum())})'
                                                       for n in exclude)
        c1.markdown(expr)
        c1.markdown(f'→ **{int(m.sum())}** of {len(tickers)} tickers')
        c1.button('Clear all recipes', key='qp_clear', on_click=_clear)
    return m, hits, include, expr, recent, days, details


PANEL_MASK = None


def filtered(df: pd.DataFrame) -> pd.DataFrame:
    """Rows of `df` whose ticker passes the filter panel (index = ticker,
    or a 'ticker' column)."""
    if PANEL_MASK is None:
        return df
    keep = PANEL_MASK[PANEL_MASK].index
    tick = df['ticker'] if 'ticker' in df.columns else df.index.to_series()
    return df[tick.isin(keep).to_numpy()]


st.session_state.setdefault('view', 'Qualified')
view = st.radio('View', VIEWS, key='view', horizontal=True, label_visibility='collapsed')

live = run[run['status'] != 'stale']
n_q = int(run['qualified'].sum())
st.caption(f'**{date}** · profile **{profile}** · {len(live)} tickers with a bar · '
           f'**{n_q} qualified** · {int(run["new"].sum())} new · '
           f'{int(live["dropped"].sum())} dropped · '
           f'{int((live["count"] == 7).sum())} near misses · '
           f'{int((run["status"] == "stale").sum())} stale')

mask = _mask(profile)
if mask is not None and mask.index.max() < pd.Timestamp(date):
    st.info(f'History file ends {mask.index.max():%Y-%m-%d}, before {date} — '
            f'history-based views stop there. Re-run `run_qualifier.py --as-of {date}`.')



def how_it_works(view: str):
    p = config.PROFILES[profile]
    n_univ = _universe_size()
    st_counts = run['status'].value_counts()
    universe = (f'<b>Universe</b> — <code>tradingview_universe.csv</code> from downloadData_v1, '
                f'<b>no pre-filter</b> (no market-cap, price or volume cut): {n_univ} tickers; '
                f'{n_univ - len(run)} have no daily price file → {len(run)} screened. On {date}: '
                f'{st_counts.get("ok", 0)} with full history, '
                f'{st_counts.get("short_history", 0)} too short (&lt; {config.BARS_52W} bars — the '
                f'52-week and RS criteria cannot be computed), {st_counts.get("stale", 0)} without a '
                f'bar that day (left out of the template <i>and</i> of the RS ranking)')
    rules = '; '.join(f'{k}. {v}' for k, v in clab.items())
    rs = ('<b>RS</b> — IBD-style: 0.4×3-month + 0.2×6-month + 0.2×9-month + 0.2×12-month '
          'return, ranked 0–100 across every ticker with a bar that day')
    filters = ('<b>Filters panel</b> — ANDed on top (same options as dashboard-screener’s '
               'Screener grid). A blank value never passes an active filter')
    export = ('<b>Export</b> — TradingView .txt = EXCHANGE:SYMBOL, comma-separated, ready for '
              '“Upload list…” (max 1000 names); “by industry / sector” adds one ###section per '
              'group. CSV = every column of the run for those tickers')
    data_src = (f'<b>Data</b> — <code>results/{date}/qualifier_{profile}.csv</code>, written by '
                f'<code>run_qualifier.py --as-of {date}</code>. Re-run it to refresh')
    texts = {
        'Qualified': ('ℹ️ How the Qualified list is built', [
            universe,
            f'<b>Trend Template</b>, profile <b>{profile}</b> — all {p["min_pass"]} must pass: {rules}',
            rs,
            '<b>Margins</b> — distance from each threshold in % (RS: points). Green = passes with '
            'room; a value near 0 = only just passes and may drop out on a small move',
            '<b>days / since</b> — how many bars in a row the ticker has passed all 8, counted on '
            'its own bars up to this date',
            filters,
            '<b>Pick recipes → Combine</b> — after the Filters, pick recipes (built and edited in '
            'the VCP recipes view) as Include or Exclude (NOT); Match = All (AND) or Any (OR). '
            'Recipes run only on the tickers left after the Filters. The table gets a ✓ column '
            'per included recipe, so with Any (OR) you see which recipe flagged which stock',
            '<b>Flagged within the last N bars</b> — N = 1: this bar only. N &gt; 1: from the '
            'recipe history (<code>daily.py</code>): each saved recipe evaluated on every past '
            'bar on that bar’s qualified list; columns show “k/N” days flagged and the last '
            'flagged date. A one-day dip no longer removes a stock',
            export, data_src]),
        'Near misses': ('ℹ️ How Near misses are built', [
            universe,
            f'<b>Near miss</b> — full history and exactly {p["min_pass"] - 1} of {p["min_pass"]} '
            f'criteria passing: {rules}',
            '<b>missing by</b> — the failing criterion’s margin (negative = how far it is from '
            'passing). Sorted closest first: the top rows need the smallest move to qualify',
            'The line above the table counts which criterion blocks them most often',
            filters, export, data_src]),
        'New / dropped': ('ℹ️ How New / dropped is built', [
            '<b>Source</b> — the history file <code>results/history/mask_'
            f'{profile}.parquet</code>: all 8 criteria evaluated with the same rules on every '
            'date since 2020 (each date’s RS ranks that date’s tickers)',
            '<b>Entered</b> — qualified on that bar but not on the ticker’s previous bar. '
            '<b>Exited</b> — the reverse. A ticker with no bar that day produces no event '
            '(late data is not counted as a drop)',
            f'<b>RS / count / failing now</b> — as of {date}, so a name that entered 3 bars ago '
            'may already have left again',
            '<b>Streak chart</b> — how long the current qualifiers have been in the template',
            filters, export]),
        'VCP recipes': ('ℹ️ How VCP recipes work', [
            '<b>Step 2 of the pipeline</b> — input = the Trend Template qualified list of '
            f'{date} (or the whole universe), narrowed by the Filters panel',
            '<b>Recipe</b> — named blocks of conditions, TrendSpider-style. A block is “All of the '
            'following” (AND) or “Any of the following” (OR) and can be switched off; every '
            'switched-on block must pass. A condition compares an indicator (Close, SMA, Range '
            'High/Low = highest high / lowest low of n bars, Volume SMA, …) on daily (D) or weekly '
            '(W, week ending Friday, current week partial) bars, N candles ago, with another '
            'indicator or a value. “within ±x%” = |left − right| ≤ x% of right',
            '<b>RS / Market cap</b> — RS = the lab’s RS percentile (step 1); market cap = today’s '
            'universe file (not historical). TrendSpider’s “RP yearly vs SPX500” is a different '
            'measure',
            '<b>Built-in recipes</b> are read-only (<code>recipes/</code>): edit freely, then '
            '<b>Save as</b> to keep a copy in <code>my_recipes/</code>',
            '<b>Not a VCP detector</b> — these recipes never measure the contractions themselves; '
            'they flag stocks for <i>you</i> to look at (notes/vcp.md). Results change a lot with '
            'the parameters: the block counts show which block removes most names',
            '<b>Ticker view</b> shows every condition of the current recipe with its values — why '
            'a stock passed or not', export]),
        'Funnel': ('ℹ️ How the Funnel is built', [
            universe,
            '<b>alone</b> — tickers passing that criterion by itself; <b>cumulative</b> — passing '
            'it and every criterion above it, in the book’s order',
            '<b>Qualified over time</b> — the same rules applied to every past date. The universe '
            'is today’s file, so stocks that were delisted since are missing (survivorship): '
            'older counts are slightly low',
            '<b>% passing each criterion</b> — share of tickers with a bar that day',
            'The Filters panel is not applied here']),
        'Sectors': ('ℹ️ How Sectors are built', [
            universe,
            '<b>Sector / industry</b> — from the universe file. <b>tickers</b> = with a bar on the '
            'date; <b>share %</b> = qualified ÷ tickers; <b>near_miss_7of8</b> = 7 of 8 passing',
            'Minervini looks for leaders in groups: many qualifiers <i>and</i> a high share',
            'The Filters panel is not applied here (shares need the whole universe)', export]),
        'Ticker': ('ℹ️ How the Ticker view works', [
            '<b>RS line</b> — the stock’s close ÷ the benchmark’s close (S&amp;P 500 = ^GSPC or '
            'Nasdaq 100 = ^NDX), day by day. Not the RS percentile: the line compares this stock '
            'with the index over time. Minervini: it should trend up and ideally make a new high '
            'as the stock leaves its base — often <i>before</i> the price does (big blue dots). '
            '52-week = 252 bars; “above its 50-day average” = RS line vs its own 50-bar SMA',
            f'<b>Checklist</b> — the {p["min_pass"]} criteria for {date}: value (%, RS = '
            'percentile) and margin = distance from the threshold',
            '<b>Chart</b> — daily candles, simple moving averages of the close (50 / 150 / 200); '
            'dotted lines = today’s criterion 6 and 7 levels (from the 52-week low / high of the '
            'close)',
            '<b>Bottom strip</b> — each criterion per day from the history file (green = pass), '
            'top row = criterion 8: shows when the stock entered the template and what it failed '
            'before',
            '<b>VCP detector</b> — swings from a percentage zig-zag (moves smaller than the '
            'preset’s % are ignored); every swing high that later highs do not clearly exceed is '
            'one possible base start, and the reading that fits best is shown. Contractions = '
            'swing high → next swing low (orange, T1 −25% …), pivot = high of the last '
            'contraction (dashed), base = shaded. Footprint as Minervini writes it: weeks, '
            'deepest/last %, number of contractions. A translation of his description into '
            'rules — check it against the chart']),
    }
    title, lines = texts[view]
    how_built(title, lines)

margin_cols = list(mlab.values())
how_it_works(view)
if view in ('Qualified', 'Near misses', 'New / dropped', 'VCP recipes'):
    PANEL_MASK = filter_panel(run)

# ------------------------------------------------------------- 2.1 table ----
if view == 'Qualified':
    df = filtered(run[run['qualified']])
    n_filt = len(df)
    picked = pick_recipes(df.index.tolist())
    if picked is not None:
        pmask, phits, pinc, _expr, precent, pdays, pdetails = picked
        df = df[pmask.reindex(df.index, fill_value=False).to_numpy()]
    cols = ['description', 'sector', 'industry', 'rs', 'streak_days', 'qualified_since',
            'close', 'v6_above_52w_low', 'v7_from_52w_high', *mlab]
    extra = [c for c in ('rsi14', 'adr20_pct', 'atr14_pct', 'adv50_dollar') if c in df.columns]
    cols += extra
    out = df[cols].rename(columns={**mlab, 'rs': 'RS', 'streak_days': 'days',
                                   'qualified_since': 'since',
                                   'v6_above_52w_low': '% above 52w low',
                                   'v7_from_52w_high': '% from 52w high',
                                   'rsi14': 'RSI', 'adr20_pct': 'ADR %', 'atr14_pct': 'ATR %',
                                   'adv50_dollar': 'ADV $M'})
    if 'ADV $M' in out:
        out['ADV $M'] = out['ADV $M'] / 1e6
    out['since'] = out['since'].dt.strftime('%Y-%m-%d')
    if picked is not None:
        for n in reversed(pinc):               # one column per included recipe
            if n in precent:                   # N > 1: days flagged k/N + last flagged
                fw = precent[n].reindex(out.index)
                out.insert(4, f'{n} · last',
                           fw['last_flagged'].dt.strftime('%m-%d').fillna(''))
                out.insert(4, n, fw['days_flagged'].fillna(0).astype(int)
                           .map(lambda k: f'{k}/{pdays}' if k else ''))
            else:
                out.insert(4, n, phits[n].reindex(out.index).map({True: '✓', False: ''}))
            if n in pdetails:                  # detector: footprint + distance to pivot
                dd = pdetails[n].reindex(out.index)
                pre = rc.load(n)['preset']
                out.insert(5, f'{pre} to pivot %', dd['pct_to_pivot'].round(1))
                out.insert(5, f'{pre} footprint', dd['footprint'].fillna(''))
    st.subheader(f'Qualified — {len(out)}' + (f' of {n_q}' if len(out) != n_q else ''))
    steps = [f'{n_q} qualified']
    if n_filt != n_q:
        steps.append(f'{n_filt} after Filters')
    if picked is not None:
        steps.append(f'{len(out)} after recipes')
    if len(steps) > 1:
        st.caption(' → '.join(steps))
    st.caption('Margins = distance to each threshold (green: passes with room). '
               'Small margins = barely qualified. Click a row to open the ticker.')
    table(out, 'tbl_qualified', margin_cols,
          fmt=num_fmt(['RS', 'close', '% above 52w low', '% from 52w high', *margin_cols,
                       *[c for c in ('RSI', 'ADR %', 'ATR %', 'ADV $M') if c in out]]),
          height=640)
    export_row(out.index.tolist(), f'Qualified {profile}' + (
        ' ' + ' & '.join(pinc) if picked is not None and pinc else ''), 'ex_q')

# ------------------------------------------------------- 2.2 near misses ----
elif view == 'Near misses':
    nm = filtered(ex.near_misses(run, profile))
    out = nm[['description', 'sector', 'industry', 'rs', 'fails', 'fail_margin', 'close', *mlab]]
    out = out.rename(columns={**mlab, 'rs': 'RS', 'fails': 'failing criterion',
                              'fail_margin': 'missing by'})
    st.subheader(f'Near misses (7 of 8) — {len(out)}')
    st.caption('Sorted by how close the failing criterion is to passing.')
    by = out['failing criterion'].value_counts()
    st.write(' · '.join(f'{k}: **{v}**' for k, v in by.items()))
    table(out, 'tbl_near', ['missing by', *margin_cols],
          fmt=num_fmt(['RS', 'missing by', 'close', *margin_cols]), height=600)
    export_row(out.index.tolist(), f'Near misses {profile}', 'ex_nm')

# ----------------------------------------------------- 2.3 new / dropped ----
elif view == 'New / dropped':
    if mask is None:
        st.warning('No history file.')
    else:
        days = st.slider('Last N bars', 1, 20, 5)
        ev = ex.events(mask, date, days)
        ev = ev.join(run[['description', 'sector', 'industry', 'rs', 'count', 'failing',
                          'streak_days']], on='ticker')
        ev = filtered(ev)
        ev['date'] = ev['date'].dt.strftime('%Y-%m-%d')
        c1, c2 = st.columns(2)
        for col, kind, title in ((c1, 'entered', 'Entered'), (c2, 'exited', 'Exited')):
            sub = ev[ev['event'] == kind].drop(columns='event').set_index('ticker')
            sub = sub.rename(columns={'rs': f'RS ({date})', 'count': f'count ({date})',
                                      'failing': 'failing now', 'streak_days': 'days'})
            with col:
                st.subheader(f'{title} — {len(sub)}')
                table(sub, f'tbl_{kind}', fmt=num_fmt([f'RS ({date})']), height=520)
                export_row(list(dict.fromkeys(sub.index)), f'{title} last {days} bars',
                           f'ex_{kind}')
        st.divider()
        st.subheader('Streak length of current qualifiers')
        q_ = filtered(run[run['qualified']])
        bins = pd.cut(q_['streak_days'], [0, 1, 5, 21, 63, 126, 10_000],
                      labels=['new (1)', '2–5', '6–21', '22–63', '64–126', '>126'])
        st.bar_chart(bins.value_counts().sort_index())
        st.caption('Fresh qualifiers (short streak) vs stocks long in the template.')

# -------------------------------------------------------- 3.B recipes ----
elif view == 'VCP recipes':
    all_names = [n for names in rc.categories().values() for n in names]
    if 'rcp_struct' not in st.session_state:
        st.session_state['rcp_sel'] = rc.DEFAULT
        rui.load_into_state(rc.load(rc.DEFAULT))
    if st.session_state.get('rcp_sel') not in all_names:
        st.session_state['rcp_sel'] = rc.DEFAULT

    def _rcp_select():
        rui.load_into_state(rc.load(st.session_state['rcp_sel']))

    def _rcp_save_as():
        name = st.session_state.get('rcp_saveas', '').strip()
        if not name:
            st.session_state['rcp_flash'] = ('error', 'Type a name first.')
            return
        try:
            r = rui.current()
            r['name'] = name
            rc.save(r)
        except ValueError as e:
            st.session_state['rcp_flash'] = ('error', str(e))
            return
        st.session_state['rcp_sel'] = name
        rui.load_into_state(rc.load(name))
        st.session_state['rcp_saveas'] = ''
        st.session_state['rcp_flash'] = ('success', f'saved my_recipes/ — {name}')

    def _rcp_save():
        rc.save(rui.current())
        st.session_state['rcp_flash'] = ('success', 'saved')

    def _rcp_delete():
        rc.delete(st.session_state['rcp_sel'])
        st.session_state['rcp_sel'] = rc.DEFAULT
        _rcp_select()

    top = st.columns([3, 1.4, 2, 1, 1, 1])
    _cat_of = {n: c for c, names in rc.categories().items() for n in names}
    top[0].selectbox('Recipe', all_names, key='rcp_sel', on_change=_rcp_select,
                     format_func=lambda n: f'{"🔒 " if rc.is_builtin(n) else ""}{_cat_of.get(n, "")} · {n}')
    source = top[1].radio('Input', ['qualified', 'universe'], key='rcp_source',
                          format_func={'qualified': 'Qualified (step 1)',
                                       'universe': 'Whole universe (~1 min)'}.get)
    name = st.session_state['rcp_struct']['name']
    builtin = rc.is_builtin(name)
    cur = rui.current()
    saved = rc.clean(rc.load(name))
    dirty = rc.clean(cur) != saved
    top[2].text_input('Save as', key='rcp_saveas', placeholder='new recipe name')
    top[3].button('Save as', on_click=_rcp_save_as, use_container_width=True,
                  disabled=rc.is_detector(cur), help='detector presets live in config.py')
    top[4].button('Save', on_click=_rcp_save, disabled=builtin or not dirty,
                  use_container_width=True, help='built-in recipes: use Save as')
    top[5].button('Revert', on_click=_rcp_select, disabled=not dirty, use_container_width=True)
    if not builtin:
        st.button('Delete this recipe', on_click=_rcp_delete)
    fl = st.session_state.pop('rcp_flash', None)
    if fl:
        getattr(st, fl[0])(fl[1])
    if cur.get('description'):
        st.caption(cur['description'])
    detector = rc.is_detector(cur)
    if detector:
        pp = config.VCP_PRESETS[cur['preset']]
        st.info(f'**Contraction detector** — preset `{cur["preset"]}` (settings in '
                '`config.VCP_PRESETS`, not editable here). Open a ticker to see its swings, '
                'contractions and pivot on the chart.')
        st.caption(' · '.join(f'{k} {v}' for k, v in pp.items()))
    else:
        with st.expander('Edit conditions' + (' — edited, not saved' if dirty else ''),
                         expanded=dirty):
            rui.editor('🔒 Built-in recipe: changes apply now; use “Save as” to keep them.'
                       if builtin else '')

    import json as _json
    with st.spinner('Evaluating…'):
        res_all = _recipe_eval(_json.dumps(rc.clean(cur), sort_keys=True), date, profile, source)
    res = filtered(res_all)
    st.subheader(f'{name} — {int(res["pass"].sum())} pass'
                 + (' (edited)' if dirty else ''))
    cnt = rc.block_counts(cur, res)
    c1, c2 = st.columns([2, 3])
    c1.dataframe(cnt, hide_index=True, use_container_width=True)
    c1.caption('alone = passing that block by itself; cumulative = passing it and every '
               'block above it.')
    on_blocks = [i for i, b in enumerate(cur['blocks']) if b.get('enabled', True)]
    show_near = c2.toggle('Also show tickers failing exactly one block', key='rcp_near')
    nfail = (~res[[f'b{i}' for i in on_blocks]]).sum(axis=1) if on_blocks else 0
    pick = res[res['pass'] | ((nfail == 1) if show_near else False)]
    tbl = run.loc[pick.index, ['description', 'sector', 'industry', 'rs', 'close']].copy()
    for i, b in enumerate(cur['blocks']):
        tbl[b['name']] = pick[f'b{i}'].map({True: '✅', False: '❌'})
    if show_near:
        tbl.insert(0, 'result', pick['pass'].map({True: 'pass', False: 'fails 1'}))
    if detector:
        tbl['footprint'] = pick['footprint']
        tbl['pivot'] = pick['pivot']
        tbl['to pivot %'] = pick['pct_to_pivot']
    tbl = tbl.rename(columns={'rs': 'RS'}).sort_values('RS', ascending=False)
    with c2:
        table(tbl, 'tbl_recipe', fmt=num_fmt(['RS', 'close', 'pivot', 'to pivot %']), height=420)
    export_row(tbl.index[pick.loc[tbl.index, 'pass']].tolist(), name, 'ex_rcp')

# ------------------------------------------------------------ 2.4 funnel ----
elif view == 'Funnel':
    fun = _funnel(date, profile)
    c1, c2 = st.columns([1, 1])
    with c1:
        st.subheader('Funnel')
        st.caption('“alone” = passing that criterion by itself; '
                   '“cumulative” = passing it and every one above.')
        st.dataframe(fun, hide_index=True, use_container_width=True)
    with c2:
        st.subheader(' ')
        st.bar_chart(fun.set_index('step')['cumulative'], horizontal=True)
    if mask is not None:
        st.subheader('Qualified over time')
        qot = ex.qualified_over_time(mask)
        start = st.select_slider('From', options=[str(d.date()) for d in qot.index],
                                 value=str(qot.index[max(0, len(qot) - 504)].date()))
        st.plotly_chart(ex.qualified_figure(qot.loc[start:]), use_container_width=True)
        st.subheader('% of universe passing each criterion')
        st.line_chart(ex.criterion_pass_over_time(mask, profile).loc[start:])

# ----------------------------------------------------------- 2.5 sectors ----
elif view == 'Sectors':
    grp = ex.by_group(run, 'sector')
    st.subheader('Qualified by sector')
    st.caption('Minervini looks for leaders in groups: many qualifiers *and* a high share.')
    st.dataframe(grp.style.format({'share_%': '{:.1f}', 'median_rs_qualified': '{:.0f}'},
                                  na_rep='—'), use_container_width=True)
    pick = st.selectbox('Industries in sector', grp.index.tolist())
    ind_ = ex.by_group(run[run['sector'] == pick], 'industry')
    st.dataframe(ind_.style.format({'share_%': '{:.1f}', 'median_rs_qualified': '{:.0f}'},
                                   na_rep='—'), use_container_width=True)
    names = run[(run['sector'] == pick) & run['qualified']]
    out = names[['description', 'industry', 'rs', 'streak_days', *mlab]].rename(
        columns={**mlab, 'rs': 'RS', 'streak_days': 'days'}).sort_values('RS', ascending=False)
    st.subheader(f'Qualified in {pick} — {len(out)}')
    table(out, 'tbl_sector', margin_cols, fmt=num_fmt(['RS', *margin_cols]))
    export_row(out.index.tolist(), f'Qualified {pick}', 'ex_sec')

# ------------------------------------------------------------ 2.6 ticker ----
elif view == 'Ticker':
    t = (st.session_state.get('ticker') or '').strip().upper()
    if not t:
        st.info('Type a ticker in the sidebar, or click a row in any table.')
        st.stop()
    if t not in run.index:
        st.warning(f'{t} is not in the universe for {date}.')
        st.stop()
    row = run.loc[t]
    verdict = ('✅ QUALIFIED' if row['qualified'] else
               f'❌ {int(row["count"])}/8 — fails {row["failing"]}')
    st.subheader(f'{t} — {row.get("description", "")}')
    st.markdown(f'{verdict} · status **{row["status"]}** · RS **{row["rs"]:.0f}** · '
                f'{row.get("sector", "")} / {row.get("industry", "")}')
    if row['qualified']:
        st.caption(f'In the template for {int(row["streak_days"])} bars '
                   f'(since {row["qualified_since"]:%Y-%m-%d}); '
                   f'{int(row["days_qualified_252"])} of the last 252 bars.')

    c1, c2 = st.columns([1, 3])
    with c1:
        ck = ex.checklist(row, profile)
        ck['✓'] = ck['pass'].map({True: '✅', False: '❌'})
        st.dataframe(ck[['#', '✓', 'criterion', 'value', 'margin']].style
                     .map(_color_margin, subset=['margin'])
                     .format({'value': '{:.1f}', 'margin': '{:+.1f}'}, na_rep='—'),
                     hide_index=True, use_container_width=True, height=330)
        st.caption('value: % (RS: percentile). margin: distance to the threshold.')
        bench_name = st.radio('RS line vs', list(config.RS_BENCHMARKS), horizontal=True,
                              key='rs_bench')
        df = _ticker_frame(t, profile, date)
        bdf = _bench(config.RS_BENCHMARKS[bench_name])
        bdf = bdf.loc[:pd.Timestamp(date)] if bdf is not None else None
        rsf = (rsline.rs_frame(df['Close'], bdf['Close'])
               if df is not None and bdf is not None else None)
        if rsf is not None:
            sm = rsline.summary(rsf)
            if sm:
                yn = lambda b: '✅' if b else '❌'                     # noqa: E731
                pct = lambda v: '—' if v is None or pd.isna(v) else f'{v:+.1f}%'  # noqa: E731
                last_nh = (f'{sm["last_new_high"]:%Y-%m-%d} ({sm["bars_since_new_high"]} bars ago)'
                           if sm['last_new_high'] is not None else 'none in the data')
                st.markdown(
                    f'**RS line vs {bench_name}**  \n'
                    f'{yn(sm["new_high_today"])} 52-week high today'
                    + (' — **ahead of price** 🔵' if sm['lead_today'] else '') + '  \n'
                    f'last 52w high: {last_nh}  \n'
                    f'RS line {pct(sm["pct_from_rs_high"])} from its high · '
                    f'price {pct(sm["pct_from_px_high"])} from its high  \n'
                    f'trend: 1m {pct(sm["chg_1m"])} · 3m {pct(sm["chg_3m"])} · '
                    f'{yn(sm["above_sma50"])} above its 50-day average  \n'
                    f'52w highs in the last 63 bars: {sm["new_highs_63"]}'
                    + (f' · last “RS leads price”: {sm["last_lead"]:%Y-%m-%d}'
                       if sm['last_lead'] is not None else ''))
        st.divider()
        st.session_state.setdefault('vcp_preset', config.VCP_DEFAULT_PRESET)
        vpreset = st.radio('VCP detector', list(config.VCP_PRESETS), key='vcp_preset',
                           horizontal=True, help='notes/vcp.md §C — zig-zag swings, contractions, '
                                                 'pivot. Presets in config.VCP_PRESETS.')
        vres = svcp.detect(df, date, vpreset) if df is not None else None
        if vres is not None:
            pp = config.VCP_PRESETS[vpreset]
            st.markdown(('✅ **VCP found**' if vres.found else '❌ **no VCP**')
                        + f' · footprint **{vres.footprint}**'
                        + (f' · pivot **{vres.pivot:.2f}** ({vres.pct_to_pivot:+.1f}%)'
                           if vres.pivot else '')
                        + f'  \nswings: zig-zag {pp["zz_pct"]:g}%')
            ck = pd.DataFrame(vres.checks, columns=['check', 'ok', 'value'])
            ck.insert(0, '✓', ck.pop('ok').map({True: '✅', False: '❌'}))
            st.dataframe(ck, hide_index=True, use_container_width=True)
    with c2:
        bars = st.radio('Range', [126, 252, 504, 1000], index=1, horizontal=True,
                        format_func=lambda b: {126: '6m', 252: '1y', 504: '2y', 1000: '4y'}[b])
        if df is None:
            st.warning('No price file.')
        else:
            mcol = mask[t].loc[:pd.Timestamp(date)] if mask is not None and t in mask else None
            st.plotly_chart(ex.ticker_figure(df, t, profile, mcol, bars, rsf, bench_name, bdf,
                                             vres), use_container_width=True)
            if vres is not None and vres.contractions:
                cf = svcp.contractions_frame(vres)
                st.dataframe(cf.style.format({'high': '{:.2f}', 'low': '{:.2f}', 'depth %': '{:.1f}',
                                              'avg volume': '{:,.0f}'}),
                             hide_index=True, use_container_width=True)
            st.caption(f'Top: {bench_name} with its 50 / 200-day averages (dotted). '
                       'RS line = close ÷ benchmark, rescaled to 100 at the left edge. '
                       'Big blue dots: RS line at a 52-week high while the price is not '
                       '(RS leads); small dots: both at a high. Bottom strip: each criterion '
                       'per day (green = pass), top row = criterion 8.')

    # ---- the current VCP recipe, condition by condition
    if 'rcp_struct' not in st.session_state:
        st.session_state['rcp_sel'] = rc.DEFAULT
        rui.load_into_state(rc.load(rc.DEFAULT))
    import json as _json
    cur = rui.current()
    st.divider()
    st.subheader(f'VCP recipe check — {cur["name"]}')
    res1 = _recipe_eval_one(_json.dumps(rc.clean(cur), sort_keys=True), t, date, profile)
    if res1 is None or t not in res1.index:
        st.info('No price data.')
    else:
        if rc.is_detector(cur):
            ok = bool(res1.at[t, 'pass'])
            st.markdown(('✅ **passes**' if ok else '❌ **does not pass**')
                        + f' — contraction detector `{cur["preset"]}`: footprint '
                        f'{res1.at[t, "footprint"] or "—"}; see the VCP detector section above '
                        '(switch it to the same preset).')
        else:
            exp = rc.explain(cur, res1, t)
            ok = bool(res1.at[t, 'pass'])
            st.markdown(('✅ **passes**' if ok else '❌ **does not pass**') +
                        ' (change the recipe in the VCP recipes view)')
            exp['✓'] = exp['pass'].map({True: '✅', False: '❌'})
            exp['block'] = [f'{"✅" if bp else "❌"} {b} ({m})' for b, m, bp in
                            zip(exp['block'], exp['mode'], exp['block pass'])]
            st.dataframe(exp[['block', '✓', 'condition', 'left', 'right']]
                         .style.format({'left': '{:,.4g}', 'right': '{:,.4g}'}, na_rep='—'),
                         hide_index=True, use_container_width=True)

    # ---- recipe history: which recipe flagged this stock on which bar
    rows = {}
    for n in rc.builtin_names() + rc.user_names():
        h, _cur = recipe_hist(n)
        if h is not None and t in h.columns:
            rows[n] = h[t].loc[:pd.Timestamp(date)]
    if rows:
        st.subheader('Recipe history')
        st.plotly_chart(ex.recipe_history_figure(pd.DataFrame(rows)), use_container_width=True)
        st.caption('Each saved recipe on each bar (from daily.py): green = flagged, light = '
                   'qualified but not flagged, blank = not qualified that day.')
