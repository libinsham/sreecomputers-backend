from django.urls import path
from .views import ReportIndexView, ReportView
urlpatterns = [
    path("reports/", ReportIndexView.as_view(), name="report-index"),
    path("reports/<slug:slug>/", ReportView.as_view(), name="report"),
]
