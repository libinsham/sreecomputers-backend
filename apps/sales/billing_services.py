"""Direct billing and proforma invoice services.

These functions intentionally do not create or require a SalesOrder. The existing
apps.sales.services.issue_invoice() continues to handle Sales Order invoicing.
"""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import audit
from apps.catalog.models import Product
from apps.core import gst
from apps.core.models import CompanySettings
from apps.core.numbering import next_number
from apps.crm.models import Customer
from apps.inventory.models import StockMovement, StockUnit

from .models import (
    Invoice,
    InvoiceLine,
    ProformaInvoice,
    ProformaInvoiceLine,
)


def _company_for_billing(*, require_ready=False):
    company = CompanySettings.load()
    if not company.state_code:
        raise ValidationError("Configure the company state before creating billing documents.")
    if require_ready and not company.is_ready_for_billing:
        raise ValidationError("Configure company name, state and GSTIN before issuing invoices.")
    return company


def _place_of_supply(company, customer, supply_mode="counter", ship_to_state_code=""):
    place_code, inter_state = gst.determine_place_of_supply(
        company.state_code,
        supply_mode,
        ship_to_state_code or "",
        customer.state_code or "",
    )
    return place_code, inter_state


def _tax_for_product(product, quantity, unit_price, inter_state, company):
    treatment_map = {
        "taxable": gst.TREATMENT_TAXABLE,
        "exempt": gst.TREATMENT_EXEMPT,
        "nil": gst.TREATMENT_NIL_RATED,
        "nil_rated": gst.TREATMENT_NIL_RATED,
        "non_gst": gst.TREATMENT_NON_GST,
    }
    treatment = (
        treatment_map.get(product.tax_treatment, gst.TREATMENT_TAXABLE)
        if company.gst_registered
        else gst.TREATMENT_NON_GST
    )
    rate = (
        Decimal(str(product.tax_rate))
        if company.gst_registered and product.tax_treatment == "taxable"
        else Decimal("0.00")
    )
    return gst.compute_line(
        int(quantity),
        Decimal(str(unit_price)),
        treatment=treatment,
        rate=rate,
        inter_state=inter_state,
    )


def _invoice_snapshot_values(company, customer, place_code):
    return {
        "company_name_snapshot": company.trade_name or company.legal_name,
        "company_gstin_snapshot": company.gstin if company.gst_registered else "",
        "company_gst_registered_snapshot": company.gst_registered,
        "company_address_snapshot": company.address,
        "company_phone_snapshot": company.phone,
        "company_email_snapshot": company.email,
        "company_bank_details_snapshot": company.bank_details,
        "company_invoice_terms_snapshot": company.invoice_terms,
        "customer_name_snapshot": customer.name,
        "customer_gstin_snapshot": customer.gstin,
        "customer_phone_snapshot": customer.phone,
        "customer_email_snapshot": customer.email,
        "customer_billing_address_snapshot": customer.billing_address,
        "place_of_supply_code": place_code,
        "place_of_supply_name": gst.STATES.get(place_code, ""),
    }


def _proforma_snapshot_values(company, customer, place_code):
    return {
        "company_name_snapshot": company.trade_name or company.legal_name,
        "company_gstin_snapshot": company.gstin if company.gst_registered else "",
        "company_address_snapshot": company.address,
        "company_phone_snapshot": company.phone,
        "company_email_snapshot": company.email,
        "company_bank_details_snapshot": company.bank_details,
        "company_invoice_terms_snapshot": company.invoice_terms,
        "customer_name_snapshot": customer.name,
        "customer_gstin_snapshot": customer.gstin,
        "customer_phone_snapshot": customer.phone,
        "customer_email_snapshot": customer.email,
        "customer_billing_address_snapshot": customer.billing_address,
        "place_of_supply_code": place_code,
        "place_of_supply_name": gst.STATES.get(place_code, ""),
    }


