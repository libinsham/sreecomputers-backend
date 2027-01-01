from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import audit
from apps.core import gst
from apps.core.models import CompanySettings
from apps.core.numbering import next_number
from apps.crm.models import Customer
from apps.inventory.models import StockMovement, StockUnit
from .models import Invoice, InvoiceLine, Payment, PaymentAllocation, SalesOrder, SalesOrderLine, CreditNote, CreditNoteLine


def stock_on_hand(product):
    return StockMovement.objects.filter(product=product, stock_unit__isnull=True).aggregate(v=Sum("quantity"))["v"] or 0


@transaction.atomic
def issue_invoice(*, order_id, line_selections, actor):
    order = SalesOrder.objects.select_for_update().select_related("customer").get(pk=order_id)
    if order.status == SalesOrder.Status.CANCELLED:
        raise ValidationError("Cancelled orders cannot be invoiced.")
    if order.status not in {SalesOrder.Status.CONFIRMED, SalesOrder.Status.PARTIAL}:
        raise ValidationError("Confirm the sales order before issuing an invoice.")
    company = CompanySettings.load()
    if not company.is_ready_for_billing:
        raise ValidationError("Configure company name, state and GSTIN before issuing invoices.")
    customer = order.customer
    place_code, inter_state = gst.determine_place_of_supply(company.state_code, order.supply_mode,
        order.ship_to_state_code, customer.state_code)
    selections = {int(row["order_line"]): row for row in line_selections}
    order_lines = list(SalesOrderLine.objects.select_for_update().filter(order=order).select_related("product"))
    order_line_ids = {line.pk for line in order_lines}
    if not order_lines or not selections or not set(selections).issubset(order_line_ids):
        raise ValidationError("Select at least one valid order line for this invoice.")
    invoice = Invoice.objects.create(number=next_number("invoice"), customer=customer, order=order,
        issue_date=timezone.localdate(), due_date=timezone.localdate() + timedelta(days=company.payment_terms_days),
        status=Invoice.Status.ISSUED, company_name_snapshot=company.trade_name or company.legal_name,
        company_gstin_snapshot=company.gstin if company.gst_registered else "",
        company_gst_registered_snapshot=company.gst_registered,
        company_address_snapshot=company.address, company_phone_snapshot=company.phone,
        company_email_snapshot=company.email, company_bank_details_snapshot=company.bank_details,
        company_invoice_terms_snapshot=company.invoice_terms,
        customer_name_snapshot=customer.name, customer_gstin_snapshot=customer.gstin,
        customer_phone_snapshot=customer.phone, customer_email_snapshot=customer.email,
        customer_billing_address_snapshot=customer.billing_address,
        place_of_supply_code=place_code, place_of_supply_name=gst.STATES.get(place_code, ""),
        supply_mode=order.supply_mode, created_by=actor, issued_at=timezone.now())
    tax_rows = []
    for order_line in order_lines:
        if order_line.pk not in selections:
            continue
        selection = selections[order_line.pk]
        qty = int(selection["quantity"])
        remaining = order_line.quantity - order_line.invoiced_quantity
        if qty < 1 or qty > remaining:
            raise ValidationError(f"Invalid invoice quantity for {order_line.product.sku}; {remaining} remain.")
        product = order_line.product
        unit_ids = selection.get("unit_ids", [])
        units = []
        if product.serialized:
            if len(unit_ids) != qty or len(set(unit_ids)) != qty:
                raise ValidationError(f"Select exactly {qty} unique serial units for {product.sku}.")
            units = list(StockUnit.objects.select_for_update().filter(pk__in=unit_ids, product=product, status=StockUnit.Status.AVAILABLE))
            if len(units) != qty: raise ValidationError(f"One or more selected units for {product.sku} are not available.")
        else:
            if unit_ids: raise ValidationError(f"Do not select serial units for non-serialized product {product.sku}.")
            if stock_on_hand(product) < qty: raise ValidationError(f"Insufficient stock for {product.sku}.")
        treatment_map = {"taxable": gst.TREATMENT_TAXABLE, "exempt": gst.TREATMENT_EXEMPT,
                         "nil": gst.TREATMENT_NIL_RATED, "nil_rated": gst.TREATMENT_NIL_RATED,
                         "non_gst": gst.TREATMENT_NON_GST}
        # A business that is not GST-registered must not charge GST, regardless
        # of a product master rate. The invoice stores this treatment as a snapshot.
        treatment = (treatment_map.get(product.tax_treatment, gst.TREATMENT_TAXABLE)
                     if company.gst_registered else gst.TREATMENT_NON_GST)
        tax = gst.compute_line(qty, order_line.unit_price, treatment=treatment,
            rate=product.tax_rate if company.gst_registered else Decimal("0.00"),
            inter_state=inter_state)
        row = InvoiceLine.objects.create(invoice=invoice, product=product, product_name=product.name,
            sku=product.sku, hsn_sac=product.hsn_sac, quantity=qty, unit_price=order_line.unit_price,
            taxable_value=tax.taxable, tax_rate=tax.rate, tax_treatment=tax.treatment,
            cgst=tax.cgst, sgst=tax.sgst, igst=tax.igst,
            line_total=tax.total)
        if units:
            row.stock_units.set(units)
            for unit in units:
                unit.status = StockUnit.Status.SOLD
                unit.save(update_fields=["status"])
                StockMovement.objects.create(product=product, stock_unit=unit, kind=StockMovement.Kind.SALE,
                    quantity=-1, reference_type="Invoice", reference_id=str(invoice.pk), created_by=actor)
        else:
            StockMovement.objects.create(product=product, kind=StockMovement.Kind.SALE, quantity=-qty,
                reference_type="Invoice", reference_id=str(invoice.pk), created_by=actor)
        order_line.invoiced_quantity += qty
        order_line.save(update_fields=["invoiced_quantity"])
        tax_rows.append(tax)
    totals = gst.compute_totals(tax_rows)
    invoice.taxable_total = totals.taxable
    invoice.cgst_total, invoice.sgst_total, invoice.igst_total = totals.cgst, totals.sgst, totals.igst
    invoice.round_off, invoice.grand_total = totals.round_off, totals.grand_total
    invoice.save(update_fields=["taxable_total", "cgst_total", "sgst_total", "igst_total", "round_off", "grand_total"])
    if all(row.invoiced_quantity >= row.quantity for row in SalesOrderLine.objects.filter(order=order)):
        order.status = SalesOrder.Status.INVOICED
    else:
        order.status = SalesOrder.Status.PARTIAL
    order.save(update_fields=["status"])
    audit.record(audit.INVOICE_ISSUED, actor=actor, target=invoice, changes={"number": invoice.number})
    return invoice


