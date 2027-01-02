"""Sree Computers branded GST invoice PDF renderer.

Layout follows the supplied quotation reference while using Sree Computers'
red / black / white identity. Business data and tax totals are read from the
invoice snapshots; this module only formats the PDF.
"""
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from apps.core.models import CompanySettings
from apps.core.words import amount_in_words, indian_format


# Brand palette: red, black and white. Grey is used only for neutral rules.
RED = colors.HexColor("#C51F2B")
RED_DARK = colors.HexColor("#971722")
BLACK = colors.HexColor("#171717")
INK = colors.HexColor("#292929")
MID = colors.HexColor("#555555")
MUTED = colors.HexColor("#707070")
WHITE = colors.white
PAPER = colors.HexColor("#FFFFFF")
PALE = colors.HexColor("#F5F5F5")
PALE_RED = colors.HexColor("#FFF2F3")
BORDER = colors.HexColor("#D8D8D8")

PAGE_WIDTH, PAGE_HEIGHT = A4
LEFT_MARGIN = 14 * mm
RIGHT_MARGIN = 14 * mm
TOP_MARGIN = 9 * mm
BOTTOM_MARGIN = 15 * mm
CONTENT_WIDTH = PAGE_WIDTH - LEFT_MARGIN - RIGHT_MARGIN  # 182 mm


def _font_names():
    """Return configured Unicode fonts, or safe built-in Helvetica fonts."""
    regular = str(getattr(settings, "PDF_FONT_REGULAR", "") or "").strip()
    bold = str(getattr(settings, "PDF_FONT_BOLD", "") or "").strip()
    if not regular and not bold:
        return "Helvetica", "Helvetica-Bold", False
    if not regular or not bold:
        raise ImproperlyConfigured(
            "Set both PDF_FONT_REGULAR and PDF_FONT_BOLD to Unicode-capable font files."
        )
    if not Path(regular).is_file() or not Path(bold).is_file():
        raise ImproperlyConfigured("Configured PDF Unicode font path does not exist.")

    registered = set(pdfmetrics.getRegisteredFontNames())
    if "SreeInvoiceRed" not in registered:
        pdfmetrics.registerFont(TTFont("SreeInvoiceRed", regular))
    if "SreeInvoiceRed-Bold" not in registered:
        pdfmetrics.registerFont(TTFont("SreeInvoiceRed-Bold", bold))
    pdfmetrics.registerFontFamily(
        "SreeInvoiceRed",
        normal="SreeInvoiceRed",
        bold="SreeInvoiceRed-Bold",
    )
    return "SreeInvoiceRed", "SreeInvoiceRed-Bold", True


def _safe(value):
    """Escape supplied values before using ReportLab's Paragraph markup."""
    return escape(str(value if value is not None else ""), quote=False).replace(
        "\n", "<br/>"
    )


def _decimal(value):
    try:
        return Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _money(value, unicode_ok=False):
    prefix = "₹ " if unicode_ok else "Rs. "
    return prefix + indian_format(_decimal(value))


def _date(value, fmt="%d %b %Y"):
    return value.strftime(fmt) if value else "-"


def _paragraph(text, style):
    return Paragraph(text, style)


