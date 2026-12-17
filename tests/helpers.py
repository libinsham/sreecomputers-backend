from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import Role, User

PASSWORD = "Str0ng-Test-Pass!"


def make_users():
    """One separate account per role."""
    return {
        "admin": User.objects.create_user("admin", "admin@example.com", PASSWORD, role=Role.SUPER_ADMIN),
        "manager": User.objects.create_user("manager", "manager@example.com", PASSWORD, role=Role.MANAGER),
        "sales1": User.objects.create_user("sales1", "sales1@example.com", PASSWORD, role=Role.SALES_1),
        "sales2": User.objects.create_user("sales2", "sales2@example.com", PASSWORD, role=Role.SALES_2),
        "stock": User.objects.create_user("stock", "stock@example.com", PASSWORD, role=Role.ACCOUNTS_STOCK),
    }


def client_for(user=None):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    return c


def reset_throttles():
    cache.clear()


def api_post(client, name, data=None, args=None, **extra):
    from django.urls import reverse

    return client.post(reverse(name, args=args or []), data or {}, format="json", **extra)
