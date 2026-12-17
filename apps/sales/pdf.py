"""ReportLab invoice PDF renderer with safe text handling and configurable Unicode fonts."""
from decimal import Decimal
from html import escape
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.core.models import CompanySettings
from apps.core.words import amount_in_words, indian_format


BLUE = colors.HexColor("#16345B")
LIGHT = colors.HexColor("#EEF4FB")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#64748B")


def _font_names():
    regular = str(getattr(settings, "PDF_FONT_REGULAR", "") or "").strip()
    bold = str(getattr(settings, "PDF_FONT_BOLD", "") or "").strip()
    if not regular and not bold:
        return "Helvetica", "Helvetica-Bold", False
    if not regular or not bold:
        raise ImproperlyConfigured("Set both PDF_FONT_REGULAR and PDF_FONT_BOLD to Unicode-capable font files.")
    if not Path(regular).is_file() or not Path(bold).is_file():
        raise ImproperlyConfigured("Configured PDF Unicode font path does not exist.")
    names = set(pdfmetrics.getRegisteredFontNames())
    if "SreeUnicode" not in names:
        pdfmetrics.registerFont(TTFont("SreeUnicode", regular))
    if "SreeUnicode-Bold" not in names:
        pdfmetrics.registerFont(TTFont("SreeUnicode-Bold", bold))
    pdfmetrics.registerFontFamily("SreeUnicode", normal="SreeUnicode", bold="SreeUnicode-Bold")
    return "SreeUnicode", "SreeUnicode-Bold", True


def _p(value):
    """Escape user/company data before handing it to ReportLab's Paragraph mini-HTML parser."""
    return escape(str(value if value is not None else ""), quote=False).replace("\n", "<br/>")


def _money(value, unicode_ok):
    prefix = "₹" if unicode_ok else "Rs. "
    return prefix + indian_format(Decimal(value or 0))


