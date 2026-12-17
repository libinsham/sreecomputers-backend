from django.contrib import admin
from .models import CreditNote, CreditNoteLine, Invoice, InvoiceLine, Payment, PaymentAllocation, Quotation, QuotationLine, SalesOrder, SalesOrderLine


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0
    readonly_fields = ("product_name", "sku", "hsn_sac", "quantity", "unit_price", "taxable_value", "tax_rate", "cgst", "sgst", "igst", "line_total")

@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "customer_name_snapshot", "issue_date", "status", "grand_total")
    list_filter = ("status", "issue_date")
    search_fields = ("number", "customer_name_snapshot", "customer_gstin_snapshot")
    readonly_fields = tuple(field.name for field in Invoice._meta.fields)
    inlines = [InvoiceLineInline]

admin.site.register([Quotation, QuotationLine, SalesOrder, SalesOrderLine, InvoiceLine, Payment, PaymentAllocation, CreditNote, CreditNoteLine])
