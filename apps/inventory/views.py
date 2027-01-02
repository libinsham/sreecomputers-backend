
from django.db import transaction
from django.db.models import F, Sum

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import audit
from apps.catalog.models import Product
from apps.core.numbering import next_number
from apps.core.permissions import InventoryPermission

from .models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    StockMovement,
    StockUnit,
    Supplier,
)

from .serializers import (
    GoodsReceiptSerializer,
    PurchaseOrderSerializer,
    StockMovementSerializer,
    StockUnitSerializer,
    SupplierSerializer,
)


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [InventoryPermission]

    search_fields = ["name", "contact_person", "phone", "email", "gstin"]
    filterset_fields = ["is_active", "state_code"]

    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)

        audit.record(
            audit.SUPPLIER_CREATED,
            actor=self.request.user,
            target=obj,
            request=self.request,
        )

    def perform_update(self, serializer):
        obj = serializer.save()

        audit.record(
            audit.SUPPLIER_UPDATED,
            actor=self.request.user,
            target=obj,
            request=self.request,
        )


class PurchaseOrderViewSet(viewsets.ModelViewSet):
    queryset = (
        PurchaseOrder.objects
        .select_related("supplier")
        .prefetch_related("lines__product")
    )

    serializer_class = PurchaseOrderSerializer
    permission_classes = [InventoryPermission]

    search_fields = ["number", "supplier__name"]
    filterset_fields = ["status", "supplier"]

    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)

        audit.record(
            audit.PURCHASE_CREATED,
            actor=self.request.user,
            target=obj,
            request=self.request,
        )

    def perform_update(self, serializer):
        obj = serializer.save()

        audit.record(
            "purchase.updated",
            actor=self.request.user,
            target=obj,
            request=self.request,
        )

    @action(detail=True, methods=["post"], url_path="mark-ordered")
    @transaction.atomic
    def mark_ordered(self, request, pk=None):
        po = self.get_object()

        if po.status != PurchaseOrder.Status.DRAFT:
            raise ValidationError(
                "Only draft purchase orders can be marked ordered."
            )

        if not po.lines.exists():
            raise ValidationError(
                "Add at least one product before ordering."
            )

        po.status = PurchaseOrder.Status.ORDERED
        po.save(update_fields=["status", "updated_at"])

        audit.record(
            audit.PURCHASE_ORDERED,
            actor=request.user,
            target=po,
            request=request,
        )

        return Response(self.get_serializer(po).data)


