from django.test import TestCase
from django.urls import reverse

from apps.accounts import audit
from apps.accounts.models import AuditLog, Role, User

from .helpers import PASSWORD, client_for, make_users, reset_throttles

NEW_USER = {
    "username": "newbie", "email": "newbie@example.com", "role": "sales_2",
    "password": "An0ther-Strong-Pass!", "first_name": "New", "last_name": "Hire",
}


class UserManagementTests(TestCase):
    def setUp(self):
        reset_throttles()
        self.users = make_users()

    def test_only_super_admin_can_list_users(self):
        expected = {"admin": 200, "manager": 403, "sales1": 403, "sales2": 403, "stock": 403}
        for key, code in expected.items():
            r = client_for(self.users[key]).get(reverse("user-list"))
            self.assertEqual(r.status_code, code, key)

    def test_only_super_admin_can_create_users(self):
        for key in ("manager", "sales1", "sales2", "stock"):
            r = client_for(self.users[key]).post(reverse("user-list"), NEW_USER, format="json")
            self.assertEqual(r.status_code, 403, key)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_super_admin_creates_user_with_hashed_password_and_audit(self):
        r = client_for(self.users["admin"]).post(reverse("user-list"), NEW_USER, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertNotIn("password", r.data)
        u = User.objects.get(username="newbie")
        self.assertNotEqual(u.password, NEW_USER["password"])
        self.assertTrue(u.check_password(NEW_USER["password"]))
        self.assertEqual(u.role, Role.SALES_2)
        log = AuditLog.objects.get(action=audit.USER_CREATED)
        self.assertEqual(log.actor, self.users["admin"])
        self.assertNotIn("password", str(log.changes))

    def test_weak_password_and_duplicate_email_rejected(self):
        c = client_for(self.users["admin"])
        self.assertEqual(c.post(reverse("user-list"), {**NEW_USER, "password": "12345"}, format="json").status_code, 400)
        dup = {**NEW_USER, "email": "sales1@example.com"}
        self.assertEqual(c.post(reverse("user-list"), dup, format="json").status_code, 400)

    def test_password_required_on_create(self):
        data = {k: v for k, v in NEW_USER.items() if k != "password"}
        self.assertEqual(client_for(self.users["admin"]).post(reverse("user-list"), data, format="json").status_code, 400)

    def test_role_change_is_audited_with_before_and_after(self):
        url = reverse("user-detail", args=[self.users["sales1"].pk])
        r = client_for(self.users["admin"]).patch(url, {"role": "manager"}, format="json")
        self.assertEqual(r.status_code, 200)
        log = AuditLog.objects.get(action=audit.USER_UPDATED)
        self.assertEqual(log.changes["role"], {"from": "sales_1", "to": "manager"})

    def test_non_admins_cannot_edit_users(self):
        url = reverse("user-detail", args=[self.users["sales2"].pk])
        for key in ("manager", "sales1", "sales2", "stock"):
            r = client_for(self.users[key]).patch(url, {"role": "super_admin"}, format="json")
            self.assertEqual(r.status_code, 403, key)
        self.users["sales2"].refresh_from_db()
        self.assertEqual(self.users["sales2"].role, Role.SALES_2)

    def test_deactivate_and_activate(self):
        c = client_for(self.users["admin"])
        pk = self.users["sales1"].pk
        self.assertEqual(c.post(reverse("user-deactivate", args=[pk])).status_code, 200)
        self.users["sales1"].refresh_from_db()
        self.assertFalse(self.users["sales1"].is_active)
        self.assertTrue(AuditLog.objects.filter(action=audit.USER_DEACTIVATED).exists())
        self.assertEqual(c.post(reverse("user-activate", args=[pk])).status_code, 200)
        self.users["sales1"].refresh_from_db()
        self.assertTrue(self.users["sales1"].is_active)

    def test_non_admins_cannot_deactivate(self):
        pk = self.users["sales2"].pk
        for key in ("manager", "sales1", "stock"):
            self.assertEqual(client_for(self.users[key]).post(reverse("user-deactivate", args=[pk])).status_code, 403, key)

    def test_users_cannot_be_deleted(self):
        url = reverse("user-detail", args=[self.users["sales1"].pk])
        self.assertEqual(client_for(self.users["admin"]).delete(url).status_code, 405)
        self.assertTrue(User.objects.filter(pk=self.users["sales1"].pk).exists())

    def test_admin_cannot_deactivate_or_demote_self(self):
        c = client_for(self.users["admin"])
        pk = self.users["admin"].pk
        self.assertEqual(c.post(reverse("user-deactivate", args=[pk])).status_code, 400)
        self.assertEqual(c.patch(reverse("user-detail", args=[pk]), {"role": "manager"}, format="json").status_code, 400)

    def test_super_admin_can_remove_another_admin_but_never_the_last_one(self):
        second = User.objects.create_user("admin2", "admin2@example.com", PASSWORD, role=Role.SUPER_ADMIN)
        self.assertEqual(client_for(second).post(reverse("user-deactivate", args=[self.users["admin"].pk])).status_code, 200)
        self.assertEqual(User.objects.filter(role=Role.SUPER_ADMIN, is_active=True).count(), 1)
        c = client_for(second)
        self.assertEqual(c.post(reverse("user-deactivate", args=[second.pk])).status_code, 400)
        self.assertEqual(c.patch(reverse("user-detail", args=[second.pk]), {"role": "manager"}, format="json").status_code, 400)
        second.refresh_from_db()
        self.assertTrue(second.is_active)
        self.assertEqual(second.role, Role.SUPER_ADMIN)

    def test_deactivated_user_loses_access_immediately(self):
        from rest_framework.test import APIClient

        c = APIClient()
        token = c.post(reverse("auth-login"), {"username": "sales1", "password": PASSWORD}, format="json").data
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token['access']}")
        self.assertEqual(c.get(reverse("auth-me")).status_code, 200)
        client_for(self.users["admin"]).post(reverse("user-deactivate", args=[self.users["sales1"].pk]))
        self.assertEqual(c.get(reverse("auth-me")).status_code, 401)
        r = APIClient().post(reverse("auth-refresh"), {"refresh": token["refresh"]}, format="json")
        self.assertEqual(r.status_code, 401)
