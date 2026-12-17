"""GST calculation engine (pure functions, Decimal arithmetic only).

DEFAULT RULES, to be validated against Sree Computers' registration and current GST law before production billing:
- Unit prices are tax-EXCLUSIVE.
- Every amount is rounded to 0.01 with ROUND_HALF_UP; tax is rounded per line and per component.
- Intra-state: CGST and SGST each at half the rate. Inter-state: IGST at the full rate.
- The invoice total is rounded to the nearest rupee and the difference is shown as an explicit round-off.
- Place of supply for goods: collected at the shop -> the shop's state; delivered/shipped -> the delivery state.
  (Not modelled: bill-to/ship-to on a third party's direction, SEZ, exports, services, reverse charge, cess.)
"""
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
TWO_PLACES = Decimal("0.01")
ONE_RUPEE = Decimal("1")

# GST state / UT codes (verify against the current official list before production use).
STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other Territory", "99": "Centre Jurisdiction",
}

SUPPLY_COUNTER = "counter"      # customer collects at the shop
SUPPLY_DELIVERY = "delivery"    # goods are delivered / shipped to the customer
SUPPLY_MODES = (SUPPLY_COUNTER, SUPPLY_DELIVERY)

TREATMENT_TAXABLE = "taxable"
TREATMENT_NIL_RATED = "nil_rated"
TREATMENT_EXEMPT = "exempt"
TREATMENT_NON_GST = "non_gst"


class GstError(ValueError):
    """Invalid GST input (bad GSTIN, impossible discount, no place of supply...)."""


def money(value):
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------------------------- GSTIN
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_RE = re.compile(r"^(\d{2})[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def gstin_check_char(first14):
    total = 0
    for i, ch in enumerate(first14):
        product = _CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _CHARS[(36 - total % 36) % 36]


def normalize_gstin(raw):
    return "".join((raw or "").split()).upper()


def validate_gstin(raw, enforce_checksum=True):
    """Returns the normalised GSTIN ('' for blank) or raises GstError."""
    value = normalize_gstin(raw)
    if not value:
        return ""
    match = _GSTIN_RE.match(value)
    if not match:
        raise GstError("GSTIN must be 15 characters in the official format, e.g. 33AAAAA0000A1Z5.")
    if match.group(1) not in STATES:
        raise GstError(f"GSTIN starts with {match.group(1)}, which is not a valid state code.")
    if enforce_checksum and gstin_check_char(value[:14]) != value[14]:
        raise GstError("The GSTIN check character does not match. Please re-check the number.")
    return value


def state_from_gstin(gstin):
    return gstin[:2] if gstin else ""


# ---------------------------------------------------------------------------------------------- place of supply
def determine_place_of_supply(company_state, supply_mode, ship_to_state="", customer_state=""):
    """Returns (place_of_supply_state_code, is_inter_state)."""
    if not company_state:
        raise GstError("The company's registered state is not configured.")
    if supply_mode == SUPPLY_COUNTER:
        place = company_state  # goods handed over at the shop: place of supply is where the goods are
    elif supply_mode == SUPPLY_DELIVERY:
        place = ship_to_state or customer_state
        if not place:
            raise GstError("A delivery state (ship-to or customer state) is required for delivered goods.")
    else:
        raise GstError(f"Unknown supply mode {supply_mode!r}.")
    if place not in STATES:
        raise GstError(f"{place!r} is not a valid state code.")
    return place, place != company_state


# ---------------------------------------------------------------------------------------------- calculation
@dataclass(frozen=True)
class LineTax:
    gross: Decimal
    discount: Decimal
    taxable: Decimal
    treatment: str
    rate: Decimal
    cgst_rate: Decimal
    sgst_rate: Decimal
    igst_rate: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal

    @property
    def tax(self):
        return self.cgst + self.sgst + self.igst

    @property
    def total(self):
        return self.taxable + self.tax


def compute_line(quantity, unit_price, *, treatment=TREATMENT_TAXABLE, rate=ZERO, inter_state=False,
                 discount_percent=None, discount_amount=None):
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        raise GstError("Quantity must be a positive whole number.")
    unit_price = Decimal(unit_price)
    if unit_price < 0:
        raise GstError("Unit price cannot be negative.")
    gross = money(quantity * unit_price)
    if discount_percent is not None and discount_amount not in (None, 0, Decimal("0"), ZERO):
        raise GstError("Give a discount percentage or a discount amount, not both.")
    if discount_percent is not None:
        pct = Decimal(discount_percent)
        if not (Decimal(0) <= pct <= HUNDRED):
            raise GstError("Discount percentage must be between 0 and 100.")
        discount = money(gross * pct / HUNDRED)
    else:
        discount = money(discount_amount or 0)
        if discount < 0:
            raise GstError("Discount cannot be negative.")
    if discount > gross:
        raise GstError("Discount cannot exceed the line amount.")
    taxable = gross - discount

    rate = Decimal(rate)
    if treatment != TREATMENT_TAXABLE:
        rate = ZERO
    cgst_rate = sgst_rate = igst_rate = ZERO
    cgst = sgst = igst = ZERO
    if rate > 0:
        if inter_state:
            igst_rate = rate
            igst = money(taxable * rate / HUNDRED)
        else:
            cgst_rate = sgst_rate = rate / 2
            cgst = money(taxable * cgst_rate / HUNDRED)
            sgst = money(taxable * sgst_rate / HUNDRED)
    return LineTax(gross, discount, taxable, treatment, rate, cgst_rate, sgst_rate, igst_rate, cgst, sgst, igst)


@dataclass(frozen=True)
class Totals:
    gross: Decimal
    discount: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    tax: Decimal
    round_off: Decimal
    grand_total: Decimal


def compute_totals(lines):
    """lines: iterable of LineTax-like objects. The grand total is rounded to the nearest rupee."""
    lines = list(lines)
    gross = sum((l.gross for l in lines), ZERO)
    discount = sum((l.discount for l in lines), ZERO)
    taxable = sum((l.taxable for l in lines), ZERO)
    cgst, sgst, igst = (sum((getattr(l, f) for l in lines), ZERO) for f in ("cgst", "sgst", "igst"))
    before = taxable + cgst + sgst + igst
    rounded = before.quantize(ONE_RUPEE, rounding=ROUND_HALF_UP)
    return Totals(gross, discount, taxable, cgst, sgst, igst, cgst + sgst + igst, money(rounded - before), money(rounded))
