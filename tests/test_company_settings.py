from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts import audit
from apps.accounts.models import AuditLog
from apps.core.models import CompanySettings

from .helpers import client_for, make_users, reset_throttles
from .test_gst_engine import make_gstin

GSTIN_TN = make_gstin("33AAAAA0000A1Z")
GSTIN_MH = make_gstin("27AAAAA0000A1Z")


class CompanySettingsTests(TestCase):
    def setUp(self):
        reset_throttles()
        self.u = make_users()
        self.url = reverse("company-settings")

    def patch(self, user, **data):
        return client_for(self.u[user]).patch(self.url, data, format="json")

    def test_read_access_by_role(self):
        for key, code in {"admin": 200, "manager": 200, "stock": 200, "sales1": 403, "sales2": 403}.items():
            self.assertEqual(client_for(self.u[key]).get(self.url).status_code, code, key)
        self.assertEqual(client_for().get(self.url).status_code, 401)

    def test_only_super_admin_can_change_settings(self):
        for key in ("manager", "stock", "sales1", "sales2"):
            self.assertEqual(self.patch(key, legal_name="Hack").status_code, 403, key)
        self.assertEqual(CompanySettings.load().legal_name, "")
        self.assertEqual(self.patch("admin", legal_name="Sree Computers").status_code, 200)

    def test_a_fresh_install_is_not_ready_for_billing(self):
        d = client_for(self.u["admin"]).get(self.url).data
        self.assertFalse(d["is_ready_for_billing"])
        self.assertEqual(d["state_code"], "")

    def test_gstin_sets_the_state_and_makes_the_company_ready(self):
        r = self.patch("admin", legal_name="Sree Computers", gstin=GSTIN_TN.lower())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["gstin"], r.data["state_code"], r.data["state_name"]), (GSTIN_TN, "33", "Tamil Nadu"))
        self.assertTrue(r.data["is_ready_for_billing"])

    def test_state_must_agree_with_the_gstin(self):
        r = self.patch("admin", legal_name="X", gstin=GSTIN_TN, state_code="27")
        self.assertEqual(r.status_code, 400)
        self.assertIn("state_code", r.data)

    def test_invalid_gstin_and_state_are_rejected(self):
        self.assertEqual(self.patch("admin", gstin="NOTAGSTIN").status_code, 400)
        self.assertEqual(self.patch("admin", gstin=GSTIN_TN[:-1] + ("A" if GSTIN_TN[-1] != "A" else "B")).status_code, 400)
        self.assertEqual(self.patch("admin", state_code="55").status_code, 400)

    def test_an_unregistered_business_needs_only_a_name_and_state(self):
        r = self.patch("admin", legal_name="Sree Computers", gst_registered=False, state_code="33")
        self.assertTrue(r.data["is_ready_for_billing"])
        r = self.patch("admin", gst_registered=True)
        self.assertFalse(r.data["is_ready_for_billing"])  # registered but no GSTIN yet

    def test_changes_are_audited_with_old_and_new_values(self):
        self.patch("admin", legal_name="Sree Computers")
        self.patch("admin", legal_name="Sree Computers Pvt Ltd", payment_terms_days=15)
        log = AuditLog.objects.filter(action=audit.SETTINGS_UPDATED).order_by("-id").first()
        self.assertEqual(log.changes["legal_name"], {"from": "Sree Computers", "to": "Sree Computers Pvt Ltd"})
        self.assertEqual(log.changes["payment_terms_days"], {"from": 0, "to": 15})
        self.assertEqual(log.actor, self.u["admin"])

    def test_there_is_only_ever_one_settings_row(self):
        CompanySettings.load(); CompanySettings.load()
        s = CompanySettings(legal_name="Another")
        s.save()
        self.assertEqual(CompanySettings.objects.count(), 1)
        self.assertEqual(CompanySettings.objects.get().pk, 1)

    @override_settings(GSTIN_CHECKSUM_ENFORCED=False)
    def test_checksum_rule_can_be_switched_off_without_a_code_change(self):
        wrong = GSTIN_TN[:-1] + ("A" if GSTIN_TN[-1] != "A" else "B")
        self.assertEqual(self.patch("admin", gstin=wrong).status_code, 200)
        self.assertEqual(self.patch("admin", gstin="NOTAGSTIN").status_code, 400)  # format is still checked

    def test_states_list(self):
        rows = client_for(self.u["sales1"]).get(reverse("gst-states")).data
        self.assertIn({"code": "33", "name": "Tamil Nadu"}, rows)
        self.assertEqual(client_for().get(reverse("gst-states")).status_code, 401)
