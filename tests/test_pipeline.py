"""Known input, hand-calculated output. Run: ./.venv/bin/python -m unittest discover tests

Each folder in fake_statements/ holds one edge case and only the rows that show it. The
layout copies real Chase, Capital One and Amex exports; every value is invented. Work out
expected numbers by hand from the CSV; never paste in what the app printed.
"""

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import categorizer  # noqa: E402
import chart  # noqa: E402
import loader  # noqa: E402
import main  # noqa: E402

FAKE_STATEMENTS = ROOT / "tests" / "fake_statements"
TAGS = {
    "QFC": "groceries",
    "ACME CORP": "other",
    "ZELLE": "transfers",
    "VENMO": "transfers",
    "COSTCO GAS": "gas",
    "COSTCO WHSE": "groceries",
    "DISCOVER E-PAYMENT": "credit card payment",
    "DIRECTPAY FULL BALANCE": "credit card payment",
    "CAPITAL ONE AUTOPAY PYMT": "credit card payment",
    "AUTOPAY PAYMENT": "credit card payment",
    "ACME CAF": "dining",
}


def load(case):
    """Load one case, from a copy because the loader renames files in place."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / case
        shutil.copytree(FAKE_STATEMENTS / case, folder)
        with contextlib.redirect_stdout(io.StringIO()):
            df, _ = loader.load_transactions(str(folder))
    return categorizer.apply_categories(df, TAGS)


class PipelineTest(unittest.TestCase):
    def check(self, df, *, spent, income):
        got_income, got_spent = main.flows(df)
        self.assertAlmostEqual(got_spent, spent, places=2)
        self.assertAlmostEqual(got_income, income, places=2)
        # The charts must always add up to the summary.
        charted = chart.spending_breakdown(df).sum() + chart.over_refunded(df).sum()
        self.assertAlmostEqual(charted, spent, places=2)
        self.assertAlmostEqual(chart.income_breakdown(df)[0].sum(), income, places=2)

    def check_boundary(self, case, period, before, after):
        """$1 falls on the last day of one period, $2 on the first day of the next."""
        df = load(case)
        for anchor, spent in ((before, 1), (after, 2)):
            start, end, _ = main.period_bounds(pd.Timestamp(anchor), period)
            self.check(df[df["date"].between(start, end)], spent=spent, income=0)

    def test_chase_basic(self):
        df = load("chase_basic")
        self.assertEqual(set(df["account"]), {"Chase"})
        self.check(df, spent=10, income=100)

    def test_file_with_no_transactions(self):
        """A quiet month exports just a header; it must not disturb other files."""
        self.check(load("empty_month"), spent=10, income=0)

    def test_capital_one_debit_is_spending(self):
        df = load("capital_one_basic")
        self.assertEqual(set(df["account"]), {"Capital One"})
        self.check(df, spent=20, income=0)

    def test_capital_one_credit_is_money_in(self):
        df = load("capital_one_payment")
        self.assertEqual(df["amount"].tolist(), [50])
        self.check(df, spent=0, income=0)

    def test_amex_purchase_is_spending(self):
        df = load("amex_basic")  # exported as positive, name cut at 20 characters
        self.assertEqual(set(df["account"]), {"Amex"})
        self.assertEqual(df["merchant"].tolist(), ["ACME CAF SEATTLE"])
        self.check(df, spent=20, income=0)

    def test_amex_payment_is_ignored(self):
        df = load("amex_payment")
        self.assertEqual(df["amount"].tolist(), [50])
        self.check(df, spent=0, income=0)

    def test_amex_refund_lowers_spending(self):
        df = load("amex_refund")
        self.check(df, spent=20 - 15, income=0)
        self.assertEqual(main.refund_total(df), 15)

    def test_amex_same_purchase_twice_counts_twice(self):
        self.check(load("amex_same_purchase_twice"), spent=5 + 5, income=0)

    def test_amex_overlapping_downloads_count_once(self):
        self.check(load("amex_overlapping_downloads"), spent=10, income=0)

    def test_amex_file_with_no_transactions(self):
        self.check(load("amex_empty_month"), spent=10, income=0)

    def test_card_payment_counts_on_neither_side(self):
        df = load("card_payment")
        self.assertEqual(len(df), 2)
        self.check(df, spent=0, income=0)

    def test_credit_card_refund_lowers_spending(self):
        self.check(load("credit_card_refund"), spent=20 - 15, income=0)

    def test_debit_card_refund_lowers_spending(self):
        df = load("debit_card_refund")
        self.check(df, spent=100 - 40, income=0)
        self.assertEqual(main.refund_total(df), 40)

    def test_refund_without_its_purchase(self):
        """The purchase was in an earlier period, so groceries end up below zero."""
        df = load("refund_only")
        self.check(df, spent=-15, income=0)
        self.assertTrue(chart.spending_breakdown(df).empty)
        self.assertIn("Groceries: $15.00", chart.over_refunded_note(df))

    def test_overlapping_downloads_count_once(self):
        self.check(load("overlapping_downloads"), spent=10, income=0)

    def test_same_purchase_twice_counts_twice(self):
        self.check(load("same_purchase_twice"), spent=5 + 5, income=0)

    def test_week_boundary(self):
        self.check_boundary("week_boundary", "week", "2026-06-07", "2026-06-08")

    def test_month_boundary(self):
        self.check_boundary("month_boundary", "month", "2026-06-30", "2026-07-01")

    def test_year_boundary(self):
        self.check_boundary("year_boundary", "year", "2025-12-31", "2026-01-01")

    def test_untagged_merchant_is_never_guessed(self):
        df = load("untagged_merchant")
        self.assertTrue(df["category"].isna().all())
        self.assertEqual(len(categorizer.pending_merchants(df, TAGS)), 1)

    def test_one_brand_two_categories(self):
        df = load("one_brand_two_categories")
        self.assertEqual(
            chart.spending_breakdown(df).to_dict(), {"groceries": 40, "gas": 30}
        )

    def test_transfers_received_are_one_labeled_income_source(self):
        df = load("zelle_senders")
        self.check(df, spent=0, income=25 + 10)
        self.assertEqual(chart.income_breakdown(df)[0].to_dict(), {"Transfers": 25 + 10})
        self.assertEqual(main.transfers_received(df), 25 + 10)

    def test_transfer_sent_is_spending(self):
        df = load("transfer_sent")
        self.check(df, spent=25, income=0)
        self.assertEqual(chart.spending_breakdown(df).to_dict(), {"transfers": 25})

    def test_zelle_senders_are_one_income_source(self):
        df = categorizer.apply_categories(load("zelle_senders"), {"ZELLE": "other"})
        self.assertEqual(chart.income_breakdown(df)[0].to_dict(), {"Zelle": 25 + 10})


class MerchantNameTest(unittest.TestCase):
    def test_payment_service_prefix_is_not_the_merchant(self):
        for raw in ("UEP*ACME SUSHI", "PAR*ACME SUSHI", "MED*ACME SUSHI", "WL *ACME SUSHI"):
            self.assertEqual(categorizer.normalize(raw), "ACME SUSHI")


class SuggestionTest(unittest.TestCase):
    def test_shared_brand_is_suggested(self):
        tags = {"IKEA SEATTLE": "retail"}
        self.assertEqual(categorizer.suggest("IKEA RENTON", tags), ("IKEA SEATTLE", "IKEA"))

    def test_shared_city_is_not_suggested(self):
        tags = {"SEATTLE CITY LIGHT": "electricity", "ACME CAFE SEATTLE": "dining"}
        self.assertIsNone(categorizer.suggest("SEATTLE MONORAIL", tags))


class ChartColorsTest(unittest.TestCase):
    def test_every_category_has_its_own_color(self):
        colors = chart.CATEGORY_COLORS
        self.assertEqual(set(colors), set(chart.PIE_CATEGORIES))
        self.assertEqual(len(set(colors.values())), len(colors))


class UploadStatusTest(unittest.TestCase):
    def status(self, newest, today):
        df = pd.DataFrame({"account": ["Chase"], "date": [pd.Timestamp(newest)]})
        return main.upload_status(df, today)["accounts"]["Chase"]

    def test_downloaded_and_current_months_are_not_missing(self):
        status = self.status(newest="2026-06-30", today="2026-07-15")
        self.assertEqual(status["missing"], [])
        self.assertIsNone(status["maybe_partial"])
        self.assertIsNone(status["download"])

    def test_one_complete_month_missing(self):
        status = self.status(newest="2026-06-30", today="2026-08-15")
        self.assertEqual([m[0] for m in status["missing"]], ["July 2026"])
        self.assertEqual(
            status["download"], (pd.Timestamp("2026-07-01"), pd.Timestamp("2026-07-31"))
        )

    def test_month_that_stops_early_is_flagged_but_not_missing(self):
        status = self.status(newest="2026-06-10", today="2026-07-15")
        self.assertEqual(status["missing"], [])
        self.assertEqual(status["maybe_partial"], ("June 2026", pd.Timestamp("2026-06-10")))
        self.assertEqual(
            status["download"], (pd.Timestamp("2026-06-01"), pd.Timestamp("2026-06-30"))
        )

    def test_current_bank_does_not_hide_a_gap_in_another(self):
        df = pd.DataFrame({
            "account": ["Capital One", "Chase"],
            "date": [pd.Timestamp("2026-07-31"), pd.Timestamp("2026-06-30")],
        })
        accounts = main.upload_status(df, "2026-08-15")["accounts"]
        self.assertEqual(accounts["Capital One"]["missing"], [])
        self.assertEqual([m[0] for m in accounts["Chase"]["missing"]], ["July 2026"])

    def test_gap_across_new_year(self):
        status = self.status(newest="2025-11-30", today="2026-02-10")
        self.assertEqual(
            [m[0] for m in status["missing"]], ["December 2025", "January 2026"]
        )


if __name__ == "__main__":
    unittest.main()
