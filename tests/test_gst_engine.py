from decimal import Decimal as D

from django.test import SimpleTestCase

from apps.core import gst


def line(qty, price, **kw):
    return gst.compute_line(qty, D(price), **kw)


class LineCalculationTests(SimpleTestCase):
    def test_intra_state_splits_the_rate_into_cgst_and_sgst(self):
        t = line(2, "1000.00", rate=D("18"), inter_state=False)
        self.assertEqual((t.gross, t.taxable, t.cgst, t.sgst, t.igst), (D("2000.00"), D("2000.00"), D("180.00"), D("180.00"), D("0.00")))
        self.assertEqual((t.cgst_rate, t.sgst_rate, t.igst_rate), (D("9"), D("9"), D("0.00")))
        self.assertEqual((t.tax, t.total), (D("360.00"), D("2360.00")))

    def test_inter_state_uses_igst_at_the_full_rate(self):
        t = line(2, "1000.00", rate=D("18"), inter_state=True)
        self.assertEqual((t.cgst, t.sgst, t.igst, t.total), (D("0.00"), D("0.00"), D("360.00"), D("2360.00")))
        self.assertEqual((t.cgst_rate, t.sgst_rate, t.igst_rate), (D("0.00"), D("0.00"), D("18")))

    def test_odd_rates_split_exactly(self):
        t = line(1, "1000.00", rate=D("5"))
        self.assertEqual((t.cgst_rate, t.cgst, t.sgst), (D("2.5"), D("25.00"), D("25.00")))

    def test_rounding_is_half_up_not_bankers(self):
        self.assertEqual(line(1, "0.10", rate=D("5"), inter_state=True).igst, D("0.01"))   # 0.005 -> 0.01
        self.assertEqual(line(1, "100.05", rate=D("5"), inter_state=True).igst, D("5.00"))  # 5.0025 -> 5.00
        self.assertEqual(line(1, "0.50", rate=D("12"), inter_state=True).igst, D("0.06"))   # 0.06 exactly

    def test_tax_is_rounded_per_component_so_intra_and_inter_can_differ_by_a_paisa(self):
        intra, inter = line(1, "0.05", rate=D("18")), line(1, "0.05", rate=D("18"), inter_state=True)
        self.assertEqual(intra.tax, D("0.00"))   # 0.0045 rounds to 0.00 twice
        self.assertEqual(inter.tax, D("0.01"))   # 0.0090 rounds to 0.01

    def test_exempt_nil_rated_and_non_gst_lines_carry_no_tax_whatever_the_rate_field_says(self):
        for treatment in (gst.TREATMENT_EXEMPT, gst.TREATMENT_NIL_RATED, gst.TREATMENT_NON_GST):
            t = line(3, "500.00", rate=D("18"), treatment=treatment)
            self.assertEqual((t.rate, t.cgst, t.sgst, t.igst, t.total, t.treatment), (D("0"), D("0.00"), D("0.00"), D("0.00"), D("1500.00"), treatment))

    def test_percentage_discount_reduces_the_taxable_value(self):
        t = line(3, "1000.00", rate=D("18"), inter_state=True, discount_percent=D("10"))
        self.assertEqual((t.gross, t.discount, t.taxable, t.igst, t.total), (D("3000.00"), D("300.00"), D("2700.00"), D("486.00"), D("3186.00")))

    def test_amount_discount_reduces_the_taxable_value(self):
        t = line(1, "1000.00", rate=D("18"), discount_amount=D("100.00"))
        self.assertEqual((t.taxable, t.cgst, t.sgst), (D("900.00"), D("81.00"), D("81.00")))

    def test_invalid_discounts_are_rejected(self):
        for kw in ({"discount_percent": D("101")}, {"discount_percent": D("-1")}, {"discount_amount": D("1000.01")},
                   {"discount_amount": D("-1")}, {"discount_percent": D("5"), "discount_amount": D("10")}):
            with self.assertRaises(gst.GstError, msg=str(kw)):
                line(1, "1000.00", rate=D("18"), **kw)

    def test_a_full_discount_is_allowed_and_leaves_no_tax(self):
        t = line(1, "1000.00", rate=D("18"), discount_percent=D("100"))
        self.assertEqual((t.taxable, t.tax, t.total), (D("0.00"), D("0.00"), D("0.00")))

    def test_invalid_quantities_and_prices_are_rejected(self):
        for qty in (0, -1, 1.5, None, True):
            with self.assertRaises(gst.GstError, msg=repr(qty)):
                gst.compute_line(qty, D("10"))
        with self.assertRaises(gst.GstError):
            line(1, "-0.01")

    def test_everything_is_decimal_never_float(self):
        t = line(3, "19.99", rate=D("18"))
        for value in (t.gross, t.discount, t.taxable, t.cgst, t.sgst, t.igst, t.tax, t.total):
            self.assertIsInstance(value, D)
        self.assertEqual(t.gross, D("59.97"))            # 3 x 19.99, no 59.970000000000006
        self.assertEqual(t.cgst, D("5.40"))               # 59.97 x 9% = 5.3973


