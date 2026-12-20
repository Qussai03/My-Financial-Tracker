"""Local browser GUI for the financial tracker (Streamlit).

Run it with:

    ./.venv/bin/streamlit run src/app.py

It drives the same pipeline as ``main.py`` — loader -> categorizer -> chart — with
the terminal's interactive tagging prompt replaced by a form, since ``input()``
has nowhere to go in a browser. The page is served on localhost and every file it
reads or writes lives in this folder: no bank data leaves the machine.

Both front ends share one implementation of the rules that are easy to get wrong
(the accrual model in ``main.flows``, the missing-month count in
``main.upload_status``, merchant matching in ``categorizer``), so the numbers here
always agree with the terminal's.
"""

from __future__ import annotations

import html
import tempfile
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import categorizer as cat
import chart
import loader
import main as cli
import themes

STATEMENTS_DIR = "statements"
CHARTS_DIR = Path("charts")
PERIOD_LABELS = {"week": "Week", "month": "Month", "year": "Year"}

# True shows each chart as a donut with a "Ranked bars" tab beside it; False
# shows the bars alone.
SHOW_DONUT = True

st.set_page_config(page_title="Financial Tracker", page_icon="💸", layout="wide")

# Colours live in themes.py, fonts in .streamlit/config.toml. This covers the rest:
# a readable page width, and how the cards look and stack.
_STYLE = """
<style>
[data-testid="stMainBlockContainer"] {
    max-width: 1720px;  /* only very large monitors reach this */
    padding: 3.5rem clamp(1rem, 2.5vw, 2.5rem) 3rem;
}
[class*="st-key-card_"] {
    background: %(card)s;
    border-radius: 14px;
    padding: 1.1rem 1.25rem;
}
/* Streamlit writes these in white, which is unreadable on the pale dark-mode accents. */
[data-testid="stBaseButton-primary"]:not(:disabled) { color: %(card)s; }
/* Columns move to a new row before they get too narrow for what's in them. */
.st-key-header [data-testid="stColumn"],
.st-key-totals [data-testid="stColumn"] { min-width: min(225px, 100%%); }
[data-testid="stColumn"]:has(.st-key-card_spending),
[data-testid="stColumn"]:has(.st-key-card_income) { min-width: min(340px, 100%%); }
</style>
"""


# --- Data loading ---------------------------------------------------------

def _dir_signature(directory: str) -> tuple:
    """Fingerprint every CSV under ``directory`` (path, mtime, size).

    Used as the cache key for ``_load`` so an upload or an edited file refreshes
    the data, while ordinary clicks (which re-run this whole script) don't
    re-read and re-de-dupe every statement.
    """
    root = Path(directory)
    if not root.exists():
        return ()
    return tuple(
        sorted(
            (str(p), p.stat().st_mtime_ns, p.stat().st_size)
            for p in root.rglob("*")
            if p.suffix.lower() == ".csv"
        )
    )


@st.cache_data(show_spinner="Reading statements…")
def _load(signature: tuple, directory: str) -> tuple[pd.DataFrame, int]:
    """Load, merge and de-dupe every statement. ``signature`` is the cache key."""
    return loader.load_transactions(directory)


def _save_uploads(uploads, directory: str) -> list[str]:
    """File each uploaded CSV under ``statements/<Institution>/``.

    The institution comes from the file's own header (``loader.detect_account``),
    so the user never has to say which bank a download is from; an unrecognized
    format goes to ``Unsorted/`` rather than inventing a folder name. The loader
    renames every file to its standard ``<Account>_<Monday>_<Sunday>.csv`` on the
    next read, so the uploaded name doesn't matter. Existing files are never
    overwritten — a same-named upload gets a numeric suffix, and genuinely
    duplicated rows are dropped at load time anyway.
    """
    messages = []
    for upload in uploads:
        data = upload.getvalue()
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        try:
            account = loader.detect_account(tmp_path)
        except Exception as exc:  # unreadable CSV: say so, keep the others
            tmp_path.unlink(missing_ok=True)
            messages.append(f"❌ {upload.name}: could not read ({exc})")
            continue
        dest_dir = Path(directory) / account
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / upload.name
        n = 1
        while dest.exists():
            dest = dest_dir / f"{Path(upload.name).stem}_{n}.csv"
            n += 1
        dest.write_bytes(data)
        tmp_path.unlink(missing_ok=True)
        note = " — unrecognized format, check it" if account == "Unsorted" else ""
        messages.append(f"✅ {upload.name} → {dest.parent.name}/{note}")
    return messages


