from rest_framework import serializers
from decimal import Decimal, ROUND_HALF_UP
from .models import (CreditNote, CreditNoteLine, Invoice, InvoiceLine, Payment, PaymentAllocation,
                     Quotation, QuotationLine, SalesOrder, SalesOrderLine)
from apps.accounts.models import Role
from apps.crm.selectors import visible_customers


def _effective_product_tax_rate(product):
    """Return the product's applicable GST rate for estimates, never a client-supplied rate."""
    from apps.core.models import CompanySettings
    from apps.catalog.models import Product
    company = CompanySettings.load()
    if not company.gst_registered or product.tax_treatment != Product.TaxTreatment.TAXABLE:
        return Decimal("0.00")
    return Decimal(product.tax_rate)

class QuotationLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuotationLine
        fields = ["id", "product", "description", "quantity", "unit_price", "tax_rate"]
        read_only_fields = ["id"]

class QuotationSerializer(serializers.ModelSerializer):
    lines = QuotationLineSerializer(many=True, required=False)

    def validate_customer(self, value):
        request = self.context.get("request")
        if request and not visible_customers(request.user).filter(pk=value.pk).exists():
            raise serializers.ValidationError("You cannot create a quotation for a customer outside your access.")
        return value

    class Meta:
        model = Quotation
        fields = ["id", "number", "customer", "issue_date", "valid_until", "status", "notes", "total", "lines", "created_by", "created_at"]
        read_only_fields = ["id", "number", "status", "total", "created_by", "created_at"]
    def create(self, validated_data):
        lines = validated_data.pop("lines", [])
        from django.db import transaction
        from decimal import Decimal
        from apps.core.numbering import next_number
        with transaction.atomic():
            obj = Quotation.objects.create(number=next_number("quotation"), **validated_data)
            total = Decimal("0.00")
            for row in lines:
                row["tax_rate"] = _effective_product_tax_rate(row["product"])
                item = QuotationLine.objects.create(quotation=obj, **row)
                total += item.quantity * item.unit_price * (Decimal("1.00") + item.tax_rate / Decimal("100"))
            obj.total = total.quantize(Decimal("0.01")); obj.save(update_fields=["total"])
        return obj

    def update(self, instance, validated_data):
        if instance.status != Quotation.Status.DRAFT:
            raise serializers.ValidationError("Only draft quotations can be edited.")
        lines = validated_data.pop("lines", None)
        from django.db import transaction
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if lines is not None:
                instance.lines.all().delete()
                total = Decimal("0.00")
                for row in lines:
                    row["tax_rate"] = _effective_product_tax_rate(row["product"])
                    item = QuotationLine.objects.create(quotation=instance, **row)
                    total += item.quantity * item.unit_price * (Decimal("1.00") + item.tax_rate / Decimal("100"))
                instance.total = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                instance.save(update_fields=["total"])
        return instance

class SalesOrderLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalesOrderLine
        fields = ["id", "product", "description", "quantity", "unit_price", "tax_rate", "invoiced_quantity"]
        read_only_fields = ["id", "invoiced_quantity"]

class SalesOrderSerializer(serializers.ModelSerializer):
    lines = SalesOrderLineSerializer(many=True, required=False)
    customer_name = serializers.CharField(source="customer.name", read_only=True)

    def validate_customer(self, value):
        request = self.context.get("request")
        if request and not visible_customers(request.user).filter(pk=value.pk).exists():
            raise serializers.ValidationError("You cannot create a sales order for a customer outside your access.")
        return value

    def validate_quotation(self, value):
        request = self.context.get("request")
        if value and request and request.user.role in {Role.SALES_1, Role.SALES_2} and value.created_by_id != request.user.pk:
            raise serializers.ValidationError("You cannot link a quotation belonging to another salesperson.")
        return value

    class Meta:
        model = SalesOrder
        fields = ["id", "number", "customer", "customer_name", "quotation", "order_date", "status", "supply_mode", "ship_to_state_code", "notes", "total", "lines", "created_by", "created_at"]
        read_only_fields = ["id", "number", "status", "total", "created_by", "created_at"]
    def create(self, validated_data):
        lines = validated_data.pop("lines", [])
        from django.db import transaction
        from decimal import Decimal
        from apps.core.numbering import next_number
        with transaction.atomic():
            obj = SalesOrder.objects.create(number=next_number("sales_order"), **validated_data)
            total = Decimal("0.00")
            for row in lines:
                row["tax_rate"] = _effective_product_tax_rate(row["product"])
                item = SalesOrderLine.objects.create(order=obj, **row)
                total += item.quantity * item.unit_price * (Decimal("1.00") + item.tax_rate / Decimal("100"))
            obj.total = total.quantize(Decimal("0.01")); obj.save(update_fields=["total"])
        return obj

    def update(self, instance, validated_data):
        if instance.status != SalesOrder.Status.DRAFT:
            raise serializers.ValidationError("Only draft sales orders can be edited.")
        lines = validated_data.pop("lines", None)
        from django.db import transaction
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if lines is not None:
                instance.lines.all().delete()
                total = Decimal("0.00")
                for row in lines:
                    row["tax_rate"] = _effective_product_tax_rate(row["product"])
                    item = SalesOrderLine.objects.create(order=instance, **row)
                    total += item.quantity * item.unit_price * (Decimal("1.00") + item.tax_rate / Decimal("100"))
                instance.total = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                instance.save(update_fields=["total"])
        return instance

