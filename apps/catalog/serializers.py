from rest_framework import serializers
from apps.accounts.models import Role
from .models import Brand, Product, ProductCategory

class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = "__all__"

class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = "__all__"

class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    class Meta:
        model = Product
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request and getattr(request.user, "role", None) in {Role.SALES_1, Role.SALES_2}:
            # Sales users may view catalog prices but must not see supplier cost.
            fields.pop("purchase_cost", None)
        return fields

    def validate_tax_rate(self, value):
        if value < 0 or value > 100: raise serializers.ValidationError("Tax rate must be between 0 and 100.")
        return value
