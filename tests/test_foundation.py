from django.db import connection
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User


class FoundationTests(TestCase):
    def test_database_is_postgresql(self):
        self.assertEqual(connection.vendor, "postgresql")

    def test_health_endpoint(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_custom_user_model_in_use(self):
        from django.contrib.auth import get_user_model

        self.assertIs(get_user_model(), User)

    def test_user_defaults_and_unique_email(self):
        u = User.objects.create_user("asha", "asha@example.com", "S3cure-pass-123")
        self.assertEqual(u.role, Role.SALES_1)
        with self.assertRaises(Exception):
            User.objects.create_user("asha2", "asha@example.com", "S3cure-pass-123")

    def test_swagger_schema_generates(self):
        self.assertEqual(self.client.get(reverse("schema")).status_code, 200)
