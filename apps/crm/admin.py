from django.contrib import admin
from .models import Company, Customer, FollowUp, Lead, LeadSource


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "email", "status", "priority", "assigned_to", "created_at")
    list_filter = ("status", "priority", "source")
    search_fields = ("name", "phone", "email", "company_name")
    readonly_fields = ("created_at", "updated_at", "converted_at")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "phone", "email", "state_code", "is_active")
    list_filter = ("kind", "is_active", "state_code")
    search_fields = ("name", "phone", "email", "gstin")


admin.site.register([Company, FollowUp, LeadSource])