def _calculate_invoice_lines(invoice, rows, company, inter_state):
    """Replace the draft's lines and calculate GST. This function never changes stock."""
    invoice.lines.all().delete()
    tax_rows = []

    for row in rows:
        product = row["product"]
        quantity = int(row["quantity"])
        unit_price = Decimal(str(row["unit_price"]))
        if quantity < 1:
            raise ValidationError("Every invoice line must have a quantity of at least one.")
        if unit_price < 0:
            raise ValidationError("Unit price cannot be negative.")

        tax = _tax_for_product(product, quantity, unit_price, inter_state, company)
        InvoiceLine.objects.create(
            invoice=invoice,
            product=product,
            product_name=product.name,
            sku=product.sku,
            hsn_sac=product.hsn_sac,
            quantity=quantity,
            unit_price=unit_price,
            taxable_value=tax.taxable,
            tax_rate=tax.rate,
            tax_treatment=tax.treatment,
            cgst=tax.cgst,
            sgst=tax.sgst,
            igst=tax.igst,
            line_total=tax.total,
        )
        tax_rows.append(tax)

    if not tax_rows:
        raise ValidationError("Add at least one product before saving the invoice.")

    totals = gst.compute_totals(tax_rows)
    invoice.taxable_total = totals.taxable
    invoice.cgst_total = totals.cgst
    invoice.sgst_total = totals.sgst
    invoice.igst_total = totals.igst
    invoice.round_off = totals.round_off
    invoice.grand_total = totals.grand_total
    invoice.save(update_fields=[
        "taxable_total", "cgst_total", "sgst_total", "igst_total",
        "round_off", "grand_total",
    ])


def _calculate_proforma_lines(proforma, rows, company, inter_state):
    proforma.lines.all().delete()
    tax_rows = []

    for row in rows:
        product = row["product"]
        quantity = int(row["quantity"])
        unit_price = Decimal(str(row["unit_price"]))
        if quantity < 1:
            raise ValidationError("Every proforma line must have a quantity of at least one.")
        if unit_price < 0:
            raise ValidationError("Unit price cannot be negative.")

        tax = _tax_for_product(product, quantity, unit_price, inter_state, company)
        ProformaInvoiceLine.objects.create(
            proforma=proforma,
            product=product,
            description=(row.get("description") or "")[:240],
            quantity=quantity,
            unit_price=unit_price,
            tax_rate=tax.rate,
            taxable_value=tax.taxable,
            cgst=tax.cgst,
            sgst=tax.sgst,
            igst=tax.igst,
            tax_amount=(tax.cgst + tax.sgst + tax.igst),
            line_total=tax.total,
        )
        tax_rows.append(tax)

    if not tax_rows:
        raise ValidationError("Add at least one product before saving the proforma invoice.")

    totals = gst.compute_totals(tax_rows)
    proforma.taxable_total = totals.taxable
    proforma.cgst_total = totals.cgst
    proforma.sgst_total = totals.sgst
    proforma.igst_total = totals.igst
    proforma.tax_total = totals.tax
    proforma.round_off = totals.round_off
    proforma.grand_total = totals.grand_total
    proforma.save(update_fields=[
        "taxable_total", "cgst_total", "sgst_total", "igst_total",
        "tax_total", "round_off", "grand_total",
    ])


@transaction.atomic
def create_invoice_draft(*, customer, lines, actor, issue_date=None, due_date=None,
                         supply_mode="counter", ship_to_state_code="", proforma=None):
    company = _company_for_billing()
    issue_date = issue_date or timezone.localdate()
    if due_date is None:
        due_date = issue_date + timedelta(days=int(company.payment_terms_days or 0))
    place_code, inter_state = _place_of_supply(
        company, customer, supply_mode, ship_to_state_code
    )

    # A temporary unique reference avoids consuming a legal invoice number for a draft.
    invoice = Invoice.objects.create(
        number=f"DRAFT-{uuid4().hex[:12].upper()}",
        customer=customer,
        proforma=proforma,
        issue_date=issue_date,
        due_date=due_date,
        status=Invoice.Status.DRAFT,
        supply_mode=supply_mode,
        created_by=actor,
        **_invoice_snapshot_values(company, customer, place_code),
    )
    _calculate_invoice_lines(invoice, lines, company, inter_state)
    audit.record("invoice.draft_created", actor=actor, target=invoice,
                 changes={"draft_reference": invoice.number})
    return invoice