def _styles(regular, bold):
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle(
            "SreeRedBrand", parent=base["Normal"], fontName=bold,
            fontSize=17, leading=20, textColor=BLACK,
        ),
        "brand_sub": ParagraphStyle(
            "SreeRedBrandSub", parent=base["Normal"], fontName=regular,
            fontSize=7, leading=9, textColor=MID,
        ),
        "invoice_title": ParagraphStyle(
            "SreeRedInvoiceTitle", parent=base["Normal"], fontName=bold,
            fontSize=20, leading=22, textColor=RED, alignment=TA_RIGHT,
        ),
        "invoice_sub": ParagraphStyle(
            "SreeRedInvoiceSub", parent=base["Normal"], fontName=regular,
            fontSize=7, leading=9, textColor=MID, alignment=TA_RIGHT,
        ),
        "section": ParagraphStyle(
            "SreeRedSection", parent=base["Normal"], fontName=bold,
            fontSize=8, leading=10, textColor=RED_DARK,
        ),
        "body": ParagraphStyle(
            "SreeRedBody", parent=base["Normal"], fontName=regular,
            fontSize=7.6, leading=10, textColor=INK,
        ),
        "body_bold": ParagraphStyle(
            "SreeRedBodyBold", parent=base["Normal"], fontName=bold,
            fontSize=8, leading=10.2, textColor=BLACK,
        ),
        "small": ParagraphStyle(
            "SreeRedSmall", parent=base["Normal"], fontName=regular,
            fontSize=6.5, leading=8.2, textColor=MID,
        ),
        "small_dark": ParagraphStyle(
            "SreeRedSmallDark", parent=base["Normal"], fontName=regular,
            fontSize=6.7, leading=8.5, textColor=INK,
        ),
        "table_head": ParagraphStyle(
            "SreeRedTableHead", parent=base["Normal"], fontName=bold,
            fontSize=6.1, leading=7.3, textColor=WHITE, alignment=TA_CENTER,
        ),
        "table_cell": ParagraphStyle(
            "SreeRedTableCell", parent=base["Normal"], fontName=regular,
            fontSize=6.25, leading=7.8, textColor=INK,
        ),
        "table_cell_bold": ParagraphStyle(
            "SreeRedTableCellBold", parent=base["Normal"], fontName=bold,
            fontSize=6.3, leading=7.8, textColor=BLACK,
        ),
        "table_center": ParagraphStyle(
            "SreeRedTableCenter", parent=base["Normal"], fontName=regular,
            fontSize=6.2, leading=7.6, textColor=INK, alignment=TA_CENTER,
        ),
        "right": ParagraphStyle(
            "SreeRedRight", parent=base["Normal"], fontName=regular,
            fontSize=7.1, leading=9, textColor=INK, alignment=TA_RIGHT,
        ),
        "right_bold": ParagraphStyle(
            "SreeRedRightBold", parent=base["Normal"], fontName=bold,
            fontSize=9.4, leading=11.5, textColor=WHITE, alignment=TA_RIGHT,
        ),
        "total_label": ParagraphStyle(
            "SreeRedTotalLabel", parent=base["Normal"], fontName=bold,
            fontSize=9, leading=11, textColor=WHITE,
        ),
        "words": ParagraphStyle(
            "SreeRedWords", parent=base["Normal"], fontName=regular,
            fontSize=7.1, leading=9.3, textColor=INK,
        ),
        "footer": ParagraphStyle(
            "SreeRedFooter", parent=base["Normal"], fontName=regular,
            fontSize=6.1, leading=7.8, textColor=WHITE,
        ),
        "footer_bold": ParagraphStyle(
            "SreeRedFooterBold", parent=base["Normal"], fontName=bold,
            fontSize=6.6, leading=8.2, textColor=WHITE,
        ),
    }


def _card_style(background=WHITE, border=BORDER, padding=7, top_accent=RED):
    commands = [
        ("BACKGROUND", (0, 0), (-1, -1), background),
        ("BOX", (0, 0), (-1, -1), 0.55, border),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), padding),
        ("RIGHTPADDING", (0, 0), (-1, -1), padding),
        ("TOPPADDING", (0, 0), (-1, -1), padding),
        ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
    ]
    if top_accent:
        commands.append(("LINEABOVE", (0, 0), (-1, 0), 1.5, top_accent))
    return TableStyle(commands)