def _ingest_sidebar_uploads(uploads, directory: str) -> None:
    """Save any newly dropped files once, then re-run so they're picked up.

    Streamlit re-runs this script on every interaction and the uploader keeps
    handing back the same files, so each one is remembered by (name, size) and
    saved only the first time it appears.
    """
    if not uploads:
        return
    seen = st.session_state.setdefault("_ingested", set())
    fresh = [u for u in uploads if (u.name, u.size) not in seen]
    if not fresh:
        return
    for upload in fresh:
        seen.add((upload.name, upload.size))
    for message in _save_uploads(fresh, directory):
        st.sidebar.write(message)
    st.rerun()


# --- Tagging -------------------------------------------------------------

def _tagging_panel(df: pd.DataFrame, mapping: dict[str, str]) -> bool:
    """Ask about every merchant no saved tag covers. Returns True if any remain.

    This is the GUI half of the app's "never guess" rule: an untagged merchant
    blocks the charts, exactly as the terminal blocks on a prompt. Charts drawn
    with untagged outflows would quietly break the invariant that the spending
    pie totals the summary's "spent" — the pie groups by category, so untagged
    spending would vanish from it while still counting as spent.
    """
    pending = cat.pending_merchants(df, mapping)
    if not pending:
        return False

    st.title(f"{len(pending)} new merchant{'s' if len(pending) != 1 else ''} to categorize")
    st.caption(
        "Pick a category for each, then Save all. Anything left blank stays on the "
        "list. Your charts appear once every merchant has a category."
    )
    _save_all_button(pending, mapping, "top")
    for entry in pending:
        key, example, count = entry["key"], entry["example"], entry["count"]
        suggestion = entry["suggestion"]
        with st.container(border=True, key=f"card_{key}"):
            name_col, choice_col, button_col = st.columns(
                [5, 3, 1], vertical_alignment="center"
            )
            name_col.markdown(f"**{key}** · {count} transaction{'s' if count != 1 else ''}")
            name_col.caption(f"e.g. {example}")
            choice = choice_col.selectbox(
                "Category",
                cat.CATEGORIES,
                index=None,  # blank, so a default is never saved as if it were a choice
                placeholder="Choose a category",
                format_func=str.capitalize,
                key=f"cat_{key}",
                label_visibility="collapsed",
            )
            if button_col.button(
                "Tag", key=f"tag_{key}", disabled=choice is None, width="stretch"
            ):
                _commit_tag(cat.apply_tag(mapping, key, choice))
            if suggestion:
                prefix, same_as = suggestion["prefix"], suggestion["saved_key"]
                if st.button(
                    f"Same merchant as {same_as} → {suggestion['category']}",
                    key=f"merge_{key}",
                    help=f'Tags it {suggestion["category"]} and remembers "{prefix}" '
                    f"so every {prefix}… merchant matches from now on.",
                ):
                    _commit_tag(
                        cat.apply_tag(mapping, key, suggestion["category"], merge_prefix=prefix)
                    )
    _save_all_button(pending, mapping, "bottom")
    return True


def _save_all_button(pending: list[dict], mapping: dict[str, str], where: str) -> None:
    """Save every category picked so far in one click; blank ones are left alone."""
    chosen = {
        entry["key"]: choice
        for entry in pending
        if (choice := st.session_state.get(f"cat_{entry['key']}"))
    }
    if st.button(
        f"Save all ({len(chosen)} of {len(pending)} chosen)",
        key=f"save_all_{where}",
        type="primary",
        disabled=not chosen,
    ):
        for key, choice in chosen.items():
            mapping = cat.apply_tag(mapping, key, choice)
        _commit_tag(mapping)


def _commit_tag(mapping: dict[str, str]) -> None:
    """Save the tag store and re-run, so the next merchant moves up the list."""
    cat.save_categories(mapping)
    st.rerun()


def _tag_editor(mapping: dict[str, str]) -> None:
    """Let the user fix or delete saved tags — the GUI's answer to ``--retag``."""
    st.caption(
        f"{len(mapping)} merchants. A tag applies to every merchant starting with its key, so `IKEA` covers "
        "`IKEA SEATLE REST RENTON`. Shorten a key to cover more; delete a row to "
        "be asked about that merchant again."
    )
    table = pd.DataFrame(
        {"merchant": list(mapping), "category": list(mapping.values())}
    ).sort_values("merchant", ignore_index=True)
    edited = st.data_editor(
        table,
        num_rows="dynamic",
        width="stretch",
        key="tag_table",
        column_config={
            "merchant": st.column_config.TextColumn("Merchant key", required=True),
            "category": st.column_config.SelectboxColumn(
                "Category", options=cat.CATEGORIES, required=True
            ),
        },
    )
    if st.button("Save tag changes"):
        rebuilt = {
            str(row.merchant).strip().upper(): row.category
            for row in edited.itertuples()
            if str(row.merchant).strip() and row.category in cat.CATEGORIES
        }
        cat.save_categories(rebuilt)
        st.success(f"Saved {len(rebuilt)} tags.")
        st.rerun()