@transaction.atomic
def record_payment(*, customer_id, amount, method, payment_date, allocations, actor, reference="", notes=""):
    amount = Decimal(amount)
    if amount <= 0: raise ValidationError("Payment amount must be greater than zero.")
    if sum((Decimal(row["amount"]) for row in allocations), Decimal("0.00")) > amount:
        raise ValidationError("Allocations cannot exceed the payment amount.")
    customer = Customer.objects.get(pk=customer_id)
    payment = Payment.objects.create(number=next_number("payment"), customer=customer, amount=amount,
        method=method, payment_date=payment_date, reference=reference, notes=notes, created_by=actor)
    allocated = Decimal("0.00")
    for row in allocations:
        invoice = Invoice.objects.select_for_update().get(pk=row["invoice"], customer=customer, status__in=[Invoice.Status.ISSUED, Invoice.Status.PARTIAL])
        prior_paid = invoice.payment_allocations.aggregate(v=Sum("amount"))["v"] or Decimal("0.00")
        credited = invoice.credit_notes.aggregate(v=Sum("grand_total"))["v"] or Decimal("0.00")
        balance = invoice.grand_total - prior_paid - credited
        value = Decimal(row["amount"])
        if value <= 0 or value > balance: raise ValidationError(f"Allocation exceeds the balance due on {invoice.number}.")
        PaymentAllocation.objects.create(payment=payment, invoice=invoice, amount=value)
        allocated += value
        invoice.status = Invoice.Status.PAID if prior_paid + value + credited >= invoice.grand_total else Invoice.Status.PARTIAL
        invoice.save(update_fields=["status"])
    audit.record(audit.PAYMENT_RECORDED, actor=actor, target=payment, changes={"amount": str(amount), "allocated": str(allocated)})
    return payment