def _normalise_logo_bytes(raw: bytes) -> bytes:
    """Convert supported uploads to PNG bytes for ReportLab (including WEBP)."""
    if not raw:
        return b""
    try:
        from PIL import Image as PILImage

        with PILImage.open(BytesIO(raw)) as source:
            image = source.convert("RGBA" if "A" in source.getbands() else "RGB")
            output = BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()
    except Exception:
        # ReportLab can read PNG/JPEG directly if Pillow is unavailable.
        return raw


def _read_logo_upload(company_settings):
    """Read a CompanySettings.logo ImageField when it exists and is configured."""
    try:
        logo_field = getattr(company_settings, "logo", None)
        if not logo_field:
            return b""
        if hasattr(logo_field, "open") and hasattr(logo_field, "read"):
            try:
                logo_field.open("rb")
                raw = logo_field.read()
                return _normalise_logo_bytes(raw)
            finally:
                try:
                    logo_field.close()
                except Exception:
                    pass
        # Also accept a plain path/string in custom deployments.
        logo_path = Path(str(logo_field))
        if logo_path.is_file():
            return _normalise_logo_bytes(logo_path.read_bytes())
    except Exception:
        # A missing migration, missing file or remote-storage error must not
        # prevent issuing a PDF; the branded monogram remains the fallback.
        return b""
    return b""


def _read_uploaded_image(company_settings, field_name):
    """Read an optional image field and normalise it for ReportLab."""
    try:
        image_field = getattr(company_settings, field_name, None)
        if not image_field:
            return b""
        if hasattr(image_field, "open") and hasattr(image_field, "read"):
            try:
                image_field.open("rb")
                return _normalise_logo_bytes(image_field.read())
            finally:
                try:
                    image_field.close()
                except Exception:
                    pass
        image_path = Path(str(image_field))
        if image_path.is_file():
            return _normalise_logo_bytes(image_path.read_bytes())
    except Exception:
        return b""
    return b""


def _uploaded_upi_qr_flowable(company_settings):
    """Return the merchant's uploaded static UPI QR image, if configured."""
    raw = _read_uploaded_image(company_settings, "upi_qr_code")
    if not raw:
        return None
    try:
        image = RLImage(BytesIO(raw), width=22 * mm, height=22 * mm, kind="proportional")
        image.hAlign = "CENTER"
        return image
    except Exception:
        return None


def _logo_flowable(regular, bold, company_settings=None):
    """Use the saved CompanySettings logo, then configured path, then red SC mark."""
    logo_bytes = _read_logo_upload(company_settings) if company_settings is not None else b""
    if logo_bytes:
        try:
            logo = RLImage(BytesIO(logo_bytes), width=18 * mm, height=18 * mm, kind="proportional")
            logo.hAlign = "LEFT"
            return logo
        except Exception:
            pass

    logo_path = str(getattr(settings, "PDF_COMPANY_LOGO_PATH", "") or "").strip()
    if logo_path and Path(logo_path).is_file():
        try:
            logo = RLImage(logo_path, width=18 * mm, height=18 * mm, kind="proportional")
            logo.hAlign = "LEFT"
            return logo
        except Exception:
            pass

    mark_style = ParagraphStyle(
        "SreeRedMonogram", fontName=bold, fontSize=11, leading=13,
        textColor=WHITE, alignment=TA_CENTER,
    )
    mark = Table([[_paragraph("SC", mark_style)]], colWidths=[17 * mm], rowHeights=[17 * mm])
    mark.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), RED),
        ("BOX", (0, 0), (-1, -1), 0.8, RED_DARK),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return mark