# --- Theme ---------------------------------------------------------------

def _theme_picker() -> None:
    """Let the user pick the colour theme; the choice is remembered."""

    def label(name: str) -> str:
        accent = themes.THEMES[name]["light"][4]
        return f':color[●]{{foreground="{accent}"}} {name}'

    with st.expander("Colour theme", icon=":material/palette:"):
        names = list(themes.THEMES)
        picked = st.radio(
            "Colour theme",
            names,
            index=names.index(themes.saved_theme()),
            format_func=label,
            key="theme",
            label_visibility="collapsed",
        )
        st.caption("Light or dark follows your computer. Change it in ⋮ > Settings.")
    if picked != themes.saved_theme():
        themes.save_theme(picked)
        st.rerun()


# --- Views ---------------------------------------------------------------

def _summary(df: pd.DataFrame, anchor: pd.Timestamp, period: str) -> None:
    """Spent / income / net for the selected period only.

    The terminal prints week, month *and* year every run — three cheap lines of
    context. On a page that's clutter: the period is already a deliberate choice,
    so only that one is shown. Always all accounts, whatever the chart slice
    below is: cash flow is a fact about the money, not about which account you're
    looking at.
    """
    start, end, _label = cli.period_bounds(anchor, period)
    part = df[(df["date"] >= start) & (df["date"] <= end)]
    income, spent = cli.flows(part)
    net = income - spent
    received, refunds = cli.transfers_received(part), cli.refund_total(part)

    tiles = [
        (
            "Spent",
            f"{'−' if spent < 0 else ''}${abs(spent):,.2f}",
            f"after \\${refunds:,.2f} in refunds" if refunds else "all accounts",
            "Card purchases count when you swipe. Paying a card off isn't spending.",
        ),
        (
            "Income",
            f"${income:,.2f}",
            f"includes \\${received:,.2f} in transfers" if received else "all accounts",
            None,
        ),
        (
            "Net",
            f"{'+' if net >= 0 else '−'}${abs(net):,.2f}",
            "income minus spent",
            None,
        ),
    ]
    for column, (name, value, note, hint) in zip(st.container(key="totals").columns(3), tiles):
        with column.container(border=True, key=f"card_{name}", gap="xsmall"):
            st.metric(name, value, help=hint)
            st.caption(note)


def _upload_hint(df: pd.DataFrame) -> None:
    """Show which months still need downloading, opened only when some are missing."""
    status = cli.upload_status(df)
    accounts = status["accounts"].values()
    missing = any(a["missing"] for a in accounts)
    if missing:
        label, icon = "Months missing", ":material/warning:"
    elif any(a["maybe_partial"] for a in accounts):
        label, icon = "Downloads may be incomplete", ":material/info:"
    else:
        label, icon = "Up to date", ":material/check_circle:"
    with st.expander(label, icon=icon, expanded=missing):
        for message in cli.upload_messages(status):
            st.caption(message)


def _theme_color(name: str) -> str:
    """A colour from the current theme, for whichever mode the page is in."""
    try:
        mode = "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # no script context (tests)
        mode = "light"
    return st.get_option(f"theme.{mode}.{name}") or "#808080"


def _chart_frame(totals: pd.Series, label_col: str) -> pd.DataFrame:
    """A breakdown Series -> tidy frame with a share column, ready for Altair."""
    frame = totals.rename("amount").rename_axis(label_col).reset_index()
    frame["share"] = frame["amount"] / frame["amount"].sum()
    return frame


def _tooltips(label_col: str, label_title: str) -> list:
    return [
        alt.Tooltip(f"{label_col}:N", title=label_title),
        alt.Tooltip("amount:Q", title="Amount", format="$,.2f"),
        alt.Tooltip("share:Q", title="Share", format=".1%"),
    ]


