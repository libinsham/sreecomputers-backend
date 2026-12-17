from rest_framework.routers import DefaultRouter
from .views import CompanyViewSet, CustomerViewSet, FollowUpViewSet, LeadSourceViewSet, LeadViewSet
router = DefaultRouter()
router.register("lead-sources", LeadSourceViewSet, basename="lead-source")
router.register("companies", CompanyViewSet, basename="company")
router.register("customers", CustomerViewSet, basename="customer")
router.register("leads", LeadViewSet, basename="lead")
router.register("follow-ups", FollowUpViewSet, basename="follow-up")
urlpatterns = router.urls