@transaction.atomic
def update_invoice_draft(*, invoice_id, actor, data):
    invoice = Invoice.objects.select_for_update().select_related("customer").get(pk=invoice_id)
    if invoice.status != Invoice.Status.DRAFT or invoice.is_deleted:
        raise ValidationError("Only active draft invoices can be edited.")
    if invoice.order_id:
        raise ValidationError("Sales Order invoices must be managed from their Sales Order workflow.")

    company = _company_for_billing()
    customer = data.get("customer", invoice.customer)
    issue_date = data.get("issue_date", invoice.issue_date)
    due_date = data.get("due_date", invoice.due_date)
    supply_mode = data.get("supply_mode", invoice.supply_mode)
    ship_to_state_code = data.get(
        "ship_to_state_code",
        invoice.place_of_supply_code if supply_mode == "delivery" else "",
    )
    place_code, inter_state = _place_of_supply(
        company, customer, supply_mode, ship_to_state_code
    )

    invoice.customer = customer
    invoice.issue_date = issue_date
    invoice.due_date = due_date
    invoice.supply_mode = supply_mode
    for field, value in _invoice_snapshot_values(company, customer, place_code).items():
        setattr(invoice, field, value)
    invoice.save()

    if "lines" in data:
        rows = data["lines"]
    else:
        rows = list(invoice.lines.select_related("product").values(
            "product_id", "quantity", "unit_price"
        ))
        # Rehydrate product instances expected by the shared calculator.
        for row in rows:
            row["product"] = Product.objects.get(pk=row.pop("product_id"))

    _calculate_invoice_lines(invoice, rows, company, inter_state)
    audit.record("invoice.draft_updated", actor=actor, target=invoice)
    return invoice


def _normalise_unit_selections(unit_selections):
    if not unit_selections:
        return {}
    if isinstance(unit_selections, dict):
        return {str(key): value for key, value in unit_selections.items()}
    if isinstance(unit_selections, list):
        return {
            str(row.get("line_id")): row.get("unit_ids", [])
            for row in unit_selections
            if isinstance(row, dict) and row.get("line_id") is not None
        }
    raise ValidationError({"unit_selections": "Expected an object or list of line selections."})


