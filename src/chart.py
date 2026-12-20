"""Render the spending pie chart."""

from __future__ import annotations

import re

import matplotlib

matplotlib.use("Agg")  # headless backend: save to file, no interactive window
import matplotlib.pyplot as plt
import pandas as pd

from categorizer import CATEGORIES

# Categories drawn on the spending pie. "credit card payment" is excluded: it's
# the checking-side settlement of card purchases that are already itemized on
# the pie by their real categories — drawing both would count the same dollars
# twice. main.py surfaces the payment amount as its own summary line instead.
PIE_CATEGORIES = [c for c in CATEGORIES if c != "credit card payment"]

# Give each category a fixed color so it looks the same on every chart
# (groceries is always the same hue, etc.). tab10 is reasonably colorblind-safe
# but only has 10 slots, so "other" gets a fixed light grey instead of wrapping
# around — chosen to stay distinguishable from tab10's own mid-grey (which
# lands on "entertainment").
_META_COLORS = {
    "other": (0.78, 0.78, 0.78),
    "travel": (0.10, 0.14, 0.33),  # navy: tab10's ten colors are all taken
    "transfers": (0.98, 0.85, 0.55),  # pale yellow
}
_PALETTE = plt.get_cmap("tab10").colors
CATEGORY_COLORS = {
    cat: _PALETTE[i % len(_PALETTE)]
    for i, cat in enumerate(c for c in PIE_CATEGORIES if c not in _META_COLORS)
}
CATEGORY_COLORS.update(_META_COLORS)

# Only print a "%" inside a wedge this size or larger; smaller ones would just
# collide. Every category's exact amount still shows in the legend.
_MIN_PCT_LABEL = 5.0

# Income is grouped by source (merchant), which is open-ended — collapse the long
# tail into one slice so the legend stays readable. Its slice gets a neutral grey.
_MAX_INCOME_SLICES = 8
_OTHER_SOURCES_LABEL = "Other sources"
_OTHER_SOURCES_COLOR = (0.6, 0.6, 0.6)
_TRANSFERS_LABEL = "Transfers"  # same color as the spending category

# Person-to-person transfer services fragment into a slice per name + txn id
# (e.g. "ZELLE PAYMENT FROM TALA DABABNA BACTX..."). Collapse each service to a
# single named source so the income view shows "Zelle", not individual people.
_TRANSFER_SOURCES = {
    "ZELLE": "Zelle",
    "VENMO": "Venmo",
    "CASH APP": "Cash App",
    "PAYPAL": "PayPal",
}


def _render_donut(
    values,
    colors,
    legend_labels: list[str],
    legend_title: str,
    title: str,
    out_path: str,
) -> None:
    """Draw and save one donut pie. Shared by the spending and income charts."""
    fig, ax = plt.subplots(figsize=(9, 6))

    def autopct(pct: float) -> str:
        return f"{pct:.0f}%" if pct >= _MIN_PCT_LABEL else ""

    wedges, _texts, pct_labels = ax.pie(
        values,
        colors=colors,
        autopct=autopct,
        startangle=90,
        counterclock=False,
        pctdistance=0.75,
        wedgeprops={"width": 0.55, "edgecolor": "white", "linewidth": 1.5},
    )
    for label, (r, g, b) in zip(pct_labels, colors):
        if 0.299 * r + 0.587 * g + 0.114 * b < 0.3:  # black is unreadable on dark wedges
            label.set_color("white")
    # Legend carries the name + exact dollars + share, so no crowded labels
    # around the pie itself. Scales cleanly to many small slices.
    ax.legend(
        wedges,
        legend_labels,
        title=legend_title,
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        frameon=False,
    )
    ax.set_title(title, fontsize=13)
    ax.axis("equal")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _hex(rgb: tuple[float, float, float]) -> str:
    """matplotlib RGB floats -> "#rrggbb", for renderers that speak CSS."""
    return "#%02x%02x%02x" % tuple(int(round(255 * c)) for c in rgb)


CATEGORY_COLORS_HEX = {cat: _hex(rgb) for cat, rgb in CATEGORY_COLORS.items()}