class InvoiceLineSerializer(serializers.ModelSerializer):
    serial_numbers = serializers.SerializerMethodField()
    class Meta:
        model = InvoiceLine
        fields = "__all__"
    def get_serial_numbers(self, obj): return list(obj.stock_units.values_list("serial_number", flat=True))

class InvoiceSerializer(serializers.ModelSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)
    customer_name = serializers.CharField(source="customer_name_snapshot", read_only=True)
    amount_paid = serializers.SerializerMethodField()
    amount_credited = serializers.SerializerMethodField()
    balance_due = serializers.SerializerMethodField()
    payment_history = serializers.SerializerMethodField()
    credit_note_history = serializers.SerializerMethodField()
    class Meta:
        model = Invoice
        fields = "__all__"
    def get_amount_paid(self, obj):
        from django.db.models import Sum
        return obj.payment_allocations.aggregate(v=Sum("amount"))["v"] or 0
    def get_amount_credited(self, obj):
        from django.db.models import Sum
        return obj.credit_notes.aggregate(v=Sum("grand_total"))["v"] or 0
    def get_balance_due(self, obj):
        return obj.grand_total - self.get_amount_paid(obj) - self.get_amount_credited(obj)

    def get_payment_history(self, obj):
        rows = obj.payment_allocations.select_related("payment").order_by("payment__payment_date", "payment_id")
        return [{
            "number": row.payment.number, "date": row.payment.payment_date,
            "method": row.payment.method, "reference": row.payment.reference,
            "payment_amount": row.payment.amount, "allocated_amount": row.amount,
        } for row in rows]

    def get_credit_note_history(self, obj):
        rows = obj.credit_notes.prefetch_related("lines").order_by("issue_date", "id")
        return [{
            "id": row.pk, "number": row.number, "date": row.issue_date,
            "reason": row.reason, "taxable_total": row.taxable_total,
            "tax_total": row.tax_total, "grand_total": row.grand_total,
        } for row in rows]

class PaymentAllocationInputSerializer(serializers.Serializer):
    invoice = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)

class PaymentSerializer(serializers.ModelSerializer):
    allocations = PaymentAllocationInputSerializer(many=True, write_only=True, required=False)
    class Meta:
        model = Payment
        fields = ["id", "number", "customer", "payment_date", "amount", "method", "reference", "notes", "allocations", "created_by", "created_at"]
        read_only_fields = ["id", "number", "created_by", "created_at"]

class CreditNoteLineInputSerializer(serializers.Serializer):
    invoice_line = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class CreditNoteLineSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="invoice_line.sku", read_only=True)
    class Meta:
        model = CreditNoteLine
        fields = ["id", "invoice_line", "sku", "quantity", "taxable_value", "tax_amount", "cgst_amount", "sgst_amount", "igst_amount", "line_total"]


class CreditNoteSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)
    customer_name = serializers.CharField(source="invoice.customer_name_snapshot", read_only=True)
    lines = CreditNoteLineSerializer(many=True, read_only=True)
    class Meta:
        model = CreditNote
        fields = ["id", "number", "invoice", "invoice_number", "customer_name", "issue_date", "reason", "taxable_total", "tax_total", "grand_total", "lines", "created_by", "created_at"]
        read_only_fields = fields