def _load_company_settings_for_pdf():
    """Load only columns present in the current DB schema.

    This keeps PDF generation usable while a newly added optional logo column is
    awaiting its migration. It does not replace the required migration for the
    company-settings API or logo upload endpoint.
    """
    model_fields = list(CompanySettings._meta.concrete_fields)
    try:
        with connection.cursor() as cursor:
            description = connection.introspection.get_table_description(
                cursor, CompanySettings._meta.db_table
            )
        database_columns = {column.name for column in description}
        available_names = [field.name for field in model_fields if field.column in database_columns]
        settings_obj = CompanySettings.objects.only(*available_names).filter(pk=1).first()
        if settings_obj is None:
            settings_obj = CompanySettings()
        # Mark missing optional fields as explicitly empty so deferred-field
        # access cannot issue another SELECT against a missing DB column.
        for field in model_fields:
            if field.column not in database_columns:
                settings_obj.__dict__[field.attname] = None if field.null else ""
        return settings_obj
    except Exception:
        # Preserve the established behaviour for databases that do not support
        # introspection or in installations with a different settings manager.
        return CompanySettings.load()


def _optional_setting(company_settings, names, default=""):
    for name in names:
        try:
            value = getattr(company_settings, name, None)
            if value:
                return str(value).strip()
        except Exception:
            continue
    return default


def _find_upi_id(company_settings, bank_details):
    """Find a UPI VPA from a dedicated setting/field or an explicit bank-details line."""
    configured = _optional_setting(
        company_settings,
        ("upi_id", "upi_vpa", "upi_address", "payment_upi_id"),
        default="",
    )
    if not configured:
        configured = str(
            getattr(settings, "PDF_UPI_ID", "")
            or getattr(settings, "UPI_ID", "")
            or ""
        ).strip()
    if configured and re.fullmatch(r"[A-Za-z0-9._-]{2,}@[A-Za-z0-9.-]{2,}", configured):
        return configured

    text = str(bank_details or "")
    match = re.search(
        r"(?im)^\s*(?:UPI(?:\s*ID)?|VPA|PAYMENT\s*ID)\s*[:=-]\s*"
        r"([A-Za-z0-9._-]{2,}@[A-Za-z0-9.-]{2,})\s*$",
        text,
    )
    return match.group(1) if match else ""


def _upi_qr_flowable(company_settings, company, invoice, bank_details):
    """Create a real invoice-specific UPI QR; return None when no VPA is configured."""
    upi_id = _find_upi_id(company_settings, bank_details)
    amount = _decimal(invoice.grand_total).quantize(Decimal("0.01"))
    if not upi_id or amount <= 0:
        return None

    payee = _optional_setting(
        company_settings,
        ("upi_payee_name", "payment_payee_name"),
        default=str(getattr(settings, "PDF_UPI_PAYEE_NAME", "") or company),
    ) or company
    reference = str(invoice.number or invoice.pk or "Invoice")
    payload = "upi://pay?" + urlencode({
        "pa": upi_id,
        "pn": payee[:50],
        "am": f"{amount:.2f}",
        "cu": "INR",
        "tn": f"Invoice {reference}"[:50],
    })

    qr_size = 22 * mm
    widget = QrCodeWidget(payload)
    widget.barWidth = qr_size
    widget.barHeight = qr_size
    drawing = Drawing(qr_size, qr_size)
    drawing.add(widget)
    return drawing


