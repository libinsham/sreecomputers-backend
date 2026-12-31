from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("", RedirectView.as_view(url="/static/app/pages/login.html", permanent=False), name="home"),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/crm/", include("apps.crm.urls")),
    path("api/v1/catalog/", include("apps.catalog.urls")),
    path("api/v1/inventory/", include("apps.inventory.urls")),
    path("api/v1/sales/", include("apps.sales.urls")),
    path("api/v1/", include("apps.dashboard.urls")),
    path("api/v1/", include("apps.reports.urls")),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("app/leads/", RedirectView.as_view(url="/static/app/pages/leads.html", permanent=False), name="web-leads"),
    path("app/customers/", RedirectView.as_view(url="/static/app/pages/customers.html", permanent=False), name="web-customers"),
    path("app/products/", RedirectView.as_view(url="/static/app/pages/products.html", permanent=False), name="web-products"),
    path("app/stock/", RedirectView.as_view(url="/static/app/pages/stock.html", permanent=False), name="web-stock"),
    path("app/suppliers/", RedirectView.as_view(url="/static/app/pages/suppliers.html", permanent=False), name="web-suppliers"),
    path("app/purchase-orders/", RedirectView.as_view(url="/static/app/pages/purchase-orders.html", permanent=False), name="web-purchase-orders"),
    path("app/receipts/", RedirectView.as_view(url="/static/app/pages/receipts.html", permanent=False), name="web-receipts"),
    path("app/quotations/", RedirectView.as_view(url="/static/app/pages/quotations.html", permanent=False), name="web-quotations"),
    path("app/orders/", RedirectView.as_view(url="/static/app/pages/orders.html", permanent=False), name="web-orders"),
    path("app/invoices/", RedirectView.as_view(url="/static/app/pages/invoices.html", permanent=False), name="web-invoices"),
    path("app/payments/", RedirectView.as_view(url="/static/app/pages/payments.html", permanent=False), name="web-payments"),
    path("app/reports/", RedirectView.as_view(url="/static/app/pages/reports.html", permanent=False), name="web-reports"),
    path("app/settings/", RedirectView.as_view(url="/static/app/pages/settings.html", permanent=False), name="web-settings"),
    path("app/login/", RedirectView.as_view(url="/static/app/pages/login.html", permanent=False), name="web-login"),
    path("app/purchase-order-detail/", RedirectView.as_view(url="/static/app/pages/purchase-order-detail.html", permanent=False), name="web-purchase-order-detail"),
    path("app/invoice-detail/", RedirectView.as_view(url="/static/app/pages/invoice-detail.html", permanent=False), name="web-invoice-detail"),
    path("app/purchase-order-form/", RedirectView.as_view(url="/static/app/pages/purchase-order-form.html", permanent=False), name="web-purchase-order-form"),
    path("app/receive-goods/", RedirectView.as_view(url="/static/app/pages/receive-goods.html", permanent=False), name="web-receive-goods"),
    path("app/quotation-form/", RedirectView.as_view(url="/static/app/pages/quotation-form.html", permanent=False), name="web-quotation-form"),
    path("app/order-form/", RedirectView.as_view(url="/static/app/pages/order-form.html", permanent=False), name="web-order-form"),
    path("app/payment-form/", RedirectView.as_view(url="/static/app/pages/payment-form.html", permanent=False), name="web-payment-form"),
    path("app/", RedirectView.as_view(url="/static/app/pages/dashboard.html", permanent=False), name="dashboard-home"),
]

# Serve uploaded company logos locally during development. In production,
# configure the web server to serve MEDIA_URL from MEDIA_ROOT.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
