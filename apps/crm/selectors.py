from django.db.models import Q
from apps.accounts.models import Role
from .models import Lead, Customer, Company


def visible_leads(user):
    qs = Lead.objects.select_related("source", "assigned_to", "customer", "company")
    if user.role in {Role.SUPER_ADMIN, Role.MANAGER}:
        return qs
    return qs.filter(assigned_to=user) | qs.filter(shared_with=user)


def visible_customers(user):
    qs = Customer.objects.select_related("company")
    if user.role in {Role.SUPER_ADMIN, Role.MANAGER}:
        return qs
    return qs.filter(created_by=user) | qs.filter(leads__in=visible_leads(user)).distinct()


def visible_companies(user):
    qs = Company.objects.all()
    if user.role in {Role.SUPER_ADMIN, Role.MANAGER}:
        return qs
    return qs.filter(
        Q(created_by=user) | Q(leads__in=visible_leads(user)) | Q(customers__in=visible_customers(user))
    ).distinct()