def is_refund(df: pd.DataFrame) -> pd.Series:
    """True for money a merchant gave back on a card, credit or debit.

    A card inflow is either that or a payment toward the card, and the user's
    "credit card payment" tag tells the two apart.
    """
    return ~df["is_outflow"] & df["on_card"] & (df["category"] != "credit card payment")


def is_transfer_in(df: pd.DataFrame) -> pd.Series:
    """True for money received from people, which income shows as its own source."""
    return ~df["is_outflow"] & ~df["on_card"] & (df["category"] == "transfers")


def _net_spending(df: pd.DataFrame) -> pd.Series:
    """Purchases minus refunds per category; negative if more was refunded."""
    rows = df[(df["is_outflow"] | is_refund(df)) & df["category"].isin(PIE_CATEGORIES)]
    return (-rows["amount"]).groupby(rows["category"]).sum().round(2)


def spending_breakdown(df: pd.DataFrame) -> pd.Series:
    """Dollars spent per category after refunds, biggest first.

    The single source of truth for what the spending pie shows: every category in
    PIE_CATEGORIES, from checking and card accounts alike, with only "credit card
    payment" excluded. ``df`` is a filtered, categorized frame.

    A category refunded more than it spent (the purchase was in an earlier
    period) can't be drawn, so it's left out here and reported by
    ``over_refunded``. The two together always add up to ``main.flows``' "spent".

    Untagged rows (``category`` is None — see ``categorizer.apply_categories``)
    are **not** included, since they belong to no category. A caller showing this
    next to a cash-flow "spent" total must make sure nothing is untagged, or the
    two will disagree.
    """
    totals = _net_spending(df)
    return totals[totals > 0].sort_values(ascending=False)


def over_refunded(df: pd.DataFrame) -> pd.Series:
    """Categories refunded more than they spent, as negative dollars."""
    totals = _net_spending(df)
    return totals[totals < 0].sort_values()


def over_refunded_note(df: pd.DataFrame) -> str | None:
    """Explain what the pie leaves out, or None when it shows everything."""
    parts = [
        f"{cat.capitalize()}: ${-amt:,.2f} more refunded than spent"
        for cat, amt in over_refunded(df).items()
    ]
    return f"Not in the pie: {'; '.join(parts)}" if parts else None


