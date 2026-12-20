"""Financial Tracker — turn bank/card CSV exports into spending & income pie charts.

Usage:
    python src/main.py                          # summary + charts for week, month, and year
    python src/main.py --period month           # just one period's charts
    python src/main.py --period month --as-of 2026-06-15   # a past period (June)
    python src/main.py --retag "QFC"            # re-tag one merchant

Drop your Chase/Capital One/Amex CSV exports into the statements/ folder (any filenames;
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
from chart import build_income_pie, build_pie, is_refund, is_transfer_in, over_refunded_note
from loader import load_transactions

PERIODS = ("week", "month", "year")


def period_bounds(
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
        start, end, period_label = period_bounds(anchor, period)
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


def flows(df: pd.DataFrame) -> tuple[float, float]:
    """Accrual (income, spending) for a window.

    Spending counts the moment it happens on any account (a card swipe is money
    out right then); paying the card off is an internal transfer, ignored on
    both sides. A refund lowers spending in the period it arrives, so "spent" can
    go negative. Income is checking inflows only, minus debit card refunds.

    Income includes transfers received; ``transfers_received`` gives that part.
    """
    ccp = df["category"] == "credit card payment"
    income = df.loc[~df["is_outflow"] & ~df["on_card"], "amount"].sum()
    spent = -df.loc[(df["is_outflow"] & ~ccp) | is_refund(df), "amount"].sum()
    return income, spent


def transfers_received(df: pd.DataFrame) -> float:
    """Dollars received from people in a window, already part of ``flows``' income."""
    return df.loc[is_transfer_in(df), "amount"].sum()


def refund_total(df: pd.DataFrame) -> float:
    """Dollars refunded in a window, already subtracted from ``flows``' "spent"."""
    return df.loc[is_refund(df), "amount"].sum()


def _print_summary(df: pd.DataFrame, anchor: pd.Timestamp) -> None:
    """Print spending / income / net for the week, month, and year
    containing the anchor date."""
    print(f"\nSummary (as of {anchor.date()}):")
    for period in PERIODS:
        start, end, label = period_bounds(anchor, period)
        part = df[(df["date"] >= start) & (df["date"] <= end)]
        income, spent = flows(part)
        net = income - spent
        bounds = f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}"
        print(
            f"  {label:<15} {bounds:<22}  spent ${spent:>10,.2f}   "
            f"income ${income:>10,.2f}   net {'+' if net >= 0 else '-'}${abs(net):,.2f}"
        )
        if received := transfers_received(part):
            print(f"  {'':<15} {'':<22}  (income includes ${received:,.2f} in transfers)")
        if refunds := refund_total(part):
            print(f"  {'':<15} {'':<22}  (spent is after ${refunds:,.2f} in refunds)")
    year_start, year_end, _ = period_bounds(anchor, "year")
    year = df[(df["date"] >= year_start) & (df["date"] <= year_end)]
    card_payments = year.loc[
        year["is_outflow"] & (year["category"] == "credit card payment"), "amount"
    ].abs().sum()
    if card_payments > 0:
        print(
            f"  (credit-card payments — ${card_payments:,.2f} this year — are internal "
            f"transfers, not counted; card spending counts at swipe time)"
        )


def upload_status(df: pd.DataFrame, today: pd.Timestamp | None = None) -> dict:
    """Work out, bank by bank, which whole calendar months are still missing.

    Each account is judged by its own newest transaction, so an up-to-date bank
    can't hide a gap in another. Files may cover any date range; months are just
    the unit suggested for the next download. Only complete months after the
    newest transaction's month count as missing, never the current one, which
    hasn't finished.

    The newest transaction's own month is ambiguous: if it stops before the last
    day, either the download ended early or nothing happened afterwards, and the
    CSV looks the same. So it isn't counted as missing, but it's returned as
    ``maybe_partial`` and the suggested range starts there, since downloading it
    again is harmless (duplicates are removed on load).

    Comparing against today is the one place the app reads the system clock.
    ``today`` overrides it for testing.

    Returns ``current_label`` and ``accounts``, which maps each account to
    ``missing`` (a (label, start, end) per month), ``maybe_partial`` ((label,
    newest date) or None) and ``download`` ((first day, last day) to fetch next,
    or None when nothing is needed).
    """
    today = (pd.Timestamp.today() if today is None else pd.Timestamp(today)).normalize()
    current_start, _, current_label = period_bounds(today, "month")
    newest_by_account = df.groupby("account")["date"].max()
    return {
        "current_label": current_label,
        "accounts": {
            account: _account_status(newest.normalize(), current_start)
            for account, newest in newest_by_account.items()
        },
    }


def _account_status(newest: pd.Timestamp, current_start: pd.Timestamp) -> dict:
    """One account's entry in ``upload_status``."""
    newest_start, newest_end, newest_label = period_bounds(newest, "month")

    missing = []
    start = newest_end + pd.Timedelta(days=1)
    while start < current_start:
        _, end, label = period_bounds(start, "month")
        missing.append((label, start, end))
        start = end + pd.Timedelta(days=1)

    maybe_partial = None
    if newest < newest_end and newest_start < current_start:
        maybe_partial = (newest_label, newest)

    download = None
    if missing or maybe_partial:
        first = newest_start if maybe_partial else missing[0][1]
        download = (first, current_start - pd.Timedelta(days=1))
    return {"missing": missing, "maybe_partial": maybe_partial, "download": download}


def upload_messages(status: dict) -> list[str]:
    """``upload_status`` as one line per bank, shared by the terminal and browser."""
    lines = []
    for account, st in status["accounts"].items():
        parts = []
        if st["missing"]:
            names = [label for label, _start, _end in st["missing"]]
            # Name a few months; summarize a long gap so it can't flood the page.
            listed = ", ".join(names) if len(names) <= 6 else f"{names[0]} through {names[-1]}"
            parts.append(f"missing {listed}.")
        else:
            parts.append("no complete months missing.")
        if st["maybe_partial"]:
            label, newest = st["maybe_partial"]
            parts.append(
                f"{label} stops on {newest.strftime('%B')} {newest.day}, so get it "
                "again if that download ended early."
            )
        if st["download"]:
            first, last = st["download"]
            parts.append(f"Suggested download: {first.date()} to {last.date()}.")
        lines.append(f"{account}: {' '.join(parts)}")
    lines.append(f"{status['current_label']} is still in progress.")
    return lines


def _print_next_uploads(df: pd.DataFrame) -> None:
    """Tell the user which months their next CSV downloads should cover."""
    print()
    for line in upload_messages(upload_status(df)):
        print(line)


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

    note = over_refunded_note(df)
    if not verbose:
        spend_part = f"spending -> {spend_saved}" if spend_saved else "no spending"
        income_part = f"income -> {income_saved}" if income_saved else "no income"
        print(f"  {label}: {spend_part}; {income_part}")
        if note:
            print(f"    {note}")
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
    if note:
        print(note)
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
