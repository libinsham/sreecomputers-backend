import csv
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from django.db.models import Sum, Count, F
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role, User
from apps.crm.models import Lead
from apps.crm.selectors import visible_leads
from apps.inventory.models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine, StockMovement, StockUnit
from apps.catalog.models import Product
from apps.sales.models import CreditNote, CreditNoteLine, Invoice, PaymentAllocation, SalesOrder, Quotation

FINANCE_ROLES = {Role.SUPER_ADMIN, Role.MANAGER, Role.ACCOUNTS_STOCK}
CRM_ROLES = {Role.SUPER_ADMIN, Role.MANAGER, Role.SALES_1, Role.SALES_2}
FINANCE_REPORTS = {"sales", "gst", "receivables", "stock", "purchases"}
CRM_REPORTS = {"lead-conversion", "employee-performance"}
REPORT_TITLES = {
    "sales": "Sales Register", "gst": "GST Summary", "receivables": "Receivables Ageing",
    "stock": "Stock Valuation", "purchases": "Purchase Summary",
    "lead-conversion": "Lead Conversion", "employee-performance": "Employee Performance",
}


class ReportAccess(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False
        slug = getattr(view, "slug", "")
        if slug in FINANCE_REPORTS: return request.user.role in FINANCE_ROLES
        if slug in CRM_REPORTS: return request.user.role in CRM_ROLES
        return request.user.is_authenticated


def _period(request):
    today = timezone.localdate()
    first = today.replace(day=1)
    try:
        start = date.fromisoformat(request.query_params.get("from", first.isoformat()))
        end = date.fromisoformat(request.query_params.get("to", today.isoformat()))
    except ValueError:
        raise ValidationError("Dates must use YYYY-MM-DD format.")
    if end < start: raise ValidationError("The end date cannot be earlier than the start date.")
    if (end - start).days > 366: raise ValidationError("Report date range cannot exceed 367 days.")
    return start, end


def _money(value): return Decimal(value or 0).quantize(Decimal("0.01"))
def _text(value): return str(_money(value))


def _invoices(start, end):
    return Invoice.objects.filter(issue_date__range=(start, end)).select_related("customer", "created_by", "order__created_by").prefetch_related("lines")


def _credit_totals(invoices):
    return {row["invoice_id"]: _money(row["total"]) for row in
            CreditNote.objects.filter(invoice__in=invoices).values("invoice_id").annotate(total=Sum("grand_total"))}


def _paid_totals(invoices):
    return {row["invoice_id"]: _money(row["total"]) for row in
            PaymentAllocation.objects.filter(invoice__in=invoices).values("invoice_id").annotate(total=Sum("amount"))}


def _sales_report(start, end):
    all_invoices = list(_invoices(start, end))
    live = [i for i in all_invoices if i.status != Invoice.Status.CANCELLED]
    ids = [i.pk for i in live]
    credits = _credit_totals(ids)
    sums = {name: Decimal("0.00") for name in ["taxable", "cgst", "sgst", "igst", "round_off", "total", "credit_notes_total"]}
    by_product = defaultdict(lambda: {"quantity": 0, "taxable": Decimal("0.00"), "total": Decimal("0.00")})
    by_customer = defaultdict(lambda: {"invoices": 0, "total": Decimal("0.00")})
    by_employee = defaultdict(lambda: {"invoices": 0, "total": Decimal("0.00")})
    monthly = defaultdict(lambda: {"invoices": 0, "total": Decimal("0.00")})
    rows = []
    for inv in live:
        sums["taxable"] += inv.taxable_total; sums["cgst"] += inv.cgst_total; sums["sgst"] += inv.sgst_total
        sums["igst"] += inv.igst_total; sums["round_off"] += inv.round_off; sums["total"] += inv.grand_total
        sums["credit_notes_total"] += credits.get(inv.pk, Decimal("0.00"))
        cust = by_customer[inv.customer_name_snapshot or inv.customer.name]
        cust["invoices"] += 1; cust["total"] += inv.grand_total
        sales_owner = inv.order.created_by if inv.order_id and inv.order.created_by_id else inv.created_by
        employee = sales_owner.username if sales_owner else "Unassigned"
        by_employee[employee]["invoices"] += 1; by_employee[employee]["total"] += inv.grand_total
        month = inv.issue_date.strftime("%Y-%m")
        monthly[month]["invoices"] += 1; monthly[month]["total"] += inv.grand_total
        rows.append({"number": inv.number, "date": inv.issue_date.isoformat(), "customer": inv.customer_name_snapshot or inv.customer.name,
                     "total": _text(inv.grand_total), "status": inv.status, "place_of_supply": inv.place_of_supply_name})
        for line in inv.lines.all():
            r = by_product[(line.sku, line.product_name)]
            r["quantity"] += line.quantity; r["taxable"] += line.taxable_value; r["total"] += line.line_total
    net = sums["total"] - sums["credit_notes_total"]
    summary = {"invoices": len(live), "cancelled_invoices": len(all_invoices)-len(live),
        "taxable": _text(sums["taxable"]), "cgst": _text(sums["cgst"]), "sgst": _text(sums["sgst"]), "igst": _text(sums["igst"]),
        "tax": _text(sums["cgst"]+sums["sgst"]+sums["igst"]), "round_off": _text(sums["round_off"]),
        "total": _text(sums["total"]), "credit_notes": CreditNote.objects.filter(invoice__in=ids).count(),
        "credit_notes_total": _text(sums["credit_notes_total"]), "net_sales": _text(net)}
    def sorted_rows(mapping, key_name, tuple_key=False):
        out = []
        for key, v in mapping.items():
            label = key[0] if tuple_key else key
            out.append({key_name: label, **{k: _text(val) if isinstance(val, Decimal) else val for k, val in v.items()}})
        return sorted(out, key=lambda x: x[key_name])
    return {"summary": summary, "invoices": rows,
        "by_product": sorted([{"sku": k[0], "product": k[1], "quantity": v["quantity"], "taxable": _text(v["taxable"]), "total": _text(v["total"])} for k,v in by_product.items()], key=lambda x:x["sku"]),
        "by_customer": sorted_rows(by_customer, "customer"), "by_employee": sorted_rows(by_employee, "employee"),
        "by_month": sorted_rows(monthly, "month")}


def _gst_report(start, end):
    invoices = list(_invoices(start, end).exclude(status=Invoice.Status.CANCELLED))
    ids = [invoice.pk for invoice in invoices]
    invoice_lines = [line for invoice in invoices for line in invoice.lines.all()]

    # Group by both tax treatment and rate. A zero rate is not enough to tell
    # exempt, nil-rated and non-GST supplies apart.
    by_rate = defaultdict(lambda: {
        "taxable": Decimal("0.00"), "cgst": Decimal("0.00"),
        "sgst": Decimal("0.00"), "igst": Decimal("0.00"),
    })
    by_hsn = defaultdict(lambda: {
        "quantity": 0, "taxable": Decimal("0.00"), "cgst": Decimal("0.00"),
        "sgst": Decimal("0.00"), "igst": Decimal("0.00"),
    })
    for line in invoice_lines:
        treatment = getattr(line, "tax_treatment", "taxable") or "taxable"
        rate_key = (treatment, str(line.tax_rate))
        rate_row = by_rate[rate_key]
        hsn_row = by_hsn[line.hsn_sac or "Unspecified"]
        for source, target in (("taxable_value", "taxable"), ("cgst", "cgst"), ("sgst", "sgst"), ("igst", "igst")):
            value = getattr(line, source)
            rate_row[target] += value
            hsn_row[target] += value
        hsn_row["quantity"] += line.quantity

    credit_by_rate = defaultdict(lambda: {"quantity": 0, "taxable": Decimal("0.00"), "tax": Decimal("0.00")})
    credit_by_hsn = defaultdict(lambda: {
        "quantity": 0, "taxable": Decimal("0.00"), "tax": Decimal("0.00"),
        "cgst": Decimal("0.00"), "sgst": Decimal("0.00"), "igst": Decimal("0.00"),
    })
    credit_lines = CreditNoteLine.objects.filter(credit_note__invoice_id__in=ids).select_related(
        "invoice_line", "credit_note"
    )
    for credit_line in credit_lines:
        invoice_line = credit_line.invoice_line
        treatment = getattr(invoice_line, "tax_treatment", "taxable") or "taxable"
        rate_key = (treatment, str(invoice_line.tax_rate))
        rate_credit = credit_by_rate[rate_key]
        hsn_credit = credit_by_hsn[invoice_line.hsn_sac or "Unspecified"]
        for bucket in (rate_credit, hsn_credit):
            bucket["quantity"] += credit_line.quantity
            bucket["taxable"] += credit_line.taxable_value
            bucket["tax"] += credit_line.tax_amount
        for component in ("cgst", "sgst", "igst"):
            hsn_credit[component] += getattr(credit_line, f"{component}_amount", Decimal("0.00"))

    rates = []
    for (treatment, rate), values in sorted(by_rate.items(), key=lambda item: (item[0][0], Decimal(item[0][1]))):
        credit = credit_by_rate[(treatment, rate)]
        output_treatment = "taxable" if treatment == "taxable" else treatment
        gross_tax = values["cgst"] + values["sgst"] + values["igst"]
        rates.append({
            "treatment": output_treatment, "rate": rate,
            **{key: _text(value) for key, value in values.items()},
            "credit_quantity": credit["quantity"],
            "credit_taxable": _text(credit["taxable"]), "credit_tax": _text(credit["tax"]),
            "net_taxable": _text(values["taxable"] - credit["taxable"]),
            "net_tax": _text(gross_tax - credit["tax"]),
        })

    hsn_rows = []
    for hsn, values in sorted(by_hsn.items()):
        credit = credit_by_hsn[hsn]
        hsn_rows.append({
            "hsn": hsn, "quantity": max(0, values["quantity"] - credit["quantity"]),
            "taxable": _text(values["taxable"] - credit["taxable"]),
            "cgst": _text(values["cgst"] - credit["cgst"]),
            "sgst": _text(values["sgst"] - credit["sgst"]),
            "igst": _text(values["igst"] - credit["igst"]),
            "gross_taxable": _text(values["taxable"]),
            "gross_cgst": _text(values["cgst"]), "gross_sgst": _text(values["sgst"]),
            "gross_igst": _text(values["igst"]),
            "credit_quantity": credit["quantity"], "credit_taxable": _text(credit["taxable"]),
            "credit_tax": _text(credit["tax"]),
        })

    b2b = [invoice for invoice in invoices if invoice.customer_gstin_snapshot]
    b2c = [invoice for invoice in invoices if not invoice.customer_gstin_snapshot]
    credit_notes = CreditNote.objects.filter(invoice_id__in=ids)
    credit_taxable = sum((note.taxable_total for note in credit_notes), Decimal("0.00"))
    credit_tax = sum((note.tax_total for note in credit_notes), Decimal("0.00"))
    return {
        "summary": {
            "b2b_invoices": len(b2b),
            "b2b_value": _text(sum((invoice.grand_total for invoice in b2b), Decimal("0.00"))),
            "b2c_invoices": len(b2c),
            "b2c_value": _text(sum((invoice.grand_total for invoice in b2c), Decimal("0.00"))),
            "credit_taxable": _text(credit_taxable), "credit_tax": _text(credit_tax),
        },
        "by_rate": rates, "by_hsn": hsn_rows,
        "note": "Verify place of supply, tax classification, credit-note treatment and statutory reporting requirements before GST filing.",
    }


def _receivables_report(start, end):
    qs = _invoices(start, end).exclude(status__in=[Invoice.Status.CANCELLED, Invoice.Status.DRAFT])
    paid, credited = _paid_totals(qs.values_list("pk", flat=True)), _credit_totals(qs.values_list("pk", flat=True))
    today = timezone.localdate(); buckets = {"Not yet due": [Decimal("0.00"),0], "1-30 days": [Decimal("0.00"),0],
        "31-60 days": [Decimal("0.00"),0], "61-90 days": [Decimal("0.00"),0], "Over 90 days": [Decimal("0.00"),0]}
    rows=[]; by_customer=defaultdict(lambda:{"invoices":0,"outstanding":Decimal("0.00"),"oldest_days_overdue":0})
    total=overdue=not_due=Decimal("0.00")
    for inv in qs:
        bal = inv.grand_total-paid.get(inv.pk,Decimal("0.00"))-credited.get(inv.pk,Decimal("0.00"))
        if bal <= 0: continue
        days = max(0, (today-(inv.due_date or inv.issue_date)).days)
        label = "Not yet due" if not inv.due_date or inv.due_date >= today else "1-30 days" if days <= 30 else "31-60 days" if days <= 60 else "61-90 days" if days <= 90 else "Over 90 days"
        buckets[label][0] += bal; buckets[label][1] += 1
        total += bal
        if label == "Not yet due": not_due += bal
        else: overdue += bal
        name = inv.customer_name_snapshot or inv.customer.name
        by_customer[name]["invoices"] += 1; by_customer[name]["outstanding"] += bal
        by_customer[name]["oldest_days_overdue"] = max(days, by_customer[name]["oldest_days_overdue"])
        rows.append({"number": inv.number, "customer": name, "due_date": inv.due_date.isoformat() if inv.due_date else "",
                     "days_overdue": days, "total": _text(inv.grand_total), "balance": _text(bal)})
    return {"summary":{"total_outstanding":_text(total),"overdue":_text(overdue),"not_yet_due":_text(not_due),"open_invoices":len(rows)},
        "buckets":[{"label":k,"amount":_text(v[0]),"invoices":v[1]} for k,v in buckets.items()], "invoices":rows,
        "by_customer":[{"customer":k,"invoices":v["invoices"],"outstanding":_text(v["outstanding"]),"oldest_days_overdue":v["oldest_days_overdue"]} for k,v in sorted(by_customer.items())]}


def _stock_report():
    products = Product.objects.filter(is_active=True).order_by("sku")
    rows=[]; total_value=Decimal("0.00"); units=0; low=out=0
    for product in products:
        if product.serialized:
            stock_units = list(StockUnit.objects.filter(product=product, status=StockUnit.Status.AVAILABLE).values_list("purchase_cost", flat=True))
            qty=len(stock_units); value=sum(stock_units, Decimal("0.00"))
        else:
            qty=StockMovement.objects.filter(product=product, stock_unit__isnull=True).aggregate(v=Sum("quantity"))["v"] or 0
            value=Decimal(qty)*product.purchase_cost
        is_low = qty <= product.reorder_level
        units += qty; total_value += value
        low += int(is_low and qty>0); out += int(qty<=0)
        rows.append({"sku":product.sku,"product":product.name,"on_hand":qty,"value":_text(value),"low_stock":is_low,"reorder_level":product.reorder_level})
    movements = list(StockMovement.objects.values("kind").annotate(count=Count("id"), quantity=Sum("quantity")).order_by("kind"))
    return {"summary":{"total_value":_text(total_value),"products":len(rows),"units_in_stock":units,"low_stock":low,"out_of_stock":out},
        "products":rows,"movements":movements}


def _purchases_report(start, end):
    orders = PurchaseOrder.objects.filter(order_date__range=(start, end)).exclude(status=PurchaseOrder.Status.CANCELLED)
    receipts = GoodsReceipt.objects.filter(received_at__date__range=(start, end)).select_related("purchase_order")
    receipt_lines = GoodsReceiptLine.objects.filter(receipt__in=receipts).select_related("purchase_order_line__product")
    received_value = Decimal("0.00")
    units_received = 0
    for receipt_line in receipt_lines:
        units_received += receipt_line.quantity
        received_value += Decimal(receipt_line.quantity) * receipt_line.purchase_order_line.unit_cost

    outstanding = []
    for line in PurchaseOrderLine.objects.filter(
        order__in=orders, received_quantity__lt=F("quantity")
    ).select_related("product"):
        outstanding.append({
            "sku": line.product.sku,
            "outstanding": line.quantity - line.received_quantity,
            "value": _text((line.quantity - line.received_quantity) * line.unit_cost),
        })

    summary = {
        "orders": orders.count(),
        "ordered_value": _text(orders.aggregate(v=Sum("grand_total"))["v"] or 0),
        "receipts": receipts.count(),
        "units_received": units_received,
        "received_value": _text(received_value),
    }
    by_status = list(orders.values("status").annotate(orders=Count("id"), value=Sum("grand_total")).order_by("status"))
    return {
        "summary": summary,
        "by_status": [{"status": row["status"], "orders": row["orders"], "value": _text(row["value"])} for row in by_status],
        "outstanding": outstanding,
    }


def _lead_report(start,end,user,performance=False):
    qs=visible_leads(user).filter(created_at__date__range=(start,end)).select_related("source","assigned_to","converted_by")
    leads=list(qs); won=[x for x in leads if x.status==Lead.Status.WON]; lost=[x for x in leads if x.status==Lead.Status.LOST]
    opened=[x for x in leads if x.status not in [Lead.Status.WON,Lead.Status.LOST]]
    rate=(Decimal(len(won))*100/len(leads)) if leads else Decimal("0.0")
    decided=len(won)+len(lost); win_rate=(Decimal(len(won))*100/decided) if decided else Decimal("0.0")
    days=[(x.converted_at.date()-x.created_at.date()).days for x in won if x.converted_at]
    by_source=defaultdict(lambda:{"leads":0,"won":0,"lost":0})
    by_employee=defaultdict(lambda:{"leads":0,"won":0,"lost":0})
    for x in leads:
        src=x.source.name if x.source else "Unspecified"; emp=x.assigned_to.username if x.assigned_to else "Unassigned"
        by_source[src]["leads"]+=1; by_employee[emp]["leads"]+=1
        if x.status==Lead.Status.WON: by_source[src]["won"]+=1; by_employee[emp]["won"]+=1
        if x.status==Lead.Status.LOST: by_source[src]["lost"]+=1; by_employee[emp]["lost"]+=1
    source_rows=[]
    for k,v in sorted(by_source.items()): source_rows.append({"source":k,**v,"conversion_rate":str((Decimal(v["won"])*100/v["leads"]).quantize(Decimal("0.1")))})
    employee_rows=[]
    for k,v in sorted(by_employee.items()): employee_rows.append({"employee":k,**v})
    summary={"leads":len(leads),"won":len(won),"lost":len(lost),"open":len(opened),
        "conversion_rate":str(rate.quantize(Decimal("0.1"))),"win_rate":str(win_rate.quantize(Decimal("0.1"))),
        "avg_days_to_win":str((Decimal(sum(days))/len(days) if days else Decimal("0")).quantize(Decimal("0.1")))}
    if not performance:
        reasons=defaultdict(int)
        for x in lost: reasons[x.lost_reason or "Unspecified"]+=1
        return {"summary":summary,"by_source":source_rows,"by_employee":employee_rows,
            "lost_reasons":[{"reason":k,"count":v} for k,v in sorted(reasons.items())]}
    # Report across active sales employees, not only employees who happened to
    # have a lead in this date range. Sales value follows the originating order
    # owner (the invoice may be issued by Accounts / Stock).
    if user.role in {Role.SALES_1, Role.SALES_2}:
        employees = User.objects.filter(pk=user.pk, is_active=True)
    else:
        employees = User.objects.filter(is_active=True, role__in=[Role.SALES_1, Role.SALES_2])
    rows=[]
    leads_by_user = {row["employee"]: row for row in employee_rows}
    for user_obj in employees.order_by("username"):
        r = leads_by_user.get(user_obj.username, {"leads": 0, "won": 0, "lost": 0})
        orders=SalesOrder.objects.filter(created_by=user_obj,order_date__range=(start,end))
        invoices=Invoice.objects.filter(order__created_by=user_obj,issue_date__range=(start,end),status__in=[Invoice.Status.ISSUED,Invoice.Status.PARTIAL,Invoice.Status.PAID])
        sales=invoices.aggregate(v=Sum("grand_total"))["v"] or Decimal("0.00")
        lead_rate = (Decimal(r["won"])*100/ r["leads"]).quantize(Decimal("0.1")) if r["leads"] else Decimal("0.0")
        rows.append({"employee":user_obj.username,"leads":r["leads"],"leads_won":r["won"],"conversion_rate":str(lead_rate),
            "quotations":Quotation.objects.filter(created_by=user_obj,issue_date__range=(start,end)).count(),
            "orders":orders.count(),"sales_value":_text(sales)})
    return {"summary":summary,"rows":rows}


def _report_payload(slug,start,end,user):
    if slug=="sales": return _sales_report(start,end)
    if slug=="gst": return _gst_report(start,end)
    if slug=="receivables": return _receivables_report(start,end)
    if slug=="stock": return _stock_report()
    if slug=="purchases": return _purchases_report(start,end)
    if slug=="lead-conversion": return _lead_report(start,end,user,False)
    if slug=="employee-performance": return _lead_report(start,end,user,True)
    raise ValidationError("Unknown report.")


def _safe_cell(value):
    text=str(value if value is not None else "")
    trimmed=text.lstrip(" \t\r\n")
    if not trimmed: return text
    if re.fullmatch(r"-?\d+(\.\d+)?", trimmed): return text
    if trimmed[0] in "=+-@\t\r\n": return "'"+text
    return text


def _csv_response(slug,payload,start,end):
    if slug=="sales": rows=payload.get("invoices",[]); headers=["number","date","customer","total","status","place_of_supply"]
    elif slug=="receivables": rows=payload.get("invoices",[]); headers=["number","customer","due_date","days_overdue","total","balance"]
    elif slug=="stock": rows=payload.get("products",[]); headers=["sku","product","on_hand","value","low_stock","reorder_level"]
    elif slug=="purchases": rows=payload.get("outstanding",[]); headers=["sku","outstanding","value"]
    elif slug=="lead-conversion": rows=payload.get("by_employee",[]); headers=["employee","leads","won","lost"]
    elif slug=="employee-performance": rows=payload.get("rows",[]); headers=["employee","leads","leads_won","conversion_rate","quotations","orders","sales_value"]
    elif slug=="gst": rows=payload.get("by_hsn",[]); headers=["hsn","quantity","taxable","cgst","sgst","igst"]
    else: rows=[]; headers=[]
    stream=StringIO(); writer=csv.writer(stream); writer.writerow([REPORT_TITLES[slug], f"{start} to {end}"]); writer.writerow(headers)
    for row in rows: writer.writerow([_safe_cell(row.get(h,"")) for h in headers])
    response=HttpResponse("\ufeff"+stream.getvalue(),content_type="text/csv; charset=utf-8")
    response["Content-Disposition"]=f'attachment; filename="{slug}-{start}-{end}.csv"'
    return response


class ReportIndexView(APIView):
    def get(self,request):
        role=request.user.role
        slugs=sorted(FINANCE_REPORTS if role in FINANCE_ROLES else CRM_REPORTS if role in CRM_ROLES else set())
        return Response([{"slug":s,"title":REPORT_TITLES[s],"url":f"/api/v1/reports/{s}/"} for s in slugs])


class ReportView(APIView):
    permission_classes=[ReportAccess]
    slug=""
    def get(self,request,slug):
        self.slug=slug
        self.check_permissions(request)
        if slug not in FINANCE_REPORTS|CRM_REPORTS: raise ValidationError("Unknown report.")
        start,end=_period(request)
        payload=_report_payload(slug,start,end,request.user)
        if request.query_params.get("export")=="csv": return _csv_response(slug,payload,start,end)
        return Response({"slug":slug,"title":REPORT_TITLES[slug],"from":start.isoformat(),"to":end.isoformat(),**payload})