class GoodsReceiptViewSet(viewsets.ModelViewSet):
    queryset = (
        GoodsReceipt.objects
        .select_related(
            "purchase_order",
            "purchase_order__supplier",
        )
        .prefetch_related("lines")
    )

    serializer_class = GoodsReceiptSerializer
    permission_classes = [InventoryPermission]

    http_method_names = ["get", "post", "head", "options"]

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        po = (
            PurchaseOrder.objects
            .select_for_update()
            .get(pk=data["purchase_order"].pk)
        )

        if po.status not in [
            PurchaseOrder.Status.ORDERED,
            PurchaseOrder.Status.PARTIAL,
        ]:
            raise ValidationError(
                "Only ordered or partially received purchase orders "
                "can receive goods."
            )

        serial_map = request.data.get("serials", {})

        if not isinstance(serial_map, dict):
            raise ValidationError({
                "serials": "Expected an object keyed by purchase-order line ID."
            })

        receipt = GoodsReceipt.objects.create(
            number=next_number("goods_receipt"),
            purchase_order=po,
            reference=data.get("reference", ""),
            notes=data.get("notes", ""),
            received_by=request.user,
        )

        for row in data["lines"]:
            po_line = (
                PurchaseOrderLine.objects
                .select_for_update()
                .select_related("product")
                .get(
                    pk=row["purchase_order_line"].pk,
                    order=po,
                )
            )

            quantity = row["quantity"]

            remaining_quantity = (
                po_line.quantity - po_line.received_quantity
            )

            if quantity <= 0 or quantity > remaining_quantity:
                raise ValidationError({
                    "quantity": (
                        f"Invalid receiving quantity for "
                        f"{po_line.product.sku}. "
                        f"Remaining quantity: {remaining_quantity}."
                    )
                })

            serials = serial_map.get(str(po_line.pk), [])

            if not isinstance(serials, list):
                raise ValidationError({
                    "serials": (
                        f"Serials for {po_line.product.sku} "
                        "must be a list."
                    )
                })

            serials = [
                str(value).strip().upper()
                for value in serials
            ]

            if po_line.product.serialized:
                if (
                    len(serials) != quantity
                    or any(not value for value in serials)
                ):
                    raise ValidationError({
                        "serials": (
                            f"Enter exactly {quantity} serial numbers "
                            f"for {po_line.product.sku}."
                        )
                    })

                if len(set(serials)) != len(serials):
                    raise ValidationError(
                        "Duplicate serial numbers in this receipt."
                    )

                if StockUnit.objects.filter(
                    serial_number__in=serials
                ).exists():
                    raise ValidationError(
                        "One or more serial numbers already exist."
                    )

            elif serials:
                raise ValidationError(
                    "Serial numbers are not accepted "
                    "for non-serialized products."
                )

            line = GoodsReceiptLine.objects.create(
                receipt=receipt,
                purchase_order_line=po_line,
                quantity=quantity,
            )

            if po_line.product.serialized:
                units = [
                    StockUnit.objects.create(
                        product=po_line.product,
                        serial_number=serial_number,
                        supplier=po.supplier,
                        purchase_order=po,
                        purchase_cost=po_line.unit_cost,
                    )
                    for serial_number in serials
                ]

                line.stock_units.set(units)

                for unit in units:
                    StockMovement.objects.create(
                        product=po_line.product,
                        stock_unit=unit,
                        kind=StockMovement.Kind.RECEIPT,
                        quantity=1,
                        reference_type="GoodsReceipt",
                        reference_id=str(receipt.pk),
                        created_by=request.user,
                    )

            else:
                StockMovement.objects.create(
                    product=po_line.product,
                    kind=StockMovement.Kind.RECEIPT,
                    quantity=quantity,
                    reference_type="GoodsReceipt",
                    reference_id=str(receipt.pk),
                    created_by=request.user,
                )

            po_line.received_quantity += quantity

            po_line.save(
                update_fields=["received_quantity"]
            )

        remaining = po.lines.filter(
            received_quantity__lt=F("quantity")
        ).exists()

        po.status = (
            PurchaseOrder.Status.PARTIAL
            if remaining
            else PurchaseOrder.Status.RECEIVED
        )

        po.save(update_fields=["status", "updated_at"])

        audit.record(
            audit.GOODS_RECEIVED,
            actor=request.user,
            target=receipt,
            request=request,
        )

        return Response(
            self.get_serializer(receipt).data,
            status=status.HTTP_201_CREATED,
        )


class StockUnitViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = StockUnit.objects.select_related(
        "product",
        "supplier",
    )

    serializer_class = StockUnitSerializer
    permission_classes = [InventoryPermission]

    search_fields = [
        "serial_number",
        "product__sku",
        "product__name",
    ]

    filterset_fields = ["product", "status"]


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = StockMovement.objects.select_related(
        "product",
        "stock_unit",
        "created_by",
    )

    serializer_class = StockMovementSerializer
    permission_classes = [InventoryPermission]

    filterset_fields = ["product", "kind"]


