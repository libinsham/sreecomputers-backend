from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import audit
from apps.accounts.models import AuditLog

from .helpers import PASSWORD, make_users, reset_throttles

PROTECTED = ["user-list"]


class AuthTests(TestCase):
    def setUp(self):
        reset_throttles()
        self.users = make_users()
        self.client = APIClient()

    def login(self, username="sales1", password=PASSWORD):
        return self.client.post(reverse("auth-login"), {"username": username, "password": password}, format="json")

    def test_login_success_returns_tokens_and_user(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)
        self.assertIn("refresh", r.data)
        self.assertEqual(r.data["user"]["role"], "sales_1")
        self.assertNotIn("password", r.data["user"])
        self.assertTrue(AuditLog.objects.filter(action=audit.LOGIN_SUCCESS, actor=self.users["sales1"]).exists())

    def test_login_wrong_password_is_401_and_audited(self):
        r = self.login(password="wrong-password")
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("access", r.data)
        self.assertTrue(AuditLog.objects.filter(action=audit.LOGIN_FAILED, actor_username="sales1").exists())

    def test_inactive_user_cannot_login(self):
        u = self.users["sales2"]
        u.is_active = False
        u.save()
        self.assertEqual(self.login("sales2").status_code, 401)

    def test_me_requires_authentication(self):
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, 401)

    def test_me_returns_current_user_for_every_role(self):
        for key, user in self.users.items():
            r = self.login(user.username)
            c = APIClient()
            c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
            me = c.get(reverse("auth-me"))
            self.assertEqual(me.status_code, 200, key)
            self.assertEqual(me.data["username"], user.username)
            self.assertEqual(me.data["role"], user.role)

    def test_me_is_read_only_no_self_escalation(self):
        c = APIClient()
        c.force_authenticate(self.users["sales1"])
        self.assertEqual(c.patch(reverse("auth-me"), {"role": "super_admin"}, format="json").status_code, 405)

    def test_refresh_rotates_and_old_refresh_is_rejected(self):
        refresh = self.login().data["refresh"]
        r1 = self.client.post(reverse("auth-refresh"), {"refresh": refresh}, format="json")
        self.assertEqual(r1.status_code, 200)
        self.assertIn("access", r1.data)
        r2 = self.client.post(reverse("auth-refresh"), {"refresh": refresh}, format="json")
        self.assertEqual(r2.status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        data = self.login().data
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
        self.assertEqual(c.post(reverse("auth-logout"), {"refresh": data["refresh"]}, format="json").status_code, 204)
        self.assertEqual(
            self.client.post(reverse("auth-refresh"), {"refresh": data["refresh"]}, format="json").status_code, 401
        )
        self.assertTrue(AuditLog.objects.filter(action=audit.LOGOUT).exists())

    def test_logout_rejects_another_users_token(self):
        other = self.login("sales2").data["refresh"]
        c = APIClient()
        c.force_authenticate(self.users["sales1"])
        self.assertEqual(c.post(reverse("auth-logout"), {"refresh": other}, format="json").status_code, 400)

    def test_login_is_rate_limited(self):
        codes = [self.login(password="bad").status_code for _ in range(12)]
        self.assertIn(429, codes)

    def test_protected_endpoints_reject_anonymous(self):
        for name in PROTECTED:
            self.assertEqual(self.client.get(reverse(name)).status_code, 401, name)

    def test_audit_log_is_immutable(self):
        entry = audit.record(audit.LOGOUT, actor=self.users["admin"])
        with self.assertRaises(PermissionError):
            entry.delete()
        entry.action = "tampered"
        with self.assertRaises(PermissionError):
            entry.save()