def _donut(frame: pd.DataFrame, label_col: str, label_title: str, colors: list[str]):
    """An interactive donut: hover a wedge for its dollars and share.

    Wedges keep the order the breakdown gave them (biggest first) and are
    separated by a 2px gap in the card colour, so neighbours stay distinct even
    when their hues are close. The legend is drawn separately (``_legend``):
    inside the chart, a long name would shrink one donut and not the other.
    """
    frame = frame.assign(name=_display_names(frame[label_col]))
    radius = "(min(width, height) / 2 - 2)"  # always fits, however narrow the card
    return (
        alt.Chart(frame)
        .mark_arc(
            outerRadius=alt.ExprRef(radius),
            innerRadius=alt.ExprRef(f"{radius} * 0.64"),
            stroke=_theme_color("secondaryBackgroundColor"),
            strokeWidth=2,
        )
        .encode(
            theta=alt.Theta("amount:Q", stack=True),
            color=alt.Color(
                "name:N",
                scale=alt.Scale(
                    domain=frame["name"].tolist(), range=colors
                ),
                legend=None,
            ),
            order=alt.Order("amount:Q", sort="descending"),
            tooltip=_tooltips("name", label_title),
        )
        .properties(height=320, background="transparent", padding=0)
        .configure_view(stroke=None)
    )


def _legend(labels: pd.Series, colors: list[str]) -> str:
    """The donut's colour key as HTML. Long names wrap instead of being cut off."""
    rows = "".join(
        '<div style="display:flex; gap:8px; align-items:baseline">'
        f'<span style="flex:none; width:10px; height:10px; border-radius:50%; '
        f'background:{color}"></span><span>{html.escape(name)}</span></div>'
        for name, color in zip(_display_names(labels), colors)
    )
    return f'<div style="display:grid; gap:3px; font-size:13px; line-height:1.45">{rows}</div>'


def _soften(color: str) -> str:
    """A chart colour mixed with some grey, so it's calmer but still recognisable."""
    channels = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(0.72 * c + 0.28 * 160):02x}" for c in channels)


def _income_colors(sources) -> list[str]:
    """Income colours, with the first palette colour swapped for the theme's accent."""
    first = chart.income_colors_hex(["any source"])[0]
    return [
        _theme_color("primaryColor") if color == first else _soften(color)
        for color in chart.income_colors_hex(sources)
    ]


def _display_names(labels: pd.Series) -> pd.Series:
    """Labels with a capital first letter, leaving the rest as it is."""
    return labels.str[:1].str.upper() + labels.str[1:]


def _bars(frame: pd.DataFrame, label_col: str, label_title: str):
    """Ranked bars: name, bar, amount, and share of the total down the right edge.

    Every bar is one colour. Length already ranks them and the name is beside
    each, so a colour per category would add nothing to read.
    """
    ink = _theme_color("textColor")
    frame = frame.assign(name=_display_names(frame[label_col]))
    frame["share_label"] = [f"{x:.0%}" if x >= 0.005 else "<1%" for x in frame["share"]]
    base = alt.Chart(frame).encode(
        y=alt.Y(
            "name:N",
            sort=frame["name"].tolist(),
            title=None,
            axis=alt.Axis(
                domain=False, ticks=False, labelPadding=10, labelLimit=150,
                labelFontSize=13, labelColor=ink,
            ),
        ),
        tooltip=_tooltips("name", label_title),
    )
    # The longest bar stops short of the right edge, leaving room for its amount
    # and the share column at any card width.
    x = alt.X(
        "amount:Q",
        axis=None,
        scale=alt.Scale(
            domain=[0, frame["amount"].max()],
            range=[0, alt.ExprRef("max(width - 135, 10)")],
            nice=False,
        ),
    )
    bars = base.mark_bar(
        cornerRadiusEnd=4, height=14, color=_theme_color("primaryColor")
    ).encode(x=x)
    amounts = base.mark_text(align="left", dx=8, fontSize=13, color=ink).encode(
        x=x, text=alt.Text("amount:Q", format="$,.2f")
    )
    shares = base.mark_text(align="right", fontSize=12, color=ink, opacity=0.65).encode(
        x=alt.value("width"), text="share_label:N"
    )
    return (
        (bars + amounts + shares)
        .properties(height=alt.Step(32), background="transparent")
        .configure_view(stroke=None)
    )


