from rest_framework import serializers
from apps.core.serializers import reconcile_gstin_and_state, validate_gstin_field, validate_state_field
from .models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine, StockMovement, StockUnit, Supplier


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]

    def validate_gstin(self, value):
        return validate_gstin_field(value)

    def validate_state_code(self, value):
        return validate_state_field(value)

    def validate(self, attrs):
        current = self.instance
        gstin = attrs.get("gstin", current.gstin if current else "")
        state = attrs.get("state_code", current.state_code if current else "")
        attrs["state_code"] = reconcile_gstin_and_state(gstin, state)
        return attrs


class PurchaseOrderLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseOrderLine
        fields = ["id", "product", "quantity", "received_quantity", "unit_cost", "tax_rate"]
        read_only_fields = ["id", "received_quantity"]

    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError("Purchase quantity must be at least 1.")
        return value


class PurchaseOrderSerializer(serializers.ModelSerializer):
    lines = PurchaseOrderLineSerializer(many=True, required=False)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_name", "order_date", "expected_date", "status", "notes", "subtotal", "tax_total", "grand_total", "lines", "created_by", "created_at"]
        read_only_fields = ["id", "number", "status", "subtotal", "tax_total", "grand_total", "created_by", "created_at"]

    @staticmethod
    def _recalculate(order):
        from decimal import Decimal, ROUND_HALF_UP
        subtotal = Decimal("0.00")
        tax_total = Decimal("0.00")
        for item in order.lines.all():
            base = (Decimal(item.quantity) * item.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            subtotal += base
            tax_total += (base * item.tax_rate / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        order.subtotal = subtotal
        order.tax_total = tax_total
        order.grand_total = subtotal + tax_total
        order.save(update_fields=["subtotal", "tax_total", "grand_total", "updated_at"])

    def create(self, validated_data):
        lines = validated_data.pop("lines", [])
        if not lines:
            raise serializers.ValidationError({"lines": "Add at least one purchase-order line."})
        from django.db import transaction
        from apps.core.numbering import next_number
        with transaction.atomic():
            order = PurchaseOrder.objects.create(number=next_number("purchase_order"), **validated_data)
            for row in lines:
                PurchaseOrderLine.objects.create(order=order, **row)
            self._recalculate(order)
        return order

    def update(self, instance, validated_data):
        from django.db import transaction
        if instance.status != PurchaseOrder.Status.DRAFT:
            raise serializers.ValidationError("Only draft purchase orders can be edited.")
        lines = validated_data.pop("lines", None)
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if lines is not None:
                instance.lines.all().delete()
                for row in lines:
                    PurchaseOrderLine.objects.create(order=instance, **row)
                if not lines:
                    raise serializers.ValidationError({"lines": "A purchase order must keep at least one line."})
                self._recalculate(instance)
        return instance


class StockUnitSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    class Meta:
        model = StockUnit
        fields = "__all__"
        read_only_fields = ["id", "received_at"]


class StockMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockMovement
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at"]


class GoodsReceiptLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = GoodsReceiptLine
        fields = ["id", "purchase_order_line", "quantity"]
        read_only_fields = ["id"]


class GoodsReceiptSerializer(serializers.ModelSerializer):
    lines = GoodsReceiptLineSerializer(many=True, write_only=True)
    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "purchase_order", "received_at", "reference", "notes", "received_by", "lines"]
        read_only_fields = ["id", "number", "received_at", "received_by"]

    def validate_lines(self, value):
        if not value:
            raise serializers.ValidationError("Add at least one receiving line.")
        ids = [row["purchase_order_line"].pk for row in value]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("A purchase-order line can appear only once in a receipt.")
        return value