def _build_header(company, legal_name, invoice, company_settings, styles, regular, bold, unicode_ok):
    company_address = invoice.company_address_snapshot or company_settings.address
    company_phone = invoice.company_phone_snapshot or company_settings.phone
    company_email = invoice.company_email_snapshot or company_settings.email
    company_gstin = invoice.company_gstin_snapshot or (
        company_settings.gstin if invoice.company_gst_registered_snapshot else ""
    )
    company_website = getattr(company_settings, "website", "") or ""
    doc_label = "TAX INVOICE" if invoice.company_gst_registered_snapshot else "BILL OF SUPPLY"

    brand_copy = [
        _paragraph(_safe(company), styles["brand"]),
        _paragraph(_safe(legal_name or "Business Billing"), styles["brand_sub"]),
        _paragraph(_safe(company_address or "Business address not configured"), styles["small_dark"]),
    ]
    contact_parts = []
    if company_phone:
        contact_parts.append(f"Phone: {_safe(company_phone)}")
    if company_email:
        contact_parts.append(f"Email: {_safe(company_email)}")
    if company_website:
        contact_parts.append(f"Web: {_safe(company_website)}")
    if company_gstin:
        contact_parts.append(f"GSTIN: <b>{_safe(company_gstin)}</b>")
    if contact_parts:
        brand_copy.append(_paragraph("  |  ".join(contact_parts), styles["small_dark"]))

    logo = _logo_flowable(regular, bold, company_settings)
    left_header = Table([[logo, brand_copy]], colWidths=[21 * mm, 82 * mm])
    left_header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    title = _paragraph(doc_label, styles["invoice_title"])
    meta_rows = [
        [_paragraph("Invoice No.", styles["small_dark"]), _paragraph(f"<b>{_safe(invoice.number or 'DRAFT')}</b>", styles["small_dark"])],
        [_paragraph("Date", styles["small_dark"]), _paragraph(_date(invoice.issue_date, "%d %b %Y"), styles["small_dark"])],
        [_paragraph("Due Date", styles["small_dark"]), _paragraph(_date(invoice.due_date, "%d %b %Y"), styles["small_dark"])],
        [_paragraph("Status", styles["small_dark"]), _paragraph(_safe(str(invoice.status or "issued").replace("_", " ").title()), styles["small_dark"])],
    ]
    meta = Table(meta_rows, colWidths=[24 * mm, 43 * mm])
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, BORDER),
        ("TEXTCOLOR", (0, 0), (0, -1), MID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LINEBEFORE", (1, 0), (1, -1), 1.0, RED),
    ]))
    right_header = Table([[title], [Spacer(1, 2 * mm)], [meta]], colWidths=[72 * mm])
    right_header.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    header = Table([[left_header, right_header]], colWidths=[CONTENT_WIDTH - 72 * mm, 72 * mm])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return header, company_address, company_phone, company_email, company_gstin, doc_label


def _party_card(label, name, details, width, styles):
    # One compact details paragraph avoids excessive row padding and keeps the
    # seller / buyer panels aligned as in the supplied quotation reference.
    detail_markup = "<br/>".join(item for item in details if item)
    rows = [
        [_paragraph(_safe(label.upper()), styles["section"])],
        [_paragraph(f"<b>{_safe(name or '-')}</b>", styles["body_bold"])],
        [_paragraph(detail_markup or "-", styles["small_dark"])],
    ]
    card = Table(rows, colWidths=[width - 12])
    card.setStyle(_card_style(WHITE, BORDER, 6, RED))
    return card


