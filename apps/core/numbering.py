"""Server-side, gap-free, per-financial-year document numbering.

Financial year: 1 April - 31 March. Numbers restart at 0001 each year. Kinds have separate sequences.
The counter row is locked (SELECT ... FOR UPDATE) inside the caller's transaction, so concurrent requests cannot
get the same number, and a rolled-back transaction does not burn a number.
"""
from django.db import transaction
from django.utils import timezone

from .models import NumberSequence

INVOICE, QUOTATION, SALES_ORDER, CREDIT_NOTE, PAYMENT, REFUND, PURCHASE_ORDER, GOODS_RECEIPT, PROFORMA_INVOICE = (
    "invoice", "quotation", "sales_order", "credit_note", "payment", "refund",
    "purchase_order", "goods_receipt", "proforma_invoice",
)
PREFIXES = {
    INVOICE: "SC",
    QUOTATION: "QT",
    SALES_ORDER: "SO",
    CREDIT_NOTE: "CN",
    PAYMENT: "RC",
    REFUND: "RF",
    PURCHASE_ORDER: "PO",
    GOODS_RECEIPT: "GRN",
    PROFORMA_INVOICE: "PI",
}


def financial_year_start(day):
    return day.year if day.month >= 4 else day.year - 1


def financial_year_label(start_year):
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def format_number(kind, start_year, n):
    return f"{PREFIXES[kind]}/{financial_year_label(start_year)}/{n:04d}"


@transaction.atomic
def next_number(kind, on_date=None):
    """Allocate the next number of `kind` for the financial year containing `on_date` (default: today, Asia/Kolkata)."""
    if kind not in PREFIXES:
        raise ValueError(f"Unknown numbering kind {kind!r}")
    start = financial_year_start(on_date or timezone.localdate())
    NumberSequence.objects.get_or_create(kind=kind, fy_start=start)
    seq = NumberSequence.objects.select_for_update().get(kind=kind, fy_start=start)
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return format_number(kind, start, seq.last_number)
