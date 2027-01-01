from datetime import date
from decimal import Decimal
from django.db import transaction
from django.http import HttpResponse
from apps.core.numbering import next_number
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts import audit
from apps.accounts.models import Role
from apps.crm.models import Customer
from apps.core.permissions import FinancePermission, OrderPermission, QuotationPermission
from apps.inventory.models import StockUnit
from .models import (CreditNote, CreditNoteLine, Invoice, InvoiceLine, Payment, PaymentAllocation,
                     ProformaInvoice, Quotation, QuotationLine, SalesOrder, SalesOrderLine)
from .serializers import (
    BillingCustomerCreateSerializer, BillingCustomerLookupSerializer, CreditNoteSerializer, InvoiceSerializer,
    InvoiceDraftSerializer, PaymentSerializer, ProformaInvoiceSerializer,
    QuotationSerializer, SalesOrderSerializer,
)
from .services import cancel_invoice, issue_invoice, record_payment
from .billing_services import (
    create_invoice_draft, update_invoice_draft, issue_direct_invoice,
    create_proforma_invoice, update_proforma_invoice,
    convert_proforma_to_invoice_draft,
)

class QuotationViewSet(viewsets.ModelViewSet):
    queryset = Quotation.objects.select_related("customer").prefetch_related("lines__product")
    serializer_class = QuotationSerializer
    permission_classes = [QuotationPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.role in {Role.SALES_1, Role.SALES_2}:
            qs = qs.filter(created_by=self.request.user)
        return qs
    filterset_fields = ["status", "customer"]
    search_fields = ["number", "customer__name"]
    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)
        audit.record(audit.QUOTATION_CREATED, actor=self.request.user, target=obj, request=self.request)

    def perform_update(self, serializer):
        obj = serializer.save()
        audit.record("quotation.updated", actor=self.request.user, target=obj, request=self.request)

    @action(detail=True, methods=["post"], url_path="mark-sent")
    def mark_sent(self, request, pk=None):
        quotation = self.get_object()
        if quotation.status != Quotation.Status.DRAFT:
            raise ValidationError("Only draft quotations can be marked as sent.")
        if not quotation.lines.exists():
            raise ValidationError("Add at least one line before sending a quotation.")
        quotation.status = Quotation.Status.SENT
        quotation.save(update_fields=["status"])
        audit.record("quotation.sent", actor=request.user, target=quotation, request=request)
        return Response(self.get_serializer(quotation).data)

    @action(detail=True, methods=["post"], url_path="accept")
    def accept(self, request, pk=None):
        quotation = self.get_object()
        if quotation.status != Quotation.Status.SENT:
            raise ValidationError("Only sent quotations can be accepted.")
        quotation.status = Quotation.Status.ACCEPTED
        quotation.save(update_fields=["status"])
        audit.record("quotation.accepted", actor=request.user, target=quotation, request=request)
        return Response(self.get_serializer(quotation).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        quotation = self.get_object()
        if quotation.status != Quotation.Status.SENT:
            raise ValidationError("Only sent quotations can be rejected.")
        quotation.status = Quotation.Status.REJECTED
        quotation.save(update_fields=["status"])
        audit.record("quotation.rejected", actor=request.user, target=quotation, request=request)
        return Response(self.get_serializer(quotation).data)

    @action(detail=True, methods=["post"], url_path="convert-to-order")
    @transaction.atomic
    def convert_to_order(self, request, pk=None):
        quotation = self.get_object()
        if quotation.status != Quotation.Status.ACCEPTED:
            raise ValidationError("Accept the quotation before converting it to a sales order.")
        lines = list(quotation.lines.select_related("product"))
        if not lines:
            raise ValidationError("A quotation without lines cannot be converted.")
        order = SalesOrder.objects.create(
            number=next_number("sales_order"), customer=quotation.customer, quotation=quotation,
            order_date=timezone.localdate(), status=SalesOrder.Status.DRAFT, total=quotation.total,
            notes=quotation.notes, created_by=quotation.created_by or request.user,
        )
        for line in lines:
            SalesOrderLine.objects.create(
                order=order, product=line.product, description=line.description,
                quantity=line.quantity, unit_price=line.unit_price, tax_rate=line.tax_rate,
            )
        quotation.status = Quotation.Status.CONVERTED
        quotation.save(update_fields=["status"])
        audit.record(audit.QUOTATION_CONVERTED, actor=request.user, target=quotation, request=request,
                     changes={"sales_order_id": order.pk, "sales_order_number": order.number})
        audit.record(audit.ORDER_CREATED, actor=request.user, target=order, request=request,
                     changes={"source_quotation": quotation.number})
        return Response(SalesOrderSerializer(order).data, status=status.HTTP_201_CREATED)

class SalesOrderViewSet(viewsets.ModelViewSet):
    queryset = SalesOrder.objects.select_related("customer", "quotation", "created_by").prefetch_related("lines__product")
    serializer_class = SalesOrderSerializer
    permission_classes = [OrderPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.role in {Role.SALES_1, Role.SALES_2}:
            qs = qs.filter(created_by=self.request.user)
        return qs
    filterset_fields = ["status", "customer"]
    search_fields = ["number", "customer__name"]
    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)
        audit.record(audit.ORDER_CREATED, actor=self.request.user, target=obj, request=self.request)

    def perform_update(self, serializer):
        obj = serializer.save()
        audit.record("order.updated", actor=self.request.user, target=obj, request=self.request)

    @action(detail=True, methods=["post"], url_path="confirm")
    def confirm(self, request, pk=None):
        order = self.get_object()
        if order.status != SalesOrder.Status.DRAFT:
            raise ValidationError("Only draft orders can be confirmed.")
        if not order.lines.exists():
            raise ValidationError("Add at least one order line before confirming.")
        order.status = SalesOrder.Status.CONFIRMED
        order.save(update_fields=["status"])
        audit.record("order.confirmed", actor=request.user, target=order, request=request)
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"], permission_classes=[FinancePermission], url_path="issue-invoice")
    def issue_invoice_action(self, request, pk=None):
        order = self.get_object()
        rows = request.data.get("lines", [])
        if not isinstance(rows, list): raise ValidationError({"lines": "Expected a list."})
        invoice = issue_invoice(order_id=order.pk, line_selections=rows, actor=request.user)
        return Response(InvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED)

class InvoiceViewSet(viewsets.ModelViewSet):
    queryset = Invoice.objects.select_related("customer", "order", "proforma").prefetch_related(
        "lines__stock_units", "payment_allocations", "credit_notes"
    )
    serializer_class = InvoiceSerializer
    permission_classes = [FinancePermission]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]
    filterset_fields = ["status", "customer", "issue_date"]
    search_fields = ["number", "customer_name_snapshot", "customer_gstin_snapshot"]
    ordering_fields = ["issue_date", "grand_total", "created_at"]

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)

    @action(detail=False, methods=["get", "post"], url_path="customers")
    def billing_customers(self, request):
        if request.method == "POST":
            input_serializer = BillingCustomerCreateSerializer(
                data=request.data, context=self.get_serializer_context()
            )
            input_serializer.is_valid(raise_exception=True)
            customer = input_serializer.save(
                created_by=request.user,
                is_active=True,
            )
            audit.record("customer.created", actor=request.user, target=customer, request=request)
            return Response(
                BillingCustomerLookupSerializer(customer).data,
                status=status.HTTP_201_CREATED,
            )

        # Finance users need customer lookup for invoices but intentionally do not
        # receive general CRM module access. Keep this endpoint under FinancePermission.
        queryset = Customer.objects.filter(is_active=True).order_by("name", "id")
        term = str(request.query_params.get("search", "")).strip()
        if term:
            from django.db.models import Q
            queryset = queryset.filter(
                Q(name__icontains=term) | Q(phone__icontains=term) |
                Q(email__icontains=term) | Q(gstin__icontains=term)
            )
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = BillingCustomerLookupSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(BillingCustomerLookupSerializer(queryset, many=True).data)

    def create(self, request, *args, **kwargs):
        input_serializer = InvoiceDraftSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data
        invoice = create_invoice_draft(
            customer=data["customer"],
            lines=data["lines"],
            actor=request.user,
            issue_date=data.get("issue_date"),
            due_date=data.get("due_date"),
            supply_mode=data.get("supply_mode", "counter"),
            ship_to_state_code=data.get("ship_to_state_code", ""),
        )
        return Response(
            InvoiceSerializer(invoice, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        invoice = self.get_object()
        input_serializer = InvoiceDraftSerializer(
            invoice, data=request.data, partial=partial,
            context=self.get_serializer_context(),
        )
        input_serializer.is_valid(raise_exception=True)
        invoice = update_invoice_draft(
            invoice_id=invoice.pk, actor=request.user,
            data=input_serializer.validated_data,
        )
        return Response(InvoiceSerializer(invoice, context=self.get_serializer_context()).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        invoice = self.get_object()
        if invoice.status != Invoice.Status.DRAFT or invoice.order_id:
            raise ValidationError("Only independent draft invoices can be moved to trash.")
        invoice.is_deleted = True
        invoice.deleted_at = timezone.now()
        invoice.save(update_fields=["is_deleted", "deleted_at"])
        audit.record("invoice.draft_trashed", actor=request.user, target=invoice, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="restore")
    def restore(self, request, pk=None):
        invoice = Invoice.objects.filter(pk=pk, is_deleted=True).first()
        if not invoice:
            raise ValidationError("Invoice not found in trash.")
        if invoice.status != Invoice.Status.DRAFT or invoice.order_id:
            raise ValidationError("Only independent draft invoices can be restored.")
        invoice.is_deleted = False
        invoice.deleted_at = None
        invoice.save(update_fields=["is_deleted", "deleted_at"])
        audit.record("invoice.draft_restored", actor=request.user, target=invoice, request=request)
        return Response(InvoiceSerializer(invoice, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="issue")
    def issue_direct(self, request, pk=None):
        invoice = issue_direct_invoice(
            invoice_id=pk, actor=request.user,
            unit_selections=request.data.get("unit_selections"),
        )
        return Response(self.get_serializer(invoice).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="available-stock-units")
    def available_stock_units(self, request):
        product_id = request.query_params.get("product")
        if not product_id:
            raise ValidationError({"product": "Pass a product ID."})
        units = StockUnit.objects.filter(
            product_id=product_id, status=StockUnit.Status.AVAILABLE
        ).order_by("serial_number", "pk").values("id", "serial_number")
        return Response(list(units))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        reason = str(request.data.get("reason", "")).strip()
        if len(reason) < 5:
            raise ValidationError({"reason": "Provide a cancellation reason of at least 5 characters."})
        invoice = cancel_invoice(invoice_id=pk, reason=reason, actor=request.user)
        return Response(self.get_serializer(invoice).data)

    @action(detail=True, methods=["post"], url_path="credit-notes")
    @transaction.atomic
    def credit_notes(self, request, pk=None):
        invoice = Invoice.objects.select_for_update().get(pk=pk)
        if invoice.status == Invoice.Status.CANCELLED:
            raise ValidationError("Cancelled invoices cannot receive credit notes.")
        reason = str(request.data.get("reason", "")).strip()
        rows = request.data.get("lines", [])
        if not reason or not rows:
            raise ValidationError("A reason and at least one credit-note line are required.")
        note = CreditNote.objects.create(
            number=next_number("credit_note"), invoice=invoice,
            issue_date=timezone.localdate(), reason=reason, created_by=request.user,
        )
        taxable_total = Decimal("0.00")
        tax_total = Decimal("0.00")
        grand_total = Decimal("0.00")
        for row in rows:
            try:
                line = invoice.lines.select_for_update().get(pk=row["invoice_line"])
            except (KeyError, InvoiceLine.DoesNotExist):
                raise ValidationError("Invalid invoice line.")
            qty = int(row.get("quantity", 0))
            prior_qty = sum(x.quantity for x in CreditNoteLine.objects.filter(invoice_line=line))
            if qty <= 0 or prior_qty + qty > line.quantity:
                raise ValidationError(f"Invalid credit quantity for {line.sku}.")
            taxable = (line.taxable_value * qty / line.quantity).quantize(Decimal("0.01"))
            cgst_credit = (line.cgst * qty / line.quantity).quantize(Decimal("0.01"))
            sgst_credit = (line.sgst * qty / line.quantity).quantize(Decimal("0.01"))
            igst_credit = (line.igst * qty / line.quantity).quantize(Decimal("0.01"))
            tax = cgst_credit + sgst_credit + igst_credit
            total = taxable + tax
            CreditNoteLine.objects.create(
                credit_note=note, invoice_line=line, quantity=qty,
                taxable_value=taxable, tax_amount=tax,
                cgst_amount=cgst_credit, sgst_amount=sgst_credit,
                igst_amount=igst_credit, line_total=total,
            )
            taxable_total += taxable
            tax_total += tax
            grand_total += total
        note.taxable_total = taxable_total
        note.tax_total = tax_total
        note.grand_total = grand_total
        note.save(update_fields=["taxable_total", "tax_total", "grand_total"])
        audit.record(audit.CREDIT_NOTE_ISSUED, actor=request.user, target=note, request=request)
        return Response({
            "id": note.pk, "number": note.number,
            "taxable_total": note.taxable_total,
            "tax_total": note.tax_total,
            "grand_total": note.grand_total,
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="pdf")
    def pdf(self, request, pk=None):
        from .pdf import render_invoice_pdf
        invoice = self.get_object()
        if invoice.status == Invoice.Status.DRAFT:
            raise ValidationError("Issue the draft invoice before downloading its GST invoice PDF.")
        payload = render_invoice_pdf(invoice)
        response = HttpResponse(payload, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="{invoice.number.replace("/", "-")}.pdf"'
        )
        return response


class ProformaInvoiceViewSet(viewsets.ModelViewSet):
    queryset = ProformaInvoice.objects.select_related("customer").prefetch_related("lines__product")
    serializer_class = ProformaInvoiceSerializer
    permission_classes = [FinancePermission]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]
    filterset_fields = ["status", "customer", "issue_date"]
    search_fields = ["number", "customer_name_snapshot", "customer_gstin_snapshot"]
    ordering_fields = ["issue_date", "grand_total", "created_at"]

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)

    def create(self, request, *args, **kwargs):
        input_serializer = ProformaInvoiceSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data
        proforma = create_proforma_invoice(
            customer=data["customer"], lines=data["lines"], actor=request.user,
            issue_date=data.get("issue_date"), valid_until=data.get("valid_until"),
            supply_mode=data.get("supply_mode", "counter"),
            ship_to_state_code=data.get("ship_to_state_code", ""),
            notes=data.get("notes", ""), terms=data.get("terms", ""),
        )
        return Response(self.get_serializer(proforma).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        proforma = self.get_object()
        input_serializer = ProformaInvoiceSerializer(
            proforma, data=request.data, partial=partial,
            context=self.get_serializer_context(),
        )
        input_serializer.is_valid(raise_exception=True)
        proforma = update_proforma_invoice(
            proforma_id=proforma.pk, actor=request.user,
            data=input_serializer.validated_data,
        )
        return Response(self.get_serializer(proforma).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        proforma = self.get_object()
        if proforma.status != ProformaInvoice.Status.DRAFT:
            raise ValidationError("Only draft proforma invoices can be moved to trash.")
        proforma.is_deleted = True
        proforma.deleted_at = timezone.now()
        proforma.save(update_fields=["is_deleted", "deleted_at"])
        audit.record("proforma_invoice.trashed", actor=request.user, target=proforma, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="restore")
    def restore(self, request, pk=None):
        proforma = ProformaInvoice.objects.filter(pk=pk, is_deleted=True).first()
        if not proforma:
            raise ValidationError("Proforma invoice not found in trash.")
        if proforma.status != ProformaInvoice.Status.DRAFT:
            raise ValidationError("Only draft proforma invoices can be restored.")
        proforma.is_deleted = False
        proforma.deleted_at = None
        proforma.save(update_fields=["is_deleted", "deleted_at"])
        audit.record("proforma_invoice.restored", actor=request.user, target=proforma, request=request)
        return Response(self.get_serializer(proforma).data)

    @action(detail=True, methods=["post"], url_path="convert-to-invoice")
    def convert_to_invoice(self, request, pk=None):
        invoice = convert_proforma_to_invoice_draft(proforma_id=pk, actor=request.user)
        return Response(InvoiceSerializer(invoice, context=self.get_serializer_context()).data,
                        status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="pdf")
    def pdf(self, request, pk=None):
        from .pdf import render_proforma_pdf
        proforma = self.get_object()
        payload = render_proforma_pdf(proforma)
        response = HttpResponse(payload, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="{proforma.number.replace("/", "-")}.pdf"'
        )
        return response

    @action(detail=True, methods=["post"], url_path="mark-sent")
    def mark_sent(self, request, pk=None):
        proforma = self.get_object()
        if proforma.status != ProformaInvoice.Status.DRAFT:
            raise ValidationError("Only a draft proforma invoice can be marked as sent.")
        if not proforma.lines.exists():
            raise ValidationError("Add at least one line before sending the proforma invoice.")
        proforma.status = ProformaInvoice.Status.SENT
        proforma.save(update_fields=["status"])
        audit.record("proforma_invoice.sent", actor=request.user, target=proforma, request=request)
        return Response(self.get_serializer(proforma).data)


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("customer").prefetch_related("allocations__invoice")
    serializer_class = PaymentSerializer
    permission_classes = [FinancePermission]
    http_method_names = ["get", "post", "head", "options"]
    filterset_fields = ["customer", "method", "payment_date"]
    search_fields = ["number", "customer__name", "reference"]

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        obj = record_payment(customer_id=data["customer"].pk, amount=data["amount"], method=data["method"],
            payment_date=data["payment_date"], allocations=data.get("allocations", []), actor=request.user,
            reference=data.get("reference", ""), notes=data.get("notes", ""))
        return Response(self.get_serializer(obj).data, status=status.HTTP_201_CREATED)

class CreditNoteViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CreditNote.objects.select_related("invoice", "invoice__customer").prefetch_related("lines__invoice_line")
    serializer_class = CreditNoteSerializer
    permission_classes = [FinancePermission]
    filterset_fields = ["invoice", "issue_date"]
    search_fields = ["number", "invoice__number", "invoice__customer_name_snapshot", "reason"]
    ordering_fields = ["issue_date", "grand_total", "created_at"]
