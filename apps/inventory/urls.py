from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import GoodsReceiptViewSet, PurchaseOrderViewSet, StockAdjustmentView, StockMovementViewSet, StockUnitViewSet, SupplierViewSet
router = DefaultRouter()
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("purchase-orders", PurchaseOrderViewSet, basename="purchase-order")
router.register("receipts", GoodsReceiptViewSet, basename="goods-receipt")
router.register("stock/units", StockUnitViewSet, basename="stock-unit")
router.register("stock/movements", StockMovementViewSet, basename="stock-movement")
urlpatterns = [path("stock/adjustments/", StockAdjustmentView.as_view(), name="stock-adjustment")] + router.urls
