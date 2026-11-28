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

st.set_page_config(page_title='Minervini lab', layout='wide')

VIEWS = ['Qualified', 'Near misses', 'New / dropped', 'Funnel', 'Sectors', 'Ticker']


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
def _ticker_frame(ticker, profile, date):
    return ex.ticker_frame(ticker, profile, date)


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
sectors = sorted(run['sector'].dropna().unique())
sel_sectors = st.sidebar.multiselect('Sector filter', sectors)
min_rs = st.sidebar.slider('Min RS', 0, 99, 0)
st.sidebar.divider()
st.sidebar.text_input('Ticker', key='ticker', placeholder='e.g. NVDA',
                      on_change=lambda: st.session_state.update(view='Ticker'))


def filtered(df: pd.DataFrame) -> pd.DataFrame:
    if sel_sectors:
        df = df[df['sector'].isin(sel_sectors)]
    if min_rs:
        df = df[df['rs'] >= min_rs]
    return df


st.session_state.setdefault('view', 'Qualified')
view = st.segmented_control('View', VIEWS, key='view',
                            label_visibility='collapsed') or 'Qualified'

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

margin_cols = list(mlab.values())

# ------------------------------------------------------------- 2.1 table ----
if view == 'Qualified':
    df = filtered(run[run['qualified']])
    cols = ['description', 'sector', 'industry', 'rs', 'streak_days', 'qualified_since',
            'close', 'v6_above_52w_low', 'v7_from_52w_high', *mlab]
    out = df[cols].rename(columns={**mlab, 'rs': 'RS', 'streak_days': 'days',
                                   'qualified_since': 'since',
                                   'v6_above_52w_low': '% above 52w low',
                                   'v7_from_52w_high': '% from 52w high'})
    out['since'] = out['since'].dt.strftime('%Y-%m-%d')
    st.subheader(f'Qualified — {len(out)}')
    st.caption('Margins = distance to each threshold (green: passes with room). '
               'Small margins = barely qualified. Click a row to open the ticker.')
    table(out, 'tbl_qualified', margin_cols,
          fmt=num_fmt(['RS', 'close', '% above 52w low', '% from 52w high', *margin_cols]),
          height=640)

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
        st.divider()
        st.subheader('Streak length of current qualifiers')
        q_ = filtered(run[run['qualified']])
        bins = pd.cut(q_['streak_days'], [0, 1, 5, 21, 63, 126, 10_000],
                      labels=['new (1)', '2–5', '6–21', '22–63', '64–126', '>126'])
        st.bar_chart(bins.value_counts().sort_index())
        st.caption('Fresh qualifiers (short streak) vs stocks long in the template.')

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
    with c2:
        bars = st.radio('Range', [126, 252, 504, 1000], index=1, horizontal=True,
                        format_func=lambda b: {126: '6m', 252: '1y', 504: '2y', 1000: '4y'}[b])
        df = _ticker_frame(t, profile, date)
        if df is None:
            st.warning('No price file.')
        else:
            mcol = mask[t].loc[:pd.Timestamp(date)] if mask is not None and t in mask else None
            st.plotly_chart(ex.ticker_figure(df, t, profile, mcol, bars),
                            use_container_width=True)
            st.caption('Bottom strip: each criterion per day (green = pass), '
                       'top row = criterion 8.')
