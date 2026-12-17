from rest_framework import viewsets
from apps.accounts import audit
from apps.core.permissions import CatalogPermission
from .models import Brand, Product, ProductCategory
from .serializers import BrandSerializer, ProductCategorySerializer, ProductSerializer

class ProductCategoryViewSet(viewsets.ModelViewSet):
    queryset = ProductCategory.objects.all()
    serializer_class = ProductCategorySerializer
    permission_classes = [CatalogPermission]

class BrandViewSet(viewsets.ModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    permission_classes = [CatalogPermission]

class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related("category", "brand").all()
    serializer_class = ProductSerializer
    permission_classes = [CatalogPermission]
    search_fields = ["sku", "name", "hsn_sac"]
    filterset_fields = ["category", "brand", "serialized", "is_active"]
    ordering_fields = ["name", "sku", "selling_price", "created_at"]

    def perform_create(self, serializer):
        product = serializer.save()
        audit.record(audit.PRODUCT_CREATED, actor=self.request.user, target=product, request=self.request)

    def perform_update(self, serializer):
        product = serializer.save()
        audit.record(audit.PRODUCT_UPDATED, actor=self.request.user, target=product, request=self.request)
