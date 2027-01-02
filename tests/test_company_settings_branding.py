from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from apps.core.models import CompanySettings

from .helpers import client_for, make_users


class CompanyLogoAndUpiSettingsTests(TestCase):
    def setUp(self):
        self.users = make_users()
        self.client = client_for(self.users["admin"])
        self.url = "/api/v1/company-settings/"

    def _png_upload(self):
        buffer = BytesIO()
        Image.new("RGB", (180, 80), "white").save(buffer, format="PNG")
        return SimpleUploadedFile(
            "sree-logo.png", buffer.getvalue(), content_type="image/png"
        )

    def test_logo_and_upi_details_can_be_saved_as_multipart(self):
        response = self.client.patch(
            self.url,
            {
                "logo": self._png_upload(),
                "upi_id": "sreecomputers@okaxis",
                "upi_payee_name": "Sree Computers",
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.data)
        settings = CompanySettings.load()
        self.assertTrue(settings.logo.name.startswith("company/logos/"))
        self.assertEqual(settings.upi_id, "sreecomputers@okaxis")
        self.assertEqual(response.data["upi_payee_name"], "Sree Computers")
        self.assertTrue(response.data["logo_url"])

    def test_upi_qr_image_can_be_uploaded_and_removed(self):
        response = self.client.patch(
            self.url,
            {"upi_qr_code": self._png_upload()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 200, response.data)
        settings = CompanySettings.load()
        self.assertTrue(settings.upi_qr_code.name.startswith("company/upi/"))
        self.assertTrue(response.data["upi_qr_code_url"])

        response = self.client.patch(
            self.url, {"upi_qr_code": None}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        settings.refresh_from_db()
        self.assertFalse(settings.upi_qr_code)
        self.assertEqual(response.data["upi_qr_code_url"], "")

    def test_invalid_upi_id_is_rejected(self):
        response = self.client.patch(
            self.url, {"upi_id": "not-a-vpa"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("upi_id", response.data)
