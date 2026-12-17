from django.contrib import admin
from .models import Brand, Product, ProductCategory


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "category", "brand", "selling_price", "serialized", "is_active")
    list_filter = ("serialized", "is_active", "tax_treatment")
    search_fields = ("sku", "name", "hsn_sac")

admin.site.register([Brand, ProductCategory])
