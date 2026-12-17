"""Indian number formatting: lakh / crore grouping and amount in words (for invoice totals)."""
from decimal import ROUND_HALF_UP, Decimal

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
         "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def indian_format(value):
    """1234567.5 -> '12,34,567.50'"""
    d = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    whole, frac = f"{abs(d):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return f"{sign}{whole}.{frac}"


def _below_thousand(n):
    words = []
    if n >= 100:
        words.append(_ONES[n // 100] + " Hundred")
        n %= 100
    if n >= 20:
        words.append(_TENS[n // 10] + ((" " + _ONES[n % 10]) if n % 10 else ""))
    elif n:
        words.append(_ONES[n])
    return " ".join(words)


def number_to_words(n):
    """Whole number -> words in the Indian system (crore, lakh, thousand)."""
    if n == 0:
        return "Zero"
    parts = []
    for unit, size in (("Crore", 10_000_000), ("Lakh", 100_000), ("Thousand", 1000)):
        if n >= size:
            parts.append(number_to_words(n // size) + " " + unit)
            n %= size
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def amount_in_words(value):
    """Decimal('129200.50') -> 'Rupees One Lakh Twenty Nine Thousand Two Hundred and Fifty Paise Only'"""
    d = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if d < 0:
        return "Minus " + amount_in_words(-d)
    rupees, paise = int(d), int((d - int(d)) * 100)
    text = f"Rupees {number_to_words(rupees)}"
    if paise:
        text += f" and {number_to_words(paise)} Paise"
    return text + " Only"