@transaction.atomic
def issue_direct_invoice(*, invoice_id, actor, unit_selections=None):
    invoice = Invoice.objects.select_for_update().select_related("customer").get(pk=invoice_id)
    if invoice.status != Invoice.Status.DRAFT or invoice.is_deleted:
        raise ValidationError("Only active draft invoices can be issued.")
    if invoice.order_id:
        raise ValidationError("This invoice belongs to a Sales Order. Use the Sales Order issue action.")

    company = _company_for_billing(require_ready=True)
    if not invoice.lines.exists():
        raise ValidationError("Add at least one product before issuing the invoice.")

    place_code, inter_state = _place_of_supply(
        company, invoice.customer, invoice.supply_mode,
        invoice.place_of_supply_code if invoice.supply_mode == "delivery" else "",
    )
    selections = _normalise_unit_selections(unit_selections)
    lines = list(invoice.lines.select_for_update().select_related("product"))
    prepared = []

    # Validate every line before making any stock movements. The atomic transaction
    # also rolls back all changes if a subsequent line fails validation.
    for line in lines:
        product = line.product
        units = []
        selected_ids = selections.get(str(line.pk), [])
        if product.serialized:
            if len(selected_ids) != line.quantity or len(set(selected_ids)) != line.quantity:
                raise ValidationError(
                    f"Select exactly {line.quantity} unique serial units for {product.sku}."
                )
            units = list(StockUnit.objects.select_for_update().filter(
                pk__in=selected_ids,
                product=product,
                status=StockUnit.Status.AVAILABLE,
            ))
            if len(units) != line.quantity:
                raise ValidationError(f"One or more selected units for {product.sku} are unavailable.")
        else:
            if selected_ids:
                raise ValidationError(f"Do not select serial units for non-serialized product {product.sku}.")
            stock = StockMovement.objects.filter(
                product=product, stock_unit__isnull=True
            ).aggregate(v=Sum("quantity"))["v"] or 0
            if stock < line.quantity:
                raise ValidationError(f"Insufficient stock for {product.sku}. Available: {stock}.")

        tax = _tax_for_product(product, line.quantity, line.unit_price, inter_state, company)
        prepared.append((line, product, units, tax))

    # Numbering is allocated only when the draft becomes an issued tax invoice.
    invoice.number = next_number("invoice")
    invoice.status = Invoice.Status.ISSUED
    invoice.issued_at = timezone.now()
    invoice.place_of_supply_code = place_code
    invoice.place_of_supply_name = gst.STATES.get(place_code, "")
    invoice.company_name_snapshot = company.trade_name or company.legal_name
    invoice.company_gstin_snapshot = company.gstin if company.gst_registered else ""
    invoice.company_gst_registered_snapshot = company.gst_registered
    invoice.company_address_snapshot = company.address
    invoice.company_phone_snapshot = company.phone
    invoice.company_email_snapshot = company.email
    invoice.company_bank_details_snapshot = company.bank_details
    invoice.company_invoice_terms_snapshot = company.invoice_terms

    tax_rows = []
    for line, product, units, tax in prepared:
        line.taxable_value = tax.taxable
        line.tax_rate = tax.rate
        line.tax_treatment = tax.treatment
        line.cgst = tax.cgst
        line.sgst = tax.sgst
        line.igst = tax.igst
        line.line_total = tax.total
        line.save(update_fields=[
            "taxable_value", "tax_rate", "tax_treatment", "cgst", "sgst", "igst", "line_total",
        ])

        if units:
            line.stock_units.set(units)
            for unit in units:
                unit.status = StockUnit.Status.SOLD
                unit.save(update_fields=["status"])
                StockMovement.objects.create(
                    product=product,
                    stock_unit=unit,
                    kind=StockMovement.Kind.SALE,
                    quantity=-1,
                    reference_type="Invoice",
                    reference_id=str(invoice.pk),
                    created_by=actor,
                )
        else:
            StockMovement.objects.create(
                product=product,
                kind=StockMovement.Kind.SALE,
                quantity=-line.quantity,
                reference_type="Invoice",
                reference_id=str(invoice.pk),
                created_by=actor,
            )
        tax_rows.append(tax)

    totals = gst.compute_totals(tax_rows)
    invoice.taxable_total = totals.taxable
    invoice.cgst_total = totals.cgst
    invoice.sgst_total = totals.sgst
    invoice.igst_total = totals.igst
    invoice.round_off = totals.round_off
    invoice.grand_total = totals.grand_total
    invoice.save(update_fields=[
        "number", "status", "issued_at", "place_of_supply_code", "place_of_supply_name",
        "company_name_snapshot", "company_gstin_snapshot", "company_gst_registered_snapshot",
        "company_address_snapshot", "company_phone_snapshot", "company_email_snapshot",
        "company_bank_details_snapshot", "company_invoice_terms_snapshot",
        "taxable_total", "cgst_total", "sgst_total", "igst_total", "round_off", "grand_total",
    ])
    audit.record(audit.INVOICE_ISSUED, actor=actor, target=invoice,
                 changes={"number": invoice.number, "source": "direct_billing"})
    return invoice


