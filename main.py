"""Financial Tracker — turn bank/card CSV exports into spending & income pie charts.

Usage:
    python main.py                          # summary + charts for week, month, and year
    python main.py --period month           # just one period's charts
    python main.py --period month --as-of 2026-06-15   # a past period (June)
    python main.py --retag "QFC"            # re-tag one merchant

Drop your Chase/Discover CSV exports into the statements/ folder (any filenames;
overlapping downloads are fine — duplicates are removed). The app reads them all, asks
you to categorize any new merchant once, remembers your choices, prints a week/month/year
summary with next-upload hints, and saves pie charts under charts/.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from categorizer import CATEGORIES_FILE, categorize
from chart import build_income_pie, build_pie
from loader import load_transactions

PERIODS = ("week", "month", "year")


def _period_bounds(
    anchor: pd.Timestamp, period: str
) -> tuple[pd.Timestamp, pd.Timestamp, str]:
    """Calendar bounds of the week/month/year containing ``anchor``, plus a label.

    Weeks are ISO 8601: Monday–Sunday, numbered 1–52/53 within their ISO year
    (year-boundary days belong to the ISO year of their week, so the label uses
    isocalendar()'s year, not the plain calendar year). Months and years are the
    plain calendar ones. Everything is local datetime math — no clock, no network.
    """
    day = anchor.normalize()
    if period == "week":
        start = day - pd.Timedelta(days=day.dayofweek)  # back to Monday
        end = start + pd.Timedelta(days=6)
        iso = day.isocalendar()
        label = f"Week {iso.week}, {iso.year}"
    elif period == "month":
        start = day.replace(day=1)
        end = start + pd.offsets.MonthEnd(1)
        label = day.strftime("%B %Y")
    else:  # year
        start = day.replace(month=1, day=1)
        end = day.replace(month=12, day=31)
        label = str(day.year)
    return start, end, label


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Chart your Chase spending by category over a time period."
    )
    p.add_argument(
        "--dir",
        default="statements",
        help="Folder of Chase CSV exports (default: statements).",
    )
    p.add_argument(
        "--period",
        choices=[*PERIODS, "all"],
        default="all",
        help="Calendar period to chart: ISO week (Mon–Sun), calendar month, "
        "calendar year, or all three (default: all).",
    )
    p.add_argument(
        "--as-of",
        default=None,
        help="Date YYYY-MM-DD; chart the period containing it "
        "(default: the period containing the latest transaction).",
    )
    p.add_argument(
        "--retag",
        default=None,
        metavar="MERCHANT",
        help="Clear the saved category for one merchant so it's asked again.",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()

    df, n_files = load_transactions(args.dir)
    if df.empty:
        print(f"No transactions found in '{args.dir}/'. Drop some bank CSV exports in and retry.")
        return 1

    # Categorize everything first so a --retag prompt is handled and tags are saved,
    # then slice the window for charting.
    df, stats = categorize(df, path=CATEGORIES_FILE, retag=args.retag)

    # The charted period is the calendar week/month/year containing the anchor:
    # the latest transaction, or --as-of if given.
    if args.as_of:
        try:
            anchor = pd.Timestamp(args.as_of)
        except ValueError:
            print(f"Could not parse --as-of '{args.as_of}'. Use YYYY-MM-DD.")
            return 1
    else:
        anchor = df["date"].max()

    # --- Run header --------------------------------------------------------
    files_by_account = df.groupby("account")["source_file"].nunique().sort_index()
    account_counts = ", ".join(f"{acct}: {n}" for acct, n in files_by_account.items())
    print()
    print(
        f"Read {n_files} file(s) ({account_counts}), "
        f"{len(df)} transaction(s) after de-duplication."
    )
    print(
        f"Tagging: {stats['auto']} auto-categorized from memory, "
        f"{stats['new']} newly tagged."
    )

    _print_summary(df, anchor)
    _print_next_uploads(df)

    # --- Charts: one section per requested period, one chart set per account
    # (a debugging aid — may be removed later) plus the combined "total" set,
    # each in its own folder under charts/. Detailed category/source breakdowns
    # only print for a single-period run; --period all keeps it to one line per
    # slice so the output stays scannable.
    chart_periods = list(PERIODS) if args.period == "all" else [args.period]
    verbose = args.period != "all"
    for period in chart_periods:
        start, end, period_label = _period_bounds(anchor, period)
        in_window = df[(df["date"] >= start) & (df["date"] <= end)]
        covered = in_window["date"]
        print(f"\n--- Charts: {period_label} ({start.date()} – {end.date()}) ---")
        if covered.empty:
            print("No transactions in this period — no charts drawn.")
            continue
        if covered.min() > start or covered.max() < end:
            print(
                f"Partial period: data covers {covered.min().date()} – "
                f"{covered.max().date()}; charts show what's available."
            )
        slices = [
            (acct, in_window[in_window["account"] == acct])
            for acct in sorted(in_window["account"].unique())
        ]
        slices.append(("total", in_window))
        for label, part in slices:
            _render_chart_set(
                part, label, Path("charts") / label.lower(), period, period_label, verbose
            )

    return 0


def _flows(df: pd.DataFrame) -> tuple[float, float]:
    """Accrual income/spending for a window.

    Spending counts the moment it happens on any account (a card swipe is money
    out right then); paying the card off is an internal transfer, ignored on
    both sides. Income is checking inflows only — a card's inflows are payment
    credits or refunds, never income. (A card refund is excluded from both
    directions — a refund month slightly overstates spending, which keeps
    spending == the pie total, since the pie is gross too.)
    """
    ccp = df["category"] == "credit card payment"
    income = df.loc[~df["is_outflow"] & ~df["is_card"], "amount"].sum()
    spent = df.loc[df["is_outflow"] & ~ccp, "amount"].abs().sum()
    return income, spent


def _print_summary(df: pd.DataFrame, anchor: pd.Timestamp) -> None:
    """Print gross spending / income / net for the week, month, and year
    containing the anchor date."""
    print(f"\nSummary (as of {anchor.date()}):")
    for period in PERIODS:
        start, end, label = _period_bounds(anchor, period)
        part = df[(df["date"] >= start) & (df["date"] <= end)]
        income, spent = _flows(part)
        net = income - spent
        bounds = f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}"
        print(
            f"  {label:<15} {bounds:<22}  spent ${spent:>10,.2f}   "
            f"income ${income:>10,.2f}   net {'+' if net >= 0 else '-'}${abs(net):,.2f}"
        )
    year_start, year_end, _ = _period_bounds(anchor, "year")
    year = df[(df["date"] >= year_start) & (df["date"] <= year_end)]
    card_payments = year.loc[
        year["is_outflow"] & (year["category"] == "credit card payment"), "amount"
    ].abs().sum()
    if card_payments > 0:
        print(
            f"  (credit-card payments — ${card_payments:,.2f} this year — are internal "
            f"transfers, not counted; card spending counts at swipe time)"
        )


def _week_line(start: pd.Timestamp) -> str:
    """One labeled Monday→Sunday week, formatted for the download hint."""
    s, e, label = _period_bounds(start, "week")
    return f"  {label:<16}  Mon {s.date()}  →  Sun {e.date()}"


def _print_next_uploads(df: pd.DataFrame) -> None:
    """Tell the user which whole ISO weeks their next CSV downloads should cover.

    Downloads are made a week at a time, so everything here is counted and
    printed in whole Monday–Sunday weeks, with both endpoints spelled out — the
    ranges are meant to be copied straight into the bank's date picker.

    Two rules keep the count honest, and both were bugs before:

    * The week containing the newest transaction is **already downloaded**. The
      old code started from the day *after* that transaction, which lands back
      inside the same week whenever it wasn't a Sunday — so a week already in
      hand got billed as missing.
    * The **current** week is never counted as missing: it hasn't finished, so
      there is no complete week to download yet. It's mentioned separately.

    What's left between those two is the real backlog. This is the one place the
    app reads the system clock; charts and accounting stay purely data-driven.
    Overlapping downloads are always safe — duplicates are removed on load.
    """
    today = pd.Timestamp.today().normalize()
    current_start, current_end, current_label = _period_bounds(today, "week")
    covered_start, _, _ = _period_bounds(df["date"].max(), "week")
    first_start = covered_start + pd.Timedelta(days=7)  # first week not yet downloaded

    # Nothing complete is outstanding — the only week left is the live one.
    if first_start >= current_start:
        print(f"\nUp to date. Next download — {current_label}:")
        print(_week_line(current_start))
        print(f"  Still in progress; download it once Sunday {current_end.date()} has passed.")
        return

    n_weeks = (current_start - first_start).days // 7
    last_end = current_start - pd.Timedelta(days=1)  # Sunday before the current week

    plural = "week" if n_weeks == 1 else "weeks"
    print(f"\nCatch-up needed: {n_weeks} complete {plural} with no data.")

    # Few enough to name individually; long gaps escalate to coarser units so
    # the hint never floods the terminal.
    if n_weeks <= 6:
        for i in range(n_weeks):
            print(_week_line(first_start + pd.Timedelta(days=7 * i)))
    else:
        m_start, _, m_first_label = _period_bounds(first_start, "month")
        m_last, _, m_last_label = _period_bounds(last_end, "month")
        n_months = (m_last.year - m_start.year) * 12 + (m_last.month - m_start.month) + 1
        if n_months <= 12:
            print(f"  spanning ~{n_months} months — {m_first_label} through {m_last_label}")
        else:
            print(
                f"  spanning {m_last.year - m_start.year + 1} years — "
                f"{m_start.year} through {m_last.year}"
            )

    print(
        f"\n  Download this exact range:  {first_start.date()}  →  {last_end.date()}"
        f"   (Monday through Sunday, {n_weeks} whole {plural})"
    )
    print(
        f"  Not yet: {current_label} ({current_start.date()} – {current_end.date()}) "
        f"is still in progress."
    )


def _render_chart_set(
    df: pd.DataFrame,
    label: str,
    out_dir: Path,
    period: str,
    period_label: str,
    verbose: bool = True,
) -> None:
    """Build the spending + income pies for one slice of the data.

    Charts the true range of data present in the slice, not the requested
    window bounds — so a half-empty window never looks full on the PNG itself.
    ``verbose`` prints full category/source breakdowns; otherwise one line.
    """
    if df.empty:
        print(f"  {label}: no transactions")
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    start, end = df["date"].min(), df["date"].max()

    slice_label = "all accounts" if label == "total" else label
    spend_saved, spend_breakdown = build_pie(
        df,
        period_label=period_label,
        start=start,
        end=end,
        out_path=str(out_dir / f"spending_{period}.png"),
        slice_label=slice_label,
    )
    # Income: inflows grouped by source (merchant), a separate pie.
    income_saved, income_breakdown = build_income_pie(
        df,
        period_label=period_label,
        start=start,
        end=end,
        out_path=str(out_dir / f"income_{period}.png"),
        slice_label=slice_label,
    )

    if not verbose:
        spend_part = f"spending -> {spend_saved}" if spend_saved else "no spending"
        income_part = f"income -> {income_saved}" if income_saved else "no income"
        print(f"  {label}: {spend_part}; {income_part}")
        return

    print(f"\n=== {label} ===")
    if spend_saved is None:
        print("No spending in the tracked categories for this window — no spending chart drawn.")
    else:
        print("Spending by category:")
        for cat, amt in sorted(spend_breakdown.items(), key=lambda kv: -kv[1]):
            if amt > 0:
                print(f"  {cat:20} ${amt:,.2f}")
        print(f"Saved spending chart -> {spend_saved}")
    if income_saved is None:
        print("No income (inflows) in this window — no income chart drawn.")
    else:
        print("Income by source:")
        for src, amt in sorted(income_breakdown.items(), key=lambda kv: -kv[1]):
            if amt > 0:
                print(f"  {src[:20]:20} ${amt:,.2f}")
        print(f"Saved income chart -> {income_saved}")


if __name__ == "__main__":
    sys.exit(main())