def _chart_block(
    heading: str,
    totals: pd.Series,
    label_col: str,
    label_title: str,
    colors: list[str],
    empty_message: str,
) -> None:
    """One chart card's contents: heading, total, and the ranked bars."""
    st.subheader(heading, anchor=False)
    if totals.empty:
        st.caption(empty_message)
        return
    st.caption(f"\\${totals.sum():,.2f} total")
    frame = _chart_frame(totals, label_col)
    bars = _bars(frame, label_col, label_title)
    if not SHOW_DONUT:
        st.altair_chart(bars, width="stretch")
        return
    donut_tab, bars_tab = st.tabs(["Donut", "Ranked bars"])
    ring_col, legend_col = donut_tab.columns([3, 2], vertical_alignment="center")
    ring_col.altair_chart(_donut(frame, label_col, label_title, colors), width="stretch")
    legend_col.html(_legend(frame[label_col], colors))
    bars_tab.altair_chart(bars, width="stretch")


def _charts(window: pd.DataFrame, slice_label: str, period: str, period_label: str) -> None:
    """The spending and income charts for one slice, drawn in the page itself.

    Both read their numbers from ``chart.spending_breakdown`` /
    ``chart.income_breakdown`` — the same functions behind the PNGs — so the
    browser and the terminal can't disagree.
    """
    spending = chart.spending_breakdown(window)
    _income_all, income = chart.income_breakdown(window)

    # A donut and its legend need more width than bars do.
    spending_col, income_col = st.columns([1, 1] if SHOW_DONUT else [3, 2])
    with spending_col.container(border=True, key="card_spending", height="stretch"):
        _chart_block(
            "Spending by category",
            spending,
            "category",
            "Category",
            [_soften(chart.CATEGORY_COLORS_HEX[c]) for c in spending.index],
            "No spending in this period.",
        )
        if note := chart.over_refunded_note(window):
            st.caption(note.replace("Not in the pie", "Not shown").replace("$", "\\$"))
    with income_col.container(border=True, key="card_income", height="stretch"):
        _chart_block(
            "Income by source",
            income,
            "source",
            "Source",
            _income_colors(income.index),
            "No income in this period. (Card credits and refunds aren't income.)",
        )

    if spending.empty and income.empty:
        return
    out_dir = CHARTS_DIR / slice_label.lower()
    if st.button(
        "Save as images",
        icon=":material/download:",
        type="tertiary",
        help=f"Saves both as pie chart PNGs in {out_dir}/",
    ):
        out_dir.mkdir(parents=True, exist_ok=True)
        start, end = window["date"].min(), window["date"].max()
        title_slice = "all accounts" if slice_label == "total" else slice_label
        written = [
            path
            for path, _breakdown in (
                chart.build_pie(
                    window, period_label, start, end,
                    str(out_dir / f"spending_{period}.png"), title_slice,
                ),
                chart.build_income_pie(
                    window, period_label, start, end,
                    str(out_dir / f"income_{period}.png"), title_slice,
                ),
            )
            if path
        ]
        st.success("Saved " + ", ".join(f"`{p}`" for p in written))


def _transactions_table(window: pd.DataFrame) -> None:
    """The period's transactions, with a category filter and a sort order.

    Amounts sort by size, ignoring the sign: purchases are negative, so a plain
    sort would put the biggest purchase last in "high to low".
    """
    filter_col, sort_col = st.columns([2, 1])
    # Offer every category, not just this period's, so a choice survives
    # switching periods.
    chosen = filter_col.multiselect(
        "Category", cat.CATEGORIES, key="tx_categories", placeholder="All categories",
        format_func=str.capitalize,
    )
    order = sort_col.selectbox(
        "Sort by",
        ["Newest first", "Amount: high to low", "Amount: low to high"],
        key="tx_sort",
    )
    rows = window[window["category"].isin(chosen)] if chosen else window
    if rows.empty:
        st.info("No transactions in these categories for this period.")
        return
    if order == "Newest first":
        rows = rows.sort_values("date", ascending=False)
    else:
        rows = rows.sort_values("amount", key=abs, ascending=order == "Amount: low to high")
    if chosen:
        st.caption(f"Showing {len(rows)} of {len(window)} transactions")
    st.dataframe(
        rows[["date", "merchant", "category", "account", "amount", "description"]]
        .style.format(
            {
                "amount": lambda a: f"{'−' if a < 0 else '+'}${abs(a):,.2f}",
                "date": lambda d: d.strftime("%b %d, %Y"),
                "category": str.capitalize,
            }
        ),
        hide_index=True,
        width="stretch",
        height=560 if len(rows) > 15 else "content",
        column_config={
            "date": st.column_config.Column("Date", width=105),
            "merchant": "Merchant",
            "category": "Category",
            "account": st.column_config.Column("Account", width="small"),
            "amount": st.column_config.Column("Amount", width="small"),
            "description": "Bank description",
        },
    )


