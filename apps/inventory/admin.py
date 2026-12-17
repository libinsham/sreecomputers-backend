from django.contrib import admin
from .models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine, StockMovement, StockUnit, Supplier


class PurchaseOrderLineInline(admin.TabularInline):
    model = PurchaseOrderLine
    extra = 0


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("number", "supplier", "order_date", "status", "grand_total")
    list_filter = ("status", "order_date")
    search_fields = ("number", "supplier__name")
    inlines = [PurchaseOrderLineInline]

@admin.register(StockUnit)
class StockUnitAdmin(admin.ModelAdmin):
    list_display = ("serial_number", "product", "status", "purchase_cost", "warranty_end")
    list_filter = ("status", "product")
    search_fields = ("serial_number", "product__sku", "product__name")

admin.site.register([Supplier, GoodsReceipt, GoodsReceiptLine, StockMovement])