class StockAdjustmentView(APIView):
    """Manual stock adjustments for quantity-based and serialized products."""

    permission_classes = [InventoryPermission]

    @transaction.atomic
    def post(self, request):
        try:
            product = (
                Product.objects
                .select_for_update()
                .get(pk=request.data.get("product"))
            )
        except (Product.DoesNotExist, TypeError, ValueError):
            raise ValidationError({"product": "Select a valid product."})

        try:
            delta = int(request.data.get("quantity_delta"))
        except (TypeError, ValueError):
            raise ValidationError({
                "quantity_delta": "Enter a whole-number adjustment, positive or negative."
            })

        if delta == 0:
            raise ValidationError({"quantity_delta": "Adjustment cannot be zero."})

        reason = str(request.data.get("reason", "")).strip()
        if len(reason) < 5:
            raise ValidationError({
                "reason": "Provide an adjustment reason of at least 5 characters."
            })

        serials = request.data.get("serial_numbers", [])
        if serials is None:
            serials = []
        if not isinstance(serials, list):
            raise ValidationError({"serial_numbers": "Provide serial numbers as a list."})
        serials = [str(value).strip().upper() for value in serials]

        if product.serialized:
            expected_count = abs(delta)
            if len(serials) != expected_count or any(not value for value in serials):
                raise ValidationError({
                    "serial_numbers": f"Enter exactly {expected_count} serial number(s) for this product."
                })
            if len(set(serials)) != len(serials):
                raise ValidationError({"serial_numbers": "Duplicate serial numbers were entered."})

            if delta > 0:
                if StockUnit.objects.filter(serial_number__in=serials).exists():
                    raise ValidationError({
                        "serial_numbers": "One or more serial numbers already exist in stock."
                    })

                created_units = [
                    StockUnit.objects.create(
                        product=product,
                        serial_number=serial,
                        purchase_cost=product.purchase_cost,
                        status=StockUnit.Status.AVAILABLE,
                    )
                    for serial in serials
                ]
                movements = [
                    StockMovement(
                        product=product,
                        stock_unit=unit,
                        kind=StockMovement.Kind.ADJUSTMENT,
                        quantity=1,
                        reference_type="ManualAdjustment",
                        notes=reason,
                        created_by=request.user,
                    )
                    for unit in created_units
                ]
                StockMovement.objects.bulk_create(movements)
            else:
                units = list(
                    StockUnit.objects.select_for_update().filter(
                        product=product,
                        serial_number__in=serials,
                        status=StockUnit.Status.AVAILABLE,
                    )
                )
                if len(units) != len(serials):
                    found = {unit.serial_number for unit in units}
                    missing = [serial for serial in serials if serial not in found]
                    raise ValidationError({
                        "serial_numbers": (
                            "These serial numbers are not currently available for this product: "
                            + ", ".join(missing)
                        )
                    })

                StockUnit.objects.filter(pk__in=[unit.pk for unit in units]).update(
                    status=StockUnit.Status.ADJUSTED_OUT
                )
                StockMovement.objects.bulk_create([
                    StockMovement(
                        product=product,
                        stock_unit=unit,
                        kind=StockMovement.Kind.ADJUSTMENT,
                        quantity=-1,
                        reference_type="ManualAdjustment",
                        notes=reason,
                        created_by=request.user,
                    )
                    for unit in units
                ])
        else:
            if serials:
                raise ValidationError({
                    "serial_numbers": "Serial numbers are only accepted for serialized products."
                })

            current = (
                StockMovement.objects
                .filter(product=product, stock_unit__isnull=True)
                .aggregate(total=Sum("quantity"))["total"]
                or 0
            )
            if current + delta < 0:
                raise ValidationError({
                    "quantity_delta": "Adjustment would make stock negative."
                })

            StockMovement.objects.create(
                product=product,
                kind=StockMovement.Kind.ADJUSTMENT,
                quantity=delta,
                reference_type="ManualAdjustment",
                notes=reason,
                created_by=request.user,
            )

        audit.record(
            audit.STOCK_ADJUSTED,
            actor=request.user,
            target=product,
            request=request,
            changes={
                "product": product.sku,
                "quantity_delta": delta,
                "serial_numbers": serials,
                "reason": reason,
            },
        )

        return Response(
            {
                "product": product.pk,
                "quantity_delta": delta,
                "serial_numbers": serials,
                "reason": reason,
                "detail": "Stock adjustment saved successfully.",
            },
            status=status.HTTP_201_CREATED,
        )