class TotalsTests(SimpleTestCase):
    def lines(self):
        return [line(1, "1000.00", rate=D("18")), line(1, "333.33", rate=D("5")), line(1, "200.00", treatment=gst.TREATMENT_EXEMPT)]

    def test_each_line_is_taxed_separately_and_totals_are_sums_of_lines(self):
        a, b, c = self.lines()
        self.assertEqual((a.total, b.total, c.total), (D("1180.00"), D("349.99"), D("200.00")))  # 333.33 @2.5% = 8.33325 -> 8.33 each
        t = gst.compute_totals([a, b, c])
        self.assertEqual((t.taxable, t.cgst, t.sgst, t.igst), (D("1533.33"), D("98.33"), D("98.33"), D("0.00")))
        self.assertEqual(t.tax, D("196.66"))

    def test_grand_total_is_rounded_to_the_rupee_with_an_explicit_round_off(self):
        t = gst.compute_totals(self.lines())
        self.assertEqual((t.round_off, t.grand_total), (D("0.01"), D("1730.00")))  # 1729.99 -> 1730

    def test_round_off_rounds_half_up_at_fifty_paise(self):
        up = gst.compute_totals([line(1, "1729.50", treatment=gst.TREATMENT_EXEMPT)])
        down = gst.compute_totals([line(1, "1728.49", treatment=gst.TREATMENT_EXEMPT)])
        self.assertEqual((up.grand_total, up.round_off), (D("1730.00"), D("0.50")))
        self.assertEqual((down.grand_total, down.round_off), (D("1728.00"), D("-0.49")))

    def test_whole_rupee_totals_have_no_round_off(self):
        t = gst.compute_totals([line(2, "1000.00", rate=D("18"))])
        self.assertEqual((t.round_off, t.grand_total), (D("0.00"), D("2360.00")))

    def test_empty_document(self):
        t = gst.compute_totals([])
        self.assertEqual((t.taxable, t.tax, t.grand_total, t.round_off), (D("0.00"),) * 2 + (D("0.00"), D("0.00")))


class PlaceOfSupplyTests(SimpleTestCase):
    def test_goods_collected_at_the_shop_are_intra_state_even_for_a_customer_registered_elsewhere(self):
        self.assertEqual(gst.determine_place_of_supply("33", gst.SUPPLY_COUNTER, "", "27"), ("33", False))

    def test_delivered_goods_follow_the_delivery_state(self):
        self.assertEqual(gst.determine_place_of_supply("33", gst.SUPPLY_DELIVERY, "27", "33"), ("27", True))   # shipped away
        self.assertEqual(gst.determine_place_of_supply("33", gst.SUPPLY_DELIVERY, "33", "27"), ("33", False))  # billed elsewhere, shipped here
        self.assertEqual(gst.determine_place_of_supply("33", gst.SUPPLY_DELIVERY, "", "29"), ("29", True))     # falls back to billing state

    def test_missing_or_invalid_information_is_an_error(self):
        for args in (("", gst.SUPPLY_COUNTER, "", ""), ("33", gst.SUPPLY_DELIVERY, "", ""), ("33", "pickup", "", ""),
                     ("33", gst.SUPPLY_DELIVERY, "XX", "")):
            with self.assertRaises(gst.GstError, msg=str(args)):
                gst.determine_place_of_supply(*args)


def make_gstin(prefix14):
    return prefix14 + gst.gstin_check_char(prefix14)


class GstinTests(SimpleTestCase):
    def test_published_sample_gstins_pass(self):
        for g in ("27AAPFU0939F1ZV", "29AAGCB7383J1Z4"):
            self.assertEqual(gst.validate_gstin(g), g)

    def test_generated_gstin_passes_and_input_is_normalised(self):
        g = make_gstin("33AAAAA0000A1Z")
        self.assertEqual(gst.validate_gstin(f"  {g.lower()[:5]} {g[5:]} "), g)

    def test_blank_is_allowed_and_means_unregistered(self):
        self.assertEqual(gst.validate_gstin(""), "")
        self.assertEqual(gst.validate_gstin(None), "")

    def test_bad_format_unknown_state_and_wrong_check_character_are_rejected(self):
        good = make_gstin("33AAAAA0000A1Z")
        wrong = good[:-1] + ("A" if good[-1] != "A" else "B")
        for bad in ("33AAAAA0000A1", good + "1", "3AAAAAA0000A1Z5", make_gstin("00AAAAA0000A1Z"), wrong):
            with self.assertRaises(gst.GstError, msg=bad):
                gst.validate_gstin(bad)
        self.assertEqual(gst.validate_gstin(wrong, enforce_checksum=False), wrong)  # format still fine when the switch is off
        with self.assertRaises(gst.GstError):
            gst.validate_gstin("NOTAGSTIN", enforce_checksum=False)

    def test_state_is_the_first_two_digits(self):
        self.assertEqual(gst.state_from_gstin("27AAPFU0939F1ZV"), "27")
        self.assertEqual(gst.state_from_gstin(""), "")

    def test_tamil_nadu_is_listed(self):
        self.assertEqual(gst.STATES["33"], "Tamil Nadu")
