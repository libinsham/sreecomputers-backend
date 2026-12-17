from decimal import Decimal

from django.test import SimpleTestCase

from apps.core.words import amount_in_words, indian_format


class IndianAmountFormattingTests(SimpleTestCase):
    def test_indian_digit_grouping(self):
        self.assertEqual(indian_format(Decimal("123456789.5")), "12,34,56,789.50")
        self.assertEqual(indian_format(Decimal("999.999")), "1,000.00")

    def test_amount_in_words_with_paise(self):
        self.assertEqual(
            amount_in_words(Decimal("125450.75")),
            "Rupees One Lakh Twenty Five Thousand Four Hundred Fifty and Seventy Five Paise Only",
        )

    def test_zero_and_whole_rupee_amounts(self):
        self.assertEqual(amount_in_words(Decimal("0.00")), "Rupees Zero Only")
        self.assertEqual(amount_in_words(Decimal("10000000.00")), "Rupees One Crore Only")

    def test_negative_values_are_explicit(self):
        self.assertEqual(amount_in_words(Decimal("-12.50")), "Minus Rupees Twelve and Fifty Paise Only")