def render_invoice_pdf(invoice):
    """Render a red/black/white A4 GST invoice with a quotation-style structure."""
    regular, bold, unicode_ok = _font_names()
    styles = _styles(regular, bold)
    buffer = BytesIO()
    company_settings = _load_company_settings_for_pdf()

    company = (
        invoice.company_name_snapshot
        or company_settings.trade_name
        or company_settings.legal_name
        or "Sree Computers"
    )
    legal_name = company_settings.legal_name or company
    company_address = invoice.company_address_snapshot or company_settings.address
    company_phone = invoice.company_phone_snapshot or company_settings.phone
    company_email = invoice.company_email_snapshot or company_settings.email
    company_gstin = invoice.company_gstin_snapshot or (
        company_settings.gstin if invoice.company_gst_registered_snapshot else ""
    )
    company_state = getattr(company_settings, "state_code", "") or ""
    company_website = getattr(company_settings, "website", "") or ""

    customer = getattr(invoice, "customer", None)
    customer_name = invoice.customer_name_snapshot or getattr(customer, "name", "Customer")
    customer_address = invoice.customer_billing_address_snapshot or getattr(customer, "billing_address", "")
    customer_phone = invoice.customer_phone_snapshot or getattr(customer, "phone", "")
    customer_email = invoice.customer_email_snapshot or getattr(customer, "email", "")
    customer_state = getattr(customer, "state_code", "") or ""
    customer_gstin = invoice.customer_gstin_snapshot or getattr(customer, "gstin", "")

    doc_label = "TAX INVOICE" if invoice.company_gst_registered_snapshot else "BILL OF SUPPLY"
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=RIGHT_MARGIN,
        leftMargin=LEFT_MARGIN,
        topMargin=TOP_MARGIN,
        bottomMargin=BOTTOM_MARGIN,
        title=f"{doc_label} {invoice.number or invoice.pk}",
        author=company,
        subject=f"Customer billing document for {customer_name}",
    )

    story = []
    header, _, _, _, _, _ = _build_header(
        company, legal_name, invoice, company_settings, styles, regular, bold, unicode_ok
    )
    story.append(header)
    story.append(Spacer(1, 2 * mm))

    # Thin red separator mirrors the reference quotation's brand divider.
    divider = Table([[""]], colWidths=[CONTENT_WIDTH], rowHeights=[1.3 * mm])
    divider.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), RED)]))
    story.append(divider)
    story.append(Spacer(1, 2 * mm))

    seller_details = [
        _safe(company_address or "Business address not configured"),
        f"Phone: {_safe(company_phone)}" if company_phone else "",
        f"Email: {_safe(company_email)}" if company_email else "",
        f"GSTIN: <b>{_safe(company_gstin)}</b>" if company_gstin else "GSTIN: Not applicable",
        f"State Code: {_safe(company_state)}" if company_state else "",
    ]
    customer_details = [
        _safe(customer_address or "Billing address not provided"),
        f"Phone: {_safe(customer_phone)}" if customer_phone else "Phone: -",
        f"Email: {_safe(customer_email)}" if customer_email else "Email: -",
        f"GSTIN: <b>{_safe(customer_gstin)}</b>" if customer_gstin else "Unregistered customer",
        f"State Code: {_safe(customer_state)}" if customer_state else "",
        f"Place of Supply: <b>{_safe(invoice.place_of_supply_name or '-')}</b> ({_safe(invoice.place_of_supply_code or '-')})",
    ]
    from_card = _party_card("From", legal_name or company, seller_details, CONTENT_WIDTH / 2, styles)
    bill_card = _party_card("Bill To", customer_name, customer_details, CONTENT_WIDTH / 2, styles)
    parties = Table([[from_card, bill_card]], colWidths=[CONTENT_WIDTH / 2, CONTENT_WIDTH / 2])
    parties.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(parties)
    story.append(Spacer(1, 2.5 * mm))

    # Item table uses server-calculated invoice line values only.
    headings = ["#", "DESCRIPTION", "HSN / SAC", "QTY", "UNIT", "RATE (Rs.)", "TAXABLE", "GST %", "TAX (Rs.)", "AMOUNT (Rs.)"]
    rows = [[_paragraph(_safe(item), styles["table_head"]) for item in headings]]
    invoice_lines = invoice.lines.select_related("product").prefetch_related("stock_units")
    for index, line in enumerate(invoice_lines, 1):
        serials = list(line.stock_units.values_list("serial_number", flat=True))
        description = f"<b>{_safe(line.product_name)}</b>"
        if line.sku:
            description += f"<br/><font color='#666666' size='5.6'>SKU: {_safe(line.sku)}</font>"
        if serials:
            description += f"<br/><font color='#666666' size='5.6'>Serial: {_safe(', '.join(serials))}</font>"
        unit = getattr(getattr(line, "product", None), "unit", "") or "Nos"
        tax_amount = _decimal(line.cgst) + _decimal(line.sgst) + _decimal(line.igst)
        rows.append([
            _paragraph(str(index), styles["table_center"]),
            _paragraph(description, styles["table_cell"]),
            _paragraph(_safe(line.hsn_sac or "-"), styles["table_center"]),
            _paragraph(str(line.quantity), styles["table_center"]),
            _paragraph(_safe(unit), styles["table_center"]),
            _paragraph(indian_format(line.unit_price), styles["table_cell"]),
            _paragraph(indian_format(line.taxable_value), styles["table_cell"]),
            _paragraph(f"{indian_format(line.tax_rate)}%", styles["table_center"]),
            _paragraph(indian_format(tax_amount), styles["table_cell"]),
            _paragraph(indian_format(line.line_total), styles["table_cell_bold"]),
        ])

    # Total width = 182 mm, the printable content width for A4.
    widths = [6, 39, 15, 8, 10, 17, 21, 10, 17, 39]
    item_table = Table(
        rows,
        colWidths=[width * mm for width in widths],
        repeatRows=1,
        hAlign="LEFT",
    )
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), BLACK),
        ("LINEBELOW", (0, 0), (-1, 0), 2.0, RED),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
        ("TOPPADDING", (0, 1), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 3.5),
    ]
    for row_index in range(1, len(rows)):
        if row_index % 2 == 0:
            commands.append(("BACKGROUND", (0, row_index), (-1, row_index), PALE))
    item_table.setStyle(TableStyle(commands))
    story.append(item_table)
    story.append(Spacer(1, 2.5 * mm))

    total_tax = _decimal(invoice.cgst_total) + _decimal(invoice.sgst_total) + _decimal(invoice.igst_total)
    totals_rows = [
        [_paragraph("Subtotal / Taxable Value", styles["small_dark"]), _paragraph(_money(invoice.taxable_total, unicode_ok), styles["right"])],
        [_paragraph("CGST", styles["small_dark"]), _paragraph(_money(invoice.cgst_total, unicode_ok), styles["right"])],
        [_paragraph("SGST", styles["small_dark"]), _paragraph(_money(invoice.sgst_total, unicode_ok), styles["right"])],
        [_paragraph("IGST", styles["small_dark"]), _paragraph(_money(invoice.igst_total, unicode_ok), styles["right"])],
    ]
    if total_tax:
        totals_rows.append([_paragraph("Total Tax", styles["small_dark"]), _paragraph(_money(total_tax, unicode_ok), styles["right"])])
    totals_rows.append([_paragraph("Round Off", styles["small_dark"]), _paragraph(_money(invoice.round_off, unicode_ok), styles["right"])])
    totals_rows.append([
        _paragraph("GRAND TOTAL", styles["total_label"]),
        _paragraph(_money(invoice.grand_total, unicode_ok), styles["right_bold"]),
    ])
    totals_table = Table(totals_rows, colWidths=[42 * mm, 39 * mm], hAlign="RIGHT")
    totals_commands = [
        ("BACKGROUND", (0, 0), (-1, -2), WHITE),
        ("LINEBELOW", (0, 0), (-1, -2), 0.3, BORDER),
        ("BACKGROUND", (0, -1), (-1, -1), RED),
        ("BOX", (0, -1), (-1, -1), 0.8, RED_DARK),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    totals_table.setStyle(TableStyle(totals_commands))
    story.append(totals_table)
    story.append(Spacer(1, 2 * mm))

    words_text = (
        f"<font color='#C51F2B'><b>AMOUNT IN WORDS</b></font><br/>"
        f"{_safe(amount_in_words(invoice.grand_total))}"
    )
    words_table = Table([[_paragraph(words_text, styles["words"])]], colWidths=[CONTENT_WIDTH])
    words_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("BOX", (0, 0), (-1, -1), 0.8, RED),
        ("LINEBEFORE", (0, 0), (0, -1), 3, RED),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(words_table)
    story.append(Spacer(1, 2.5 * mm))

    # Three-column closing section mirrors the supplied reference: terms,
    # payment/bank details, and authorised signature.
    terms_text = invoice.company_invoice_terms_snapshot or "Thank you for your business."
    bank_text = invoice.company_bank_details_snapshot or "Bank details not configured."
    terms_cell = Table([
        [_paragraph("TERMS &amp; CONDITIONS", styles["section"])],
        [_paragraph(_safe(terms_text), styles["small_dark"])],
    ], colWidths=[CONTENT_WIDTH / 3 - 10])
    # Prefer the merchant's uploaded Google Pay / UPI QR image. If none is
    # uploaded, retain the existing invoice-amount-specific generated QR.
    qr_flowable = _uploaded_upi_qr_flowable(company_settings)
    if qr_flowable is None:
        qr_flowable = _upi_qr_flowable(company_settings, company, invoice, bank_text)
    bank_width = CONTENT_WIDTH / 3 - 10
    if qr_flowable is not None:
        bank_copy_width = bank_width - 27 * mm
        bank_copy = _paragraph(_safe(bank_text), styles["small_dark"])
        qr_caption = Paragraph(
            "<font color='#C51F2B'><b>SCAN &amp; PAY</b></font><br/>UPI QR",
            ParagraphStyle(
                "SreeRedQrCaption", parent=styles["small_dark"],
                fontSize=5.8, leading=7, alignment=TA_CENTER,
            ),
        )
        qr_box = Table([[qr_flowable], [qr_caption]], colWidths=[25 * mm])
        qr_box.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.65, RED),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
            ("TOPPADDING", (0, 0), (-1, 0), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 1.5),
            ("TOPPADDING", (0, 1), (-1, 1), 2),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 2),
        ]))
        payment_content = Table([[bank_copy, qr_box]], colWidths=[bank_copy_width, 25 * mm])
        payment_content.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
    else:
        payment_content = _paragraph(
            _safe(bank_text) + "<br/><br/><font color='#707070'>UPI QR not shown. Configure a valid UPI ID to enable Scan &amp; Pay.</font>",
            styles["small_dark"],
        )
    bank_cell = Table([
        [_paragraph("PAYMENT DETAILS", styles["section"])],
        [payment_content],
    ], colWidths=[bank_width])
    sign_cell = Table([
        [_paragraph("AUTHORISED BY", styles["section"])],
        [Spacer(1, 8 * mm)],
        [_paragraph("________________________", styles["small_dark"])],
        [_paragraph(f"<b>For {_safe(company)}</b><br/>Authorised Signatory", styles["small_dark"])],
    ], colWidths=[CONTENT_WIDTH / 3 - 10])
    bottom = Table(
        [[terms_cell, bank_cell, sign_cell]],
        colWidths=[CONTENT_WIDTH / 3] * 3,
    )
    bottom.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("LINEABOVE", (0, 0), (-1, -1), 1.6, RED),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(KeepTogether(bottom))

    def draw_page(canvas, document):
        canvas.saveState()
        # Red top rail; thin black divider above the contact footer.
        canvas.setFillColor(RED)
        canvas.rect(0, PAGE_HEIGHT - 3 * mm, PAGE_WIDTH, 3 * mm, stroke=0, fill=1)
        canvas.setFillColor(BLACK)
        canvas.rect(0, 0, PAGE_WIDTH, 13 * mm, stroke=0, fill=1)
        canvas.setFillColor(RED)
        canvas.rect(0, 13 * mm, PAGE_WIDTH, 0.8 * mm, stroke=0, fill=1)

        footer_parts = []
        if company_phone:
            footer_parts.append(company_phone)
        if company_email:
            footer_parts.append(company_email)
        if company_website:
            footer_parts.append(company_website)
        footer_text = "   |   ".join(footer_parts) or company
        canvas.setFont(bold, 6.5)
        canvas.setFillColor(WHITE)
        canvas.drawString(LEFT_MARGIN, 7.2 * mm, footer_text[:115])
        canvas.setFont(regular, 6.2)
        canvas.drawRightString(PAGE_WIDTH - RIGHT_MARGIN, 7.2 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    return buffer.getvalue()
