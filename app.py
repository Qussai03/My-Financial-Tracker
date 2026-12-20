"""Local browser GUI for the financial tracker (Streamlit).

Run it with:

    ./.venv/bin/streamlit run app.py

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

import tempfile
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import categorizer as cat
import chart
import loader
import main as cli

STATEMENTS_DIR = "statements"
CHARTS_DIR = Path("charts")
PERIOD_LABELS = {"week": "Week", "month": "Month", "year": "Year"}

st.set_page_config(page_title="Financial Tracker", page_icon="💸", layout="wide")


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

    st.subheader(f"{len(pending)} new merchant{'s' if len(pending) != 1 else ''} to categorize")
    st.caption(
        "Charts stay hidden until these are tagged — untagged spending would be "
        "missing from the pie but still counted as spent. Pick categories, then "
        "Save all. Anything left blank stays on the list."
    )
    _save_all_button(pending, mapping, "top")
    for entry in pending:
        key, example, count = entry["key"], entry["example"], entry["count"]
        suggestion = entry["suggestion"]
        with st.container(border=True):
            st.markdown(f"**{key}** · {count} transaction{'s' if count != 1 else ''}")
            st.caption(f"e.g. {example}")
            if suggestion:
                prefix, same_as = suggestion["prefix"], suggestion["saved_key"]
                if st.button(
                    f"Same merchant as {same_as} → {suggestion['category']}",
                    key=f"merge_{key}",
                    type="primary",
                    help=f'Tags it {suggestion["category"]} and remembers "{prefix}" '
                    f"so every {prefix}… merchant matches from now on.",
                ):
                    _commit_tag(
                        cat.apply_tag(mapping, key, suggestion["category"], merge_prefix=prefix)
                    )
            left, right = st.columns([3, 1])
            choice = left.selectbox(
                "Category",
                cat.CATEGORIES,
                index=None,  # blank, so a default is never saved as if it were a choice
                placeholder="Choose a category",
                key=f"cat_{key}",
                label_visibility="collapsed",
            )
            if right.button("Tag", key=f"tag_{key}", disabled=choice is None):
                _commit_tag(cat.apply_tag(mapping, key, choice))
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
    with st.expander(f"Saved tags ({len(mapping)} merchants)"):
        st.caption(
            "A tag applies to every merchant starting with its key, so `IKEA` covers "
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


# --- Views ---------------------------------------------------------------

def _summary(df: pd.DataFrame, anchor: pd.Timestamp, period: str) -> None:
    """Spent / income / net for the selected period only.

    The terminal prints week, month *and* year every run — three cheap lines of
    context. On a page that's clutter: the period is already a deliberate choice
    in the sidebar, so only that one is shown. Always all accounts, whatever the
    chart slice below is: cash flow is a fact about the money, not about which
    account you're looking at.
    """
    start, end, label = cli.period_bounds(anchor, period)
    part = df[(df["date"] >= start) & (df["date"] <= end)]
    income, spent = cli.flows(part)
    net = income - spent

    st.subheader(label)
    st.caption(
        f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')} · all accounts · "
        "card purchases count at swipe time; paying a card off is not spending"
    )
    spent_col, income_col, net_col = st.columns(3)
    spent_col.metric("Spent", f"{'−' if spent < 0 else ''}${abs(spent):,.2f}")
    income_col.metric("Income", f"${income:,.2f}")
    net_col.metric("Net", f"{'+' if net >= 0 else '−'}${abs(net):,.2f}")
    if received := cli.transfers_received(part):
        income_col.caption(f"includes \\${received:,.2f} in transfers")
    if refunds := cli.refund_total(part):
        spent_col.caption(f"after \\${refunds:,.2f} in refunds")


def _upload_hint(df: pd.DataFrame) -> None:
    """Show which months still need downloading."""
    status = cli.upload_status(df)
    accounts = status["accounts"].values()
    if any(a["missing"] for a in accounts):
        show = st.warning
    elif any(a["maybe_partial"] for a in accounts):
        show = st.info
    else:
        show = st.success
    show("\n\n".join(cli.upload_messages(status)))


def _surface() -> str:
    """The page's background colour, so the gaps between wedges match it."""
    try:
        return "#0e1117" if st.context.theme.type == "dark" else "#ffffff"
    except Exception:  # older Streamlit, or no script context (tests)
        return "#ffffff"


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
    separated by a 2px gap in the page colour, so neighbours stay distinct even
    when their hues are close.
    """
    order = frame[label_col].tolist()
    return (
        alt.Chart(frame)
        .mark_arc(innerRadius=70, outerRadius=130, stroke=_surface(), strokeWidth=2)
        .encode(
            theta=alt.Theta("amount:Q", stack=True),
            color=alt.Color(
                f"{label_col}:N",
                sort=order,
                scale=alt.Scale(domain=order, range=colors),
                legend=alt.Legend(title=label_title, orient="right", labelLimit=180),
            ),
            order=alt.Order("amount:Q", sort="descending"),
            tooltip=_tooltips(label_col, label_title),
        )
        .properties(height=320)
    )


def _bars(frame: pd.DataFrame, label_col: str, label_title: str, colors: list[str]):
    """A ranked bar chart of the same numbers — easier to compare close values.

    A donut answers "what share of the whole"; two wedges a few percent apart are
    hard to rank by eye. Each bar is labelled with its amount, so the reading
    never depends on telling two colours apart.
    """
    order = frame[label_col].tolist()
    base = alt.Chart(frame).encode(
        y=alt.Y(f"{label_col}:N", sort=order, title=None),
        x=alt.X("amount:Q", title=None, axis=alt.Axis(format="$,.0f", tickCount=4)),
        tooltip=_tooltips(label_col, label_title),
    )
    bars = base.mark_bar(cornerRadiusEnd=4, height=16).encode(
        color=alt.Color(
            f"{label_col}:N", scale=alt.Scale(domain=order, range=colors), legend=None
        )
    )
    labels = base.mark_text(align="left", dx=6, fontSize=11).encode(
        text=alt.Text("amount:Q", format="$,.0f")
    )
    return (bars + labels).properties(height=max(160, 26 * len(frame)))


def _chart_block(
    heading: str,
    totals: pd.Series,
    label_col: str,
    label_title: str,
    colors: list[str],
    empty_message: str,
) -> None:
    """One side of the chart row: heading, donut/bars tabs, and the numbers."""
    if totals.empty:
        st.markdown(f"**{heading}**")
        st.info(empty_message)
        return
    st.markdown(f"**{heading}** · ${totals.sum():,.2f}")
    frame = _chart_frame(totals, label_col)
    donut_tab, bars_tab = st.tabs(["Donut", "Ranked bars"])
    donut_tab.altair_chart(_donut(frame, label_col, label_title, colors), width="stretch")
    bars_tab.altair_chart(_bars(frame, label_col, label_title, colors), width="stretch")
    st.dataframe(
        frame.style.format({"amount": "${:,.2f}", "share": "{:.1%}"}),
        hide_index=True,
        width="stretch",
        column_config={
            label_col: label_title,
            "amount": "Amount",
            "share": "Share",
        },
    )


def _charts(window: pd.DataFrame, slice_label: str, period: str, period_label: str) -> None:
    """The spending and income charts for one slice, drawn in the page itself.

    Both read their numbers from ``chart.spending_breakdown`` /
    ``chart.income_breakdown`` — the same functions behind the PNGs — so the
    browser and the terminal can't disagree. Categories keep their fixed colours
    from ``chart.CATEGORY_COLORS``, so a category looks the same here, on the
    PNGs, and across periods.
    """
    spending = chart.spending_breakdown(window)
    _income_all, income = chart.income_breakdown(window)

    spending_col, income_col = st.columns(2)
    with spending_col:
        _chart_block(
            "Spending by category",
            spending,
            "category",
            "Category",
            [chart.CATEGORY_COLORS_HEX[c] for c in spending.index],
            "No spending in this period.",
        )
        if note := chart.over_refunded_note(window):
            st.caption(note.replace("$", "\\$"))
    with income_col:
        _chart_block(
            "Income by source",
            income,
            "source",
            "Source",
            chart.income_colors_hex(income.index),
            "No income in this period. (Card credits and refunds aren't income.)",
        )

    if spending.empty and income.empty:
        return
    out_dir = CHARTS_DIR / slice_label.lower()
    if st.button("Save these as PNGs", help=f"Writes the matplotlib versions to {out_dir}/"):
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
        "Category", cat.CATEGORIES, key="tx_categories", placeholder="All categories"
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
        rows[["date", "account", "description", "merchant", "category", "amount"]]
        .style.format({"amount": "${:,.2f}", "date": lambda d: d.date()}),
        hide_index=True,
        width="stretch",
    )


# --- Page ----------------------------------------------------------------

def render() -> None:
    directory = st.sidebar.text_input("Statements folder", STATEMENTS_DIR)
    uploads = st.sidebar.file_uploader(
        "Add statement CSVs",
        type=["csv"],
        accept_multiple_files=True,
        help="Chase, Capital One and Amex exports are recognized by their headers "
        "and filed by institution. Overlapping downloads are fine — duplicate "
        "rows are dropped.",
    )
    _ingest_sidebar_uploads(uploads, directory)

    st.title("💸 Financial Tracker")

    df, n_files = _load(_dir_signature(directory), directory)
    if df.empty:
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
        _tag_editor(mapping)
        return

    df = cat.apply_categories(keyed, mapping)
    accounts = sorted(df["account"].unique())
    st.caption(
        f"{len(df)} transactions from {n_files} file(s) · "
        f"{', '.join(accounts)} · {df['date'].min().date()} – {df['date'].max().date()}"
    )

    anchor = pd.Timestamp(
        st.sidebar.date_input(
            "View the period containing",
            value=df["date"].max().date(),
            min_value=df["date"].min().date(),
            help="Defaults to your latest transaction, so you see the current "
            "period so far. Pick an older date to review a past period.",
        )
    )
    period = st.sidebar.radio(
        "Period", list(cli.PERIODS), format_func=lambda p: PERIOD_LABELS[p], index=1
    )
    slice_label = st.sidebar.selectbox(
        "Accounts", ["total", *accounts], format_func=lambda s: "All accounts" if s == "total" else s
    )

    _summary(df, anchor, period)
    _upload_hint(df)

    start, end, period_label = cli.period_bounds(anchor, period)
    window = df[(df["date"] >= start) & (df["date"] <= end)]
    if slice_label != "total":
        window = window[window["account"] == slice_label]

    st.subheader("All accounts" if slice_label == "total" else slice_label)
    if window.empty:
        st.info("No transactions in this period for this account.")
    else:
        covered_from, covered_to = window["date"].min().date(), window["date"].max().date()
        if covered_from > start.date() or covered_to < end.date():
            st.caption(
                f"Partial period: data covers {covered_from} – {covered_to} "
                f"of {start.date()} – {end.date()}."
            )
        _charts(window, slice_label, period, period_label)
        with st.expander(f"Transactions ({len(window)})"):
            _transactions_table(window)

    _tag_editor(mapping)


# Streamlit runs this file as __main__ on every interaction; the guard keeps the
# module importable so its chart builders can be rendered and inspected outside
# the browser (see CLAUDE.md on verifying the GUI).
if __name__ == "__main__":
    render()