def render_invoice_pdf(invoice):
    regular, bold, unicode_ok = _font_names()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=15 * mm, leftMargin=15 * mm,
        topMargin=14 * mm, bottomMargin=18 * mm,
        title=f"Sales Document {invoice.number}", author=(invoice.company_name_snapshot or "Sree Computers"),
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="SreeBody", parent=styles["Normal"], fontName=regular, fontSize=8, leading=10, textColor=BLUE))
    styles.add(ParagraphStyle(name="SreeSmall", parent=styles["Normal"], fontName=regular, fontSize=7, leading=9, textColor=BLUE))
    styles.add(ParagraphStyle(name="SreeTitle", parent=styles["Title"], fontName=bold, fontSize=17, leading=20, textColor=BLUE, alignment=1))
    styles.add(ParagraphStyle(name="SreeHeading", parent=styles["Heading2"], fontName=bold, fontSize=10, leading=12, textColor=BLUE))
    styles.add(ParagraphStyle(name="SreeRight", parent=styles["Normal"], fontName=regular, fontSize=8, leading=10, alignment=TA_RIGHT))
    styles.add(ParagraphStyle(name="SreeCell", parent=styles["Normal"], fontName=regular, fontSize=7, leading=8.5, textColor=BLUE))

    company_settings = CompanySettings.load()
    company = (invoice.company_name_snapshot or company_settings.trade_name or
               company_settings.legal_name or "Sree Computers")
    company_address = invoice.company_address_snapshot or company_settings.address
    company_phone = invoice.company_phone_snapshot or company_settings.phone
    company_email = invoice.company_email_snapshot or company_settings.email
    company_gstin = invoice.company_gstin_snapshot or (company_settings.gstin if invoice.company_gst_registered_snapshot else "")
    customer_address = invoice.customer_billing_address_snapshot or getattr(invoice.customer, "billing_address", "")
    customer_phone = invoice.customer_phone_snapshot or getattr(invoice.customer, "phone", "")
    customer_email = invoice.customer_email_snapshot or getattr(invoice.customer, "email", "")
    seller_details = [Paragraph(_p(company_address or ""), styles["SreeSmall"])]
    if company_phone:
        seller_details.append(Paragraph(f"Phone: {_p(company_phone)}", styles["SreeSmall"]))
    if company_email:
        seller_details.append(Paragraph(f"Email: {_p(company_email)}", styles["SreeSmall"]))
    if company_gstin:
        seller_details.append(Paragraph(f"GSTIN: {_p(company_gstin)}", styles["SreeSmall"]))
    story = [Paragraph(_p(company), styles["SreeTitle"]),
             Paragraph("TAX INVOICE" if invoice.company_gst_registered_snapshot else "BILL OF SUPPLY", styles["SreeHeading"]),
             Table([[seller_details]], colWidths=[180 * mm], style=TableStyle([
                 ("BOX", (0, 0), (-1, -1), 0.5, BORDER), ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                 ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                 ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
             ])), Spacer(1, 3 * mm)]

    left = [
        Paragraph(f"<b>Bill To:</b> {_p(invoice.customer_name_snapshot)}", styles["SreeBody"]),
        Paragraph(_p(customer_address or ""), styles["SreeSmall"]),
        Paragraph(f"Phone: {_p(customer_phone or '—')}", styles["SreeSmall"]),
        Paragraph(f"Email: {_p(customer_email or '—')}", styles["SreeSmall"]),
        Paragraph(f"GSTIN: {_p(invoice.customer_gstin_snapshot or '—')}", styles["SreeSmall"]),
        Paragraph(f"Place of Supply: {_p(invoice.place_of_supply_name or '—')}", styles["SreeSmall"]),
    ]
    right = [
        Paragraph(f"<b>Invoice No:</b> {_p(invoice.number)}", styles["SreeBody"]),
        Paragraph(f"Date: {invoice.issue_date:%d-%m-%Y}", styles["SreeSmall"]),
        Paragraph(f"Due Date: {invoice.due_date:%d-%m-%Y}" if invoice.due_date else "Due Date: —", styles["SreeSmall"]),
    ]
    header = Table([[left, right]], colWidths=[90 * mm, 90 * mm])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([header, Spacer(1, 5 * mm)])

    rows = [["#", "Description", "HSN / SAC", "Qty", "Rate", "Taxable Value", "GST %", "Line Total"]]
    invoice_lines = invoice.lines.select_related("product").prefetch_related("stock_units")
    for index, line in enumerate(invoice_lines, 1):
        serials = list(line.stock_units.values_list("serial_number", flat=True))
        description = _p(line.product_name)
        if serials:
            description += "<br/><font size='6'>Serial: " + _p(", ".join(serials)) + "</font>"
        rows.append([
            str(index), Paragraph(description, styles["SreeCell"]), _p(line.hsn_sac or "—"),
            str(line.quantity), indian_format(line.unit_price), indian_format(line.taxable_value),
            f"{indian_format(line.tax_rate)}%", indian_format(line.line_total),
        ])

    # Total width is exactly 180 mm, matching the A4 content width (210 - 15 - 15 mm).
    detail_table = Table(rows, repeatRows=1, colWidths=[7 * mm, 48 * mm, 18 * mm, 10 * mm, 18 * mm, 26 * mm, 14 * mm, 39 * mm])
    detail_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT), ("TEXTCOLOR", (0, 0), (-1, 0), BLUE),
        ("FONTNAME", (0, 0), (-1, 0), bold), ("FONTNAME", (0, 1), (-1, -1), regular),
        ("FONTSIZE", (0, 0), (-1, -1), 7), ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (3, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER), ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([detail_table, Spacer(1, 4 * mm)])

    tax_rows = [
        ["Taxable Value", _money(invoice.taxable_total, unicode_ok)],
        ["CGST", _money(invoice.cgst_total, unicode_ok)],
        ["SGST", _money(invoice.sgst_total, unicode_ok)],
        ["IGST", _money(invoice.igst_total, unicode_ok)],
        ["Round Off", _money(invoice.round_off, unicode_ok)],
        ["Grand Total", _money(invoice.grand_total, unicode_ok)],
    ]
    totals = Table(tax_rows, colWidths=[38 * mm, 42 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), regular), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("LINEABOVE", (0, -1), (-1, -1), 1, BLUE),
        ("FONTNAME", (0, -1), (-1, -1), bold), ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([totals, Spacer(1, 4 * mm)])
    story.append(Paragraph(f"<b>Amount in words:</b> {_p(amount_in_words(invoice.grand_total))}", styles["SreeBody"]))
    story.append(Spacer(1, 5 * mm))

    terms_parts = []
    if invoice.company_invoice_terms_snapshot:
        terms_parts.append(_p(invoice.company_invoice_terms_snapshot))
    if invoice.company_bank_details_snapshot:
        terms_parts.append("<b>Bank Details:</b><br/>" + _p(invoice.company_bank_details_snapshot))
    terms = Paragraph("<b>Terms and Notes:</b><br/>" + ("<br/>".join(terms_parts) if terms_parts else "—"), styles["SreeSmall"])
    signature = Paragraph(f"For {_p(company)}<br/><br/><br/>Authorised Signatory", styles["SreeRight"])
    sign_table = Table([[terms, signature]], colWidths=[90 * mm, 90 * mm])
    sign_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LINEABOVE", (1, 0), (1, 0), 0.5, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(KeepTogether(sign_table))

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(15 * mm, 9 * mm, company[:90])
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
