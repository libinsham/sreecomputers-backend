from django.db.models import Sum
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, Role
from apps.crm.selectors import visible_leads
from apps.crm.models import Customer
from apps.inventory.models import StockMovement, StockUnit
from apps.catalog.models import Product
from apps.sales.models import Invoice, Payment


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        today = timezone.localdate()
        result = {"date": today.isoformat(), "role": user.role, "cards": {}, "recent_activity": []}
        if user.role in {Role.SUPER_ADMIN, Role.MANAGER, Role.SALES_1, Role.SALES_2}:
            leads = visible_leads(user)
            result["cards"].update({"leads": leads.count(), "leads_added_this_month": leads.filter(created_at__date__gte=today.replace(day=1)).count()})
            result["recent_activity"] = list(AuditLog.objects.filter(target_type="Lead", actor=user).values("action", "target_id", "created_at")[:8])
        if user.role in {Role.SUPER_ADMIN, Role.MANAGER, Role.ACCOUNTS_STOCK}:
            invoices = Invoice.objects.exclude(status=Invoice.Status.CANCELLED)
            result["cards"].update({
                "invoices_this_month": invoices.filter(issue_date__year=today.year, issue_date__month=today.month).count(),
                "invoice_value_this_month": str(invoices.filter(issue_date__year=today.year, issue_date__month=today.month).aggregate(v=Sum("grand_total"))["v"] or 0),
                "customers": Customer.objects.filter(is_active=True).count(),
                "serialized_units_available": StockUnit.objects.filter(status=StockUnit.Status.AVAILABLE).count(),
            })
        if user.role in {Role.SUPER_ADMIN, Role.MANAGER, Role.ACCOUNTS_STOCK}:
            movement_rows = StockMovement.objects.values("product_id").aggregate(m=Sum("quantity"))
            result["cards"]["stock_movements_recorded"] = StockMovement.objects.count()
        return Response(result)
