"""Server-side, role-based permission classes. Roles are stored on User.role (documented custom model)."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.accounts.models import Role

CRM_ROLES = {Role.SUPER_ADMIN, Role.MANAGER, Role.SALES_1, Role.SALES_2}
PRIVILEGED_ROLES = {Role.SUPER_ADMIN, Role.MANAGER}
SALES_ROLES = {Role.SALES_1, Role.SALES_2}


def _active(user):
    return bool(user and user.is_authenticated and user.is_active)


class IsSuperAdmin(BasePermission):
    message = "Only a Super Admin can perform this action."

    def has_permission(self, request, view):
        return _active(request.user) and request.user.role == Role.SUPER_ADMIN


class IsManagerOrAbove(BasePermission):
    message = "Only a Manager or Super Admin can perform this action."

    def has_permission(self, request, view):
        return _active(request.user) and request.user.role in PRIVILEGED_ROLES


class HasCRMAccess(BasePermission):
    """Accounts / Stock has no CRM access by default."""

    message = "Your role does not have CRM access."

    def has_permission(self, request, view):
        return _active(request.user) and request.user.role in CRM_ROLES


# ---- Inventory / catalog ----
ALL_ROLES = frozenset(Role.values)
CATALOG_WRITE_ROLES = frozenset({Role.SUPER_ADMIN, Role.MANAGER, Role.ACCOUNTS_STOCK})
INVENTORY_READ_ROLES = frozenset({Role.SUPER_ADMIN, Role.MANAGER, Role.ACCOUNTS_STOCK})
INVENTORY_WRITE_ROLES = frozenset({Role.SUPER_ADMIN, Role.ACCOUNTS_STOCK})
COST_VISIBLE_ROLES = INVENTORY_READ_ROLES  # sales employees never see cost prices


def role_permission(read_roles, write_roles, message="Your role does not have access to this."):
    """Safe methods need a role in `read_roles`; everything else needs a role in `write_roles`."""

    class RolePermission(BasePermission):
        def has_permission(self, request, view):
            if not _active(request.user):
                return False
            allowed = read_roles if request.method in SAFE_METHODS else write_roles
            return request.user.role in allowed

    RolePermission.message = message
    return RolePermission


CatalogPermission = role_permission(
    ALL_ROLES, CATALOG_WRITE_ROLES, "Only Super Admin, Manager or Accounts / Stock can change the catalog."
)
InventoryPermission = role_permission(
    INVENTORY_READ_ROLES, INVENTORY_WRITE_ROLES,
    "Inventory and purchasing: Manager has read-only access; Super Admin and Accounts / Stock can make changes.",
)

# ---- Sales documents and finance ----
SALES_DOC_ROLES = frozenset({Role.SUPER_ADMIN, Role.MANAGER, Role.SALES_1, Role.SALES_2})
ORDER_READ_ROLES = SALES_DOC_ROLES | {Role.ACCOUNTS_STOCK}   # Accounts / Stock needs orders to raise invoices
FINANCE_READ_ROLES = frozenset({Role.SUPER_ADMIN, Role.MANAGER, Role.ACCOUNTS_STOCK})
FINANCE_WRITE_ROLES = frozenset({Role.SUPER_ADMIN, Role.ACCOUNTS_STOCK})
SETTINGS_WRITE_ROLES = frozenset({Role.SUPER_ADMIN})

QuotationPermission = role_permission(SALES_DOC_ROLES, SALES_DOC_ROLES, "Quotations are handled by sales, managers and super admins.")
OrderPermission = role_permission(
    ORDER_READ_ROLES, SALES_DOC_ROLES, "Sales orders are created by sales, managers and super admins; Accounts / Stock can view them.")
FinancePermission = role_permission(
    FINANCE_READ_ROLES, FINANCE_WRITE_ROLES,
    "Invoices and payments: Manager has read-only access; Super Admin and Accounts / Stock can make changes.",
)
SettingsPermission = role_permission(FINANCE_READ_ROLES, SETTINGS_WRITE_ROLES, "Only a Super Admin can change company settings.")