@transaction.atomic
def cancel_invoice(*, invoice_id, reason, actor):
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if invoice.status == Invoice.Status.CANCELLED: raise ValidationError("Invoice is already cancelled.")
    # A draft has not reduced stock. Cancelling it must never create a stock return.
    if invoice.status == Invoice.Status.DRAFT:
        invoice.status = Invoice.Status.CANCELLED
        invoice.cancellation_reason = reason
        invoice.save(update_fields=["status", "cancellation_reason"])
        audit.record(audit.INVOICE_CANCELLED, actor=actor, target=invoice, changes={"reason": reason, "draft": True})
        return invoice
    if invoice.payment_allocations.exists() or invoice.credit_notes.exists():
        raise ValidationError("Invoices with payments or credit notes cannot be cancelled. Issue the appropriate reversal documents instead.")
    for line in invoice.lines.prefetch_related("stock_units").select_related("product"):
        units = list(line.stock_units.select_for_update())
        if units:
            for unit in units:
                unit.status = StockUnit.Status.AVAILABLE
                unit.save(update_fields=["status"])
                StockMovement.objects.create(product=line.product, stock_unit=unit, kind=StockMovement.Kind.RETURN,
                    quantity=1, reference_type="InvoiceCancellation", reference_id=str(invoice.pk), created_by=actor)
        else:
            StockMovement.objects.create(product=line.product, kind=StockMovement.Kind.RETURN, quantity=line.quantity,
                reference_type="InvoiceCancellation", reference_id=str(invoice.pk), created_by=actor)
    # Re-open the invoiced quantities on the source order. InvoiceLine intentionally
    # stores product snapshots; distribute quantities back across matching order lines.
    if invoice.order_id:
        for invoice_line in invoice.lines.all():
            remaining_to_reverse = invoice_line.quantity
            order_lines = list(SalesOrderLine.objects.select_for_update().filter(
                order=invoice.order, product_id=invoice_line.product_id
            ).order_by("pk"))
            for order_line in order_lines:
                reverse_qty = min(order_line.invoiced_quantity, remaining_to_reverse)
                if reverse_qty:
                    order_line.invoiced_quantity -= reverse_qty
                    order_line.save(update_fields=["invoiced_quantity"])
                    remaining_to_reverse -= reverse_qty
                if not remaining_to_reverse:
                    break
        all_lines = list(SalesOrderLine.objects.filter(order=invoice.order))
        fully_invoiced = bool(all_lines) and all(line.invoiced_quantity >= line.quantity for line in all_lines)
        any_invoiced = any(line.invoiced_quantity > 0 for line in all_lines)
        invoice.order.status = (SalesOrder.Status.INVOICED if fully_invoiced else
                                SalesOrder.Status.PARTIAL if any_invoiced else SalesOrder.Status.CONFIRMED)
        invoice.order.save(update_fields=["status"])

    invoice.status = Invoice.Status.CANCELLED
    invoice.cancellation_reason = reason
    invoice.save(update_fields=["status", "cancellation_reason"])
    audit.record(audit.INVOICE_CANCELLED, actor=actor, target=invoice, changes={"reason": reason})
    return invoice