# --- Page ----------------------------------------------------------------

def render() -> None:
    """Sidebar: statements going in. Main page: what they say."""
    if themes.apply_theme(themes.saved_theme()):
        st.rerun()
    st.html(_STYLE % {"card": _theme_color("secondaryBackgroundColor")})

    # The folder box sits at the bottom of the sidebar, but is needed first.
    st.sidebar.header("Financial Tracker", anchor=False)
    uploads_area = st.sidebar.container()
    status_area = st.sidebar.container()
    with st.sidebar:
        _theme_picker()
    with st.sidebar.expander("Statements folder", icon=":material/folder:"):
        directory = st.text_input(
            "Statements folder", STATEMENTS_DIR, label_visibility="collapsed"
        )
    uploads = uploads_area.file_uploader(
        "Add statements",
        type=["csv"],
        accept_multiple_files=True,
        help="Chase, Capital One and Amex exports are recognized by their headers "
        "and filed by institution. Overlapping downloads are fine — duplicate "
        "rows are dropped.",
    )
    _ingest_sidebar_uploads(uploads, directory)

    df, n_files = _load(_dir_signature(directory), directory)
    if df.empty:
        st.title("Financial Tracker", anchor=False)
        st.info(
            f"No transactions yet. Drop your bank and card CSV exports in the sidebar "
            f"(or put them in `{directory}/`) and they'll appear here.\n\n"
            "Recognized automatically: **Chase** checking, **Capital One** and **Amex** "
            "cards. Another institution still loads — it's labeled by its folder name, "
            "but check that outflows come through negative."
        )
        return

    mapping = cat.load_categories()
    keyed = cat.add_merchant_keys(df)
    if _tagging_panel(keyed, mapping):
        with st.expander("Saved tags"):
            _tag_editor(mapping)
        return

    df = cat.apply_categories(keyed, mapping)
    accounts = sorted(df["account"].unique())
    first, last = df["date"].min(), df["date"].max()
    with status_area:
        _upload_hint(df)
    st.sidebar.caption(
        f"{len(df)} transactions from {n_files} file{'s' if n_files != 1 else ''}, "
        f"{first.strftime('%b %d, %Y')} – {last.strftime('%b %d, %Y')}"
    )

    title_col, period_col, date_col = st.container(key="header").columns(
        [3.6, 2.7, 2.7], vertical_alignment="top"
    )
    period = period_col.segmented_control(
        "Period",
        list(cli.PERIODS),
        format_func=lambda p: PERIOD_LABELS[p],
        default="month",
        required=True,
        width="stretch",
    )
    anchor = pd.Timestamp(
        date_col.date_input(
            "Containing",
            value=last.date(),
            min_value=first.date(),
            help="Defaults to your latest transaction, so you see the current "
            "period so far. Pick an older date to review a past period.",
        )
    )
    start, end, period_label = cli.period_bounds(anchor, period)
    with title_col:
        st.title(period_label, anchor=False)
        st.caption(f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}")

    _summary(df, anchor, period)

    slice_label = st.segmented_control(
        "Accounts",
        ["total", *accounts],
        format_func=lambda s: "All accounts" if s == "total" else s,
        default="total",
        required=True,
        label_visibility="collapsed",
    )
    window = df[(df["date"] >= start) & (df["date"] <= end)]
    if slice_label != "total":
        window = window[window["account"] == slice_label]

    breakdown_tab, transactions_tab, tags_tab = st.tabs(
        ["Breakdown", "Transactions", "Saved tags"]
    )
    with breakdown_tab:
        if window.empty:
            st.info("No transactions in this period for this account.")
        else:
            covered_from, covered_to = window["date"].min(), window["date"].max()
            if covered_from > start or covered_to < end:
                st.caption(
                    f"Partial period: data covers {covered_from.strftime('%b %d')} – "
                    f"{covered_to.strftime('%b %d, %Y')}."
                )
            _charts(window, slice_label, period, period_label)
    with transactions_tab:
        if window.empty:
            st.info("No transactions in this period for this account.")
        else:
            _transactions_table(window)
    with tags_tab:
        _tag_editor(mapping)


# Streamlit runs this file as __main__ on every interaction; the guard keeps the
# module importable so its chart builders can be rendered and inspected outside
# the browser (see CLAUDE.md on verifying the GUI).
if __name__ == "__main__":
    render()