@transaction.atomic
def create_proforma_invoice(*, customer, lines, actor, issue_date=None, valid_until=None,
                            supply_mode="counter", ship_to_state_code="", notes="", terms=""):
    company = _company_for_billing()
    issue_date = issue_date or timezone.localdate()
    place_code, inter_state = _place_of_supply(
        company, customer, supply_mode, ship_to_state_code
    )
    proforma = ProformaInvoice.objects.create(
        number=next_number("proforma_invoice"),
        customer=customer,
        issue_date=issue_date,
        valid_until=valid_until,
        status=ProformaInvoice.Status.DRAFT,
        supply_mode=supply_mode,
        notes=notes or "",
        terms=terms or "",
        created_by=actor,
        **_proforma_snapshot_values(company, customer, place_code),
    )
    _calculate_proforma_lines(proforma, lines, company, inter_state)
    audit.record("proforma_invoice.created", actor=actor, target=proforma)
    return proforma


@transaction.atomic
def update_proforma_invoice(*, proforma_id, actor, data):
    proforma = ProformaInvoice.objects.select_for_update().select_related("customer").get(pk=proforma_id)
    if proforma.status != ProformaInvoice.Status.DRAFT or proforma.is_deleted:
        raise ValidationError("Only active draft proforma invoices can be edited.")

    company = _company_for_billing()
    customer = data.get("customer", proforma.customer)
    supply_mode = data.get("supply_mode", proforma.supply_mode)
    ship_to_state_code = data.get(
        "ship_to_state_code",
        proforma.place_of_supply_code if supply_mode == "delivery" else "",
    )
    place_code, inter_state = _place_of_supply(
        company, customer, supply_mode, ship_to_state_code
    )
    proforma.customer = customer
    proforma.issue_date = data.get("issue_date", proforma.issue_date)
    proforma.valid_until = data.get("valid_until", proforma.valid_until)
    proforma.supply_mode = supply_mode
    proforma.notes = data.get("notes", proforma.notes)
    proforma.terms = data.get("terms", proforma.terms)
    for field, value in _proforma_snapshot_values(company, customer, place_code).items():
        setattr(proforma, field, value)
    proforma.save()

    if "lines" in data:
        rows = data["lines"]
    else:
        rows = list(proforma.lines.select_related("product").values(
            "product_id", "quantity", "unit_price", "description"
        ))
        for row in rows:
            row["product"] = Product.objects.get(pk=row.pop("product_id"))
    _calculate_proforma_lines(proforma, rows, company, inter_state)
    audit.record("proforma_invoice.updated", actor=actor, target=proforma)
    return proforma


@transaction.atomic
def convert_proforma_to_invoice_draft(*, proforma_id, actor):
    proforma = ProformaInvoice.objects.select_for_update().select_related("customer").get(pk=proforma_id)
    if proforma.is_deleted or proforma.status in {
        ProformaInvoice.Status.CANCELLED,
        ProformaInvoice.Status.CONVERTED,
    }:
        raise ValidationError("This proforma invoice cannot be converted.")
    rows = [
        {
            "product": line.product,
            "quantity": line.quantity,
            "unit_price": line.unit_price,
        }
        for line in proforma.lines.select_related("product").all()
    ]
    if not rows:
        raise ValidationError("A proforma invoice without lines cannot be converted.")
    company = _company_for_billing()
    due_date = timezone.localdate() + timedelta(days=int(company.payment_terms_days or 0))
    invoice = create_invoice_draft(
        customer=proforma.customer,
        lines=rows,
        actor=actor,
        issue_date=timezone.localdate(),
        due_date=due_date,
        supply_mode=proforma.supply_mode,
        ship_to_state_code=(proforma.place_of_supply_code if proforma.supply_mode == "delivery" else ""),
        proforma=proforma,
    )
    proforma.status = ProformaInvoice.Status.CONVERTED
    proforma.save(update_fields=["status"])
    audit.record("proforma_invoice.converted", actor=actor, target=proforma,
                 changes={"invoice_id": invoice.pk, "invoice_draft_reference": invoice.number})
    return invoice
