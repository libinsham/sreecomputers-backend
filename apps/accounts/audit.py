from .models import AuditLog


def record(action, *, actor=None, target=None, target_type="", target_id="", changes=None, request=None, actor_username=""):
    """Write one audit entry. Never put passwords or tokens in `changes`."""
    if target is not None:
        target_type = target_type or target.__class__.__name__
        target_id = target_id or str(getattr(target, "pk", ""))
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    ip = request.META.get("REMOTE_ADDR") if request is not None else None
    return AuditLog.objects.create(
        actor=actor,
        actor_username=actor_username or (actor.get_username() if actor else ""),
        action=action,
        target_type=target_type,
        target_id=target_id,
        changes=changes or {},
        ip_address=ip,
    )


# Action names
LOGIN_SUCCESS = "auth.login.success"
LOGIN_FAILED = "auth.login.failed"
LOGOUT = "auth.logout"
USER_CREATED = "user.created"
USER_UPDATED = "user.updated"
USER_DEACTIVATED = "user.deactivated"
USER_ACTIVATED = "user.activated"
LEAD_CREATED = "lead.created"
LEAD_UPDATED = "lead.updated"
LEAD_SHARING_CHANGED = "lead.sharing_changed"
LEAD_DELETED = "lead.deleted"
LEAD_ENQUIRY_LINKED = "lead.enquiry_linked"
LEAD_CUSTOMER_LINKED = "lead.customer_linked"
LEAD_CONVERTED = "lead.converted"
CUSTOMER_CREATED = "customer.created"
CUSTOMER_UPDATED = "customer.updated"
PRODUCT_CREATED = "product.created"
PRODUCT_UPDATED = "product.updated"
SUPPLIER_CREATED = "supplier.created"
SUPPLIER_UPDATED = "supplier.updated"
PURCHASE_CREATED = "purchase.created"
PURCHASE_ORDERED = "purchase.ordered"
PURCHASE_CANCELLED = "purchase.cancelled"
GOODS_RECEIVED = "stock.goods_received"
STOCK_ADJUSTED = "stock.adjusted"
STOCK_TRANSFERRED = "stock.transferred"
UNIT_UPDATED = "stock.unit_updated"
SETTINGS_UPDATED = "settings.updated"
QUOTATION_CREATED = "quotation.created"
QUOTATION_CONVERTED = "quotation.converted"
ORDER_CREATED = "order.created"
ORDER_CANCELLED = "order.cancelled"
INVOICE_ISSUED = "invoice.issued"
INVOICE_CANCELLED = "invoice.cancelled"
CREDIT_NOTE_ISSUED = "credit_note.issued"
PAYMENT_RECORDED = "payment.recorded"
PAYMENT_ALLOCATED = "payment.allocated"
PAYMENT_REVERSED = "payment.reversed"
REFUND_RECORDED = "refund.recorded"