def income_breakdown(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """(every income source, the sources as plotted) in dollars, biggest first.

    Inflows are identified by sign; those tagged "transfers" are grouped
    into one "Transfers" source. Credit-card accounts are
    excluded entirely, and so are debit card refunds (``on_card``): a card's
    inflows are payment credits or refunds, never income.

    The second series is the first with everything past ``_MAX_INCOME_SLICES``
    collapsed into one "Other sources" row, so an open-ended source list can't
    flood a legend. Both renderers plot the second and can report the first.
    """
    inflow = df[~df["is_outflow"] & ~df["on_card"]].copy()
    inflow["received"] = inflow["amount"].abs()
    inflow["source"] = inflow["merchant"].map(_income_source)
    inflow.loc[is_transfer_in(inflow), "source"] = _TRANSFERS_LABEL
    totals = inflow.groupby("source")["received"].sum()
    totals = totals[totals > 0].sort_values(ascending=False)
    if len(totals) <= _MAX_INCOME_SLICES:
        return totals, totals
    head = totals.iloc[: _MAX_INCOME_SLICES - 1]
    tail = totals.iloc[_MAX_INCOME_SLICES - 1 :].sum()
    plotted = pd.concat([head, pd.Series({_OTHER_SOURCES_LABEL: tail})])
    return totals, plotted


def income_colors(labels) -> list[tuple[float, float, float]]:
    """Palette colors for income sources, by plotted rank; the catch-all gets grey.

    Income sources are open-ended, so unlike categories they have no fixed hue —
    a source's color can change as the ranking does. Shared by both renderers so
    the browser and the PNGs always agree.
    """
    colors, next_color = [], 0
    for label in labels:
        if label == _OTHER_SOURCES_LABEL:
            colors.append(_OTHER_SOURCES_COLOR)
        elif label == _TRANSFERS_LABEL:
            colors.append(CATEGORY_COLORS["transfers"])
        else:
            colors.append(_PALETTE[next_color % len(_PALETTE)])
            next_color += 1
    return colors


def income_colors_hex(labels) -> list[str]:
    """``income_colors`` as "#rrggbb", for the browser front end."""
    return [_hex(rgb) for rgb in income_colors(labels)]


def build_pie(
    df: pd.DataFrame,
    period_label: str,
    start,
    end,
    out_path: str,
    slice_label: str | None = None,
) -> tuple[str | None, dict[str, float]]:
    """Build a pie chart of spending by category for the given window.

    ``df`` is the already-filtered, categorized frame. Every category in
    PIE_CATEGORIES with spending left after refunds is charted — including
    "other" — from checking and card accounts alike, so card purchases land in
    their real categories. Only "credit card payment" is excluded (see
    PIE_CATEGORIES). A category refunded more than it spent is named in the title.
    Returns (saved_path or None, {category: dollars}). Returns None when there is
    no spending to plot.
    """
    totals = spending_breakdown(df)  # biggest slice first

    breakdown = {cat: round(amt, 2) for cat, amt in totals.items()}
    if totals.empty:
        return None, breakdown

    total = totals.sum()
    date_range = f"{start.strftime('%b %d, %Y')} – {end.strftime('%b %d, %Y')}"
    colors = [CATEGORY_COLORS[cat] for cat in totals.index]
    legend_labels = [
        f"{cat.capitalize()}  —  ${amt:,.2f}  ({amt / total * 100:.0f}%)"
        for cat, amt in totals.items()
    ]
    slice_part = f" ({slice_label})" if slice_label else ""
    title = (
        f"Spending by category{slice_part} — {period_label}\n"
        f"{date_range}   •   ${total:,.2f} total"
    )
    if note := over_refunded_note(df):
        title += f"\n{note}"
    _render_donut(totals.values, colors, legend_labels, "Category", title, out_path)
    return out_path, breakdown


def _income_source(merchant_key: str) -> str:
    """Map a merchant key to a display-ready income-source label.

    Collapses person-to-person transfer services (Zelle, Venmo, …) to a single
    named source so they don't fragment by recipient name or transaction id.
    Everything else keeps its merchant name, minus the trailing ACH "PPD ID:"
    noise, title-cased for the legend.
    """
    for token, label in _TRANSFER_SOURCES.items():
        if token in merchant_key:
            return label
    cleaned = re.sub(r"\s*PPD ID:?\s*$", "", merchant_key).strip()
    return cleaned.title()


def build_income_pie(
    df: pd.DataFrame,
    period_label: str,
    start,
    end,
    out_path: str,
    slice_label: str | None = None,
) -> tuple[str | None, dict[str, float]]:
    """Build a pie chart of income (inflows) grouped by source for the window.

    Inflows are identified by sign (``is_outflow`` is False). Transfers received
    are one source. Card inflows, credit or debit (``on_card``), are excluded:
    they are payment credits or purchase refunds, never income. Returns (saved_path or None,
    {source: dollars}); the breakdown lists every source, while the chart
    collapses the long tail into one "Other sources" slice. Returns None when
    there is no income to plot.
    """
    totals, plotted_series = income_breakdown(df)  # biggest slice first

    breakdown = {src: round(amt, 2) for src, amt in totals.items()}
    if totals.empty:
        return None, breakdown

    plotted = list(plotted_series.items())
    values = [amt for _, amt in plotted]
    total = sum(values)
    colors = income_colors(plotted_series.index)

    date_range = f"{start.strftime('%b %d, %Y')} – {end.strftime('%b %d, %Y')}"
    legend_labels = [
        f"{src}  —  ${amt:,.2f}  ({amt / total * 100:.0f}%)"
        for src, amt in plotted
    ]
    slice_part = f" ({slice_label})" if slice_label else ""
    title = (
        f"Income by source{slice_part} — {period_label}\n"
        f"{date_range}   •   ${total:,.2f} total"
    )
    _render_donut(values, colors, legend_labels, "Source", title, out_path)
    return out_path, breakdown
