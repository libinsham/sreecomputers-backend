from django.urls import path

from .views import CompanySettingsView, StatesView

urlpatterns = [
    path("company-settings/", CompanySettingsView.as_view(), name="company-settings"),
    path("gst/states/", StatesView.as_view(), name="gst-states"),
]
