
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.crm.models import Customer
from apps.catalog.models import Product
from apps.inventory.models import StockUnit


# ============================================================
# QUOTATIONS
# ============================================================

class Quotation(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        CONVERTED = "converted", "Converted"

    number = models.CharField(max_length=32, unique=True, blank=True)

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="quotations",
    )

    issue_date = models.DateField()
    valid_until = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    notes = models.TextField(blank=True)

    total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(auto_now_add=True)


class QuotationLine(models.Model):

    quotation = models.ForeignKey(
        Quotation,
        on_delete=models.CASCADE,
        related_name="lines",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
    )

    description = models.CharField(max_length=240, blank=True)
    quantity = models.PositiveIntegerField()

    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
    )


# ============================================================
# SALES ORDERS
# ============================================================

class SalesOrder(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONFIRMED = "confirmed", "Confirmed"
        PARTIAL = "partially_invoiced", "Partially invoiced"
        INVOICED = "invoiced", "Invoiced"
        CANCELLED = "cancelled", "Cancelled"

    number = models.CharField(max_length=32, unique=True, blank=True)

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="sales_orders",
    )

    quotation = models.ForeignKey(
        Quotation,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    order_date = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    supply_mode = models.CharField(
        max_length=12,
        default="counter",
    )

    ship_to_state_code = models.CharField(
        max_length=2,
        blank=True,
    )

    notes = models.TextField(blank=True)

    total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(auto_now_add=True)


class SalesOrderLine(models.Model):

    order = models.ForeignKey(
        SalesOrder,
        on_delete=models.CASCADE,
        related_name="lines",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
    )

    description = models.CharField(max_length=240, blank=True)

    quantity = models.PositiveIntegerField()

    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    invoiced_quantity = models.PositiveIntegerField(default=0)


# ============================================================
# PROFORMA INVOICES
# ============================================================

class ProformaInvoice(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        CONVERTED = "converted", "Converted"
        CANCELLED = "cancelled", "Cancelled"

    number = models.CharField(
        max_length=32,
        unique=True,
        blank=True,
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="proforma_invoices",
    )

    issue_date = models.DateField()
    valid_until = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    # Company details captured when the document is created.
    company_name_snapshot = models.CharField(max_length=200, blank=True)
    company_gstin_snapshot = models.CharField(max_length=15, blank=True)
    company_address_snapshot = models.TextField(blank=True)
    company_phone_snapshot = models.CharField(max_length=24, blank=True)
    company_email_snapshot = models.EmailField(blank=True)
    company_bank_details_snapshot = models.TextField(blank=True)
    company_invoice_terms_snapshot = models.TextField(blank=True)

    # Customer details captured when the document is created.
    customer_name_snapshot = models.CharField(max_length=200, blank=True)
    customer_gstin_snapshot = models.CharField(max_length=15, blank=True)
    customer_phone_snapshot = models.CharField(max_length=24, blank=True)
    customer_email_snapshot = models.EmailField(blank=True)
    customer_billing_address_snapshot = models.TextField(blank=True)

    # Supply and GST information.
    place_of_supply_code = models.CharField(max_length=2, blank=True)
    place_of_supply_name = models.CharField(max_length=80, blank=True)

    supply_mode = models.CharField(
        max_length=12,
        default="counter",
    )

    taxable_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    cgst_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    sgst_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    igst_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    tax_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    round_off = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    grand_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    notes = models.TextField(blank=True)
    terms = models.TextField(blank=True)

    # Soft delete: documents remain in the database.
    is_deleted = models.BooleanField(
        default=False,
        db_index=True,
    )

    deleted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="created_proforma_invoices",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issue_date", "-id"]
        indexes = [
            models.Index(
                fields=["status", "is_deleted"],
                name="proforma_status_deleted_idx",
            ),
        ]

    def __str__(self):
        return self.number or f"Proforma #{self.pk}"


class ProformaInvoiceLine(models.Model):

    proforma = models.ForeignKey(
        ProformaInvoice,
        on_delete=models.CASCADE,
        related_name="lines",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
    )

    description = models.CharField(max_length=240, blank=True)

    quantity = models.PositiveIntegerField()

    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    taxable_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    cgst = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    sgst = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    igst = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    tax_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    line_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    def __str__(self):
        return f"{self.proforma.number} - {self.product}"


# ============================================================
# GST TAX INVOICES
# ============================================================

class Invoice(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued"
        PARTIAL = "partially_paid", "Partially paid"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    number = models.CharField(
        max_length=32,
        unique=True,
        blank=True,
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    order = models.ForeignKey(
        SalesOrder,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    # Optional link to the source Proforma Invoice.
    proforma = models.ForeignKey(
        ProformaInvoice,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="converted_invoices",
    )

    issue_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    # Company snapshots.
    company_name_snapshot = models.CharField(max_length=200, blank=True)
    company_gstin_snapshot = models.CharField(max_length=15, blank=True)
    company_gst_registered_snapshot = models.BooleanField(default=True)
    company_address_snapshot = models.TextField(blank=True)
    company_phone_snapshot = models.CharField(max_length=24, blank=True)
    company_email_snapshot = models.EmailField(blank=True)
    company_bank_details_snapshot = models.TextField(blank=True)
    company_invoice_terms_snapshot = models.TextField(blank=True)

    # Customer snapshots.
    customer_name_snapshot = models.CharField(max_length=200, blank=True)
    customer_gstin_snapshot = models.CharField(max_length=15, blank=True)
    customer_phone_snapshot = models.CharField(max_length=24, blank=True)
    customer_email_snapshot = models.EmailField(blank=True)
    customer_billing_address_snapshot = models.TextField(blank=True)

    place_of_supply_code = models.CharField(max_length=2, blank=True)
    place_of_supply_name = models.CharField(max_length=80, blank=True)

    supply_mode = models.CharField(
        max_length=12,
        default="counter",
    )

    taxable_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    cgst_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    sgst_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    igst_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    round_off = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    grand_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    cancellation_reason = models.TextField(blank=True)

    # Soft delete is intended for eligible drafts only.
    is_deleted = models.BooleanField(
        default=False,
        db_index=True,
    )

    deleted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="created_invoices",
    )

    issued_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issue_date", "-id"]
        indexes = [
            models.Index(
                fields=["status", "is_deleted"],
                name="invoice_status_deleted_idx",
            ),
        ]

    def __str__(self):
        return self.number or f"Invoice #{self.pk}"


class InvoiceLine(models.Model):

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="lines",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
    )

    product_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=64)
    hsn_sac = models.CharField(max_length=16, blank=True)

    quantity = models.PositiveIntegerField()

    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    taxable_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
    )

    tax_treatment = models.CharField(
        max_length=12,
        default="taxable",
    )

    cgst = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    sgst = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    igst = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    line_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    stock_units = models.ManyToManyField(
        StockUnit,
        blank=True,
        related_name="invoice_lines",
    )


# ============================================================
# CREDIT NOTES
# ============================================================

class CreditNote(models.Model):

    number = models.CharField(
        max_length=32,
        unique=True,
        blank=True,
    )

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="credit_notes",
    )

    issue_date = models.DateField()
    reason = models.TextField()

    taxable_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    tax_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    grand_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(auto_now_add=True)


class CreditNoteLine(models.Model):

    credit_note = models.ForeignKey(
        CreditNote,
        on_delete=models.CASCADE,
        related_name="lines",
    )

    invoice_line = models.ForeignKey(
        InvoiceLine,
        on_delete=models.PROTECT,
    )

    quantity = models.PositiveIntegerField()

    taxable_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    tax_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    cgst_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    sgst_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    igst_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    line_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )


# ============================================================
# PAYMENTS
# ============================================================

class Payment(models.Model):

    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        UPI = "upi", "UPI"
        BANK = "bank", "Bank transfer"
        CARD = "card", "Card"
        CHEQUE = "cheque", "Cheque"

    number = models.CharField(
        max_length=32,
        unique=True,
        blank=True,
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    payment_date = models.DateField()

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    method = models.CharField(
        max_length=12,
        choices=Method.choices,
    )

    reference = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    created_at = models.DateTimeField(auto_now_add=True)


class PaymentAllocation(models.Model):

    payment = models.ForeignKey(
        Payment,
        on_delete=models.CASCADE,
        related_name="allocations",
    )

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="payment_allocations",
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_allocation_positive",
            )
        ]
