import datetime

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.core import numbering
from apps.core.models import NumberSequence

d = datetime.date


class FinancialYearTests(TestCase):
    def test_financial_year_runs_april_to_march(self):
        cases = {d(2026, 4, 1): "2026-27", d(2026, 12, 31): "2026-27", d(2027, 1, 1): "2026-27", d(2027, 3, 31): "2026-27",
                 d(2027, 4, 1): "2027-28", d(2026, 3, 31): "2025-26", d(2099, 4, 1): "2099-00"}
        for day, label in cases.items():
            self.assertEqual(numbering.financial_year_label(numbering.financial_year_start(day)), label, day)

    def test_format_is_prefix_year_and_four_digit_number(self):
        self.assertEqual(numbering.next_number(numbering.INVOICE, d(2026, 4, 1)), "SC/2026-27/0001")
        self.assertEqual(numbering.next_number(numbering.INVOICE, d(2027, 3, 31)), "SC/2026-27/0002")
        self.assertEqual(numbering.format_number(numbering.INVOICE, 2026, 12345), "SC/2026-27/12345")  # grows past 4 digits, never truncates

    def test_numbering_restarts_each_financial_year(self):
        a = numbering.next_number(numbering.INVOICE, d(2027, 3, 31))
        b = numbering.next_number(numbering.INVOICE, d(2027, 4, 1))
        c = numbering.next_number(numbering.INVOICE, d(2027, 4, 2))
        self.assertEqual((a, b, c), ("SC/2026-27/0001", "SC/2027-28/0001", "SC/2027-28/0002"))
        self.assertEqual(numbering.next_number(numbering.INVOICE, d(2027, 1, 15)), "SC/2026-27/0002")

    def test_each_document_kind_has_its_own_sequence_and_prefix(self):
        day = d(2026, 6, 1)
        got = [numbering.next_number(k, day) for k in (numbering.INVOICE, numbering.QUOTATION, numbering.SALES_ORDER,
                                                         numbering.CREDIT_NOTE, numbering.PAYMENT, numbering.REFUND)]
        self.assertEqual(got, ["SC/2026-27/0001", "QT/2026-27/0001", "SO/2026-27/0001", "CN/2026-27/0001", "RC/2026-27/0001", "RF/2026-27/0001"])
        self.assertEqual(numbering.next_number(numbering.QUOTATION, day), "QT/2026-27/0002")
        self.assertEqual(numbering.next_number(numbering.INVOICE, day), "SC/2026-27/0002")

    def test_a_rolled_back_transaction_does_not_burn_a_number(self):
        day = d(2026, 6, 1)
        numbering.next_number(numbering.INVOICE, day)
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.assertEqual(numbering.next_number(numbering.INVOICE, day), "SC/2026-27/0002")
            raise RuntimeError("issuing failed after taking a number")
        self.assertEqual(numbering.next_number(numbering.INVOICE, day), "SC/2026-27/0002")  # no gap

    def test_defaults_to_today_in_india(self):
        number = numbering.next_number(numbering.INVOICE)
        from django.utils import timezone

        year = numbering.financial_year_label(numbering.financial_year_start(timezone.localdate()))
        self.assertTrue(number.startswith(f"SC/{year}/"))

    def test_the_database_refuses_two_counters_for_the_same_kind_and_year(self):
        NumberSequence.objects.create(kind="invoice", fy_start=2026)
        with self.assertRaises(IntegrityError), transaction.atomic():
            NumberSequence.objects.create(kind="invoice", fy_start=2026)

    def test_unknown_kinds_are_refused(self):
        with self.assertRaises(ValueError):
            numbering.next_number("receipt-voucher", d(2026, 6, 1))
