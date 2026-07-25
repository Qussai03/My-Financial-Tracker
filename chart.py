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

    wedges, _texts, _autotexts = ax.pie(
        values,
        colors=colors,
        autopct=autopct,
        startangle=90,
        counterclock=False,
        pctdistance=0.75,
        wedgeprops={"width": 0.55, "edgecolor": "white", "linewidth": 1.5},
    )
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
    PIE_CATEGORIES with outflows is charted — including "other" — from checking
    and card accounts alike, so card purchases land in their real categories.
    Only "credit card payment" is excluded (see PIE_CATEGORIES). Note: the pie
    total need not equal the cash-flow total — a card payment settles *earlier*
    purchases, so the two views differ by timing within a window.
    Returns (saved_path or None, {category: dollars}). Returns None when there is
    no spending to plot.
    """
    spend = df[df["is_outflow"] & df["category"].isin(PIE_CATEGORIES)].copy()
    # Amounts are negative outflows; flip to positive dollars spent.
    spend["spent"] = spend["amount"].abs()

    totals = spend.groupby("category")["spent"].sum()
    totals = totals[totals > 0].sort_values(ascending=False)  # biggest slice first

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

    Inflows are identified by sign (``is_outflow`` is False), independent of
    spending category — so this answers "where did money come from" without any
    extra tagging. Credit-card accounts are excluded entirely (``is_card``):
    real money only arrives via checking, and a card's inflows are just payment
    credits or purchase refunds, never income. Returns (saved_path or None,
    {source: dollars}); the breakdown lists every source, while the chart
    collapses the long tail into one "Other sources" slice. Returns None when
    there is no income to plot.
    """
    inflow = df[~df["is_outflow"] & ~df["is_card"]].copy()
    inflow["received"] = inflow["amount"].abs()
    inflow["source"] = inflow["merchant"].map(_income_source)

    totals = inflow.groupby("source")["received"].sum()
    totals = totals[totals > 0].sort_values(ascending=False)  # biggest slice first

    breakdown = {src: round(amt, 2) for src, amt in totals.items()}
    if totals.empty:
        return None, breakdown

    # Collapse everything past the top few into a single "Other sources" slice.
    if len(totals) > _MAX_INCOME_SLICES:
        head = list(totals.iloc[: _MAX_INCOME_SLICES - 1].items())
        tail_sum = totals.iloc[_MAX_INCOME_SLICES - 1 :].sum()
        plotted = head + [(_OTHER_SOURCES_LABEL, tail_sum)]
    else:
        plotted = list(totals.items())

    values = [amt for _, amt in plotted]
    total = sum(values)

    # Assign palette colors by rank; the "Other sources" catch-all gets grey.
    colors = []
    next_color = 0
    for src, _amt in plotted:
        if src == _OTHER_SOURCES_LABEL:
            colors.append(_OTHER_SOURCES_COLOR)
        else:
            colors.append(_PALETTE[next_color % len(_PALETTE)])
            next_color += 1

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
