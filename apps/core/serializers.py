from django.conf import settings
from rest_framework import serializers

from . import gst
from .models import CompanySettings


def validate_gstin_field(value):
    try:
        return gst.validate_gstin(value, enforce_checksum=settings.GSTIN_CHECKSUM_ENFORCED)
    except gst.GstError as exc:
        raise serializers.ValidationError(str(exc))


def validate_state_field(value):
    if value and value not in gst.STATES:
        raise serializers.ValidationError("Not a valid GST state code. See /api/v1/gst/states/.")
    return value


def reconcile_gstin_and_state(gstin, state_code):
    """A GSTIN fixes the state: fill it in if blank, reject a contradiction."""
    if gstin:
        derived = gst.state_from_gstin(gstin)
        if state_code and state_code != derived:
            raise serializers.ValidationError({"state_code": f"GSTIN {gstin} belongs to state {derived}, not {state_code}."})
        return derived
    return state_code


class CompanySettingsSerializer(serializers.ModelSerializer):
    state_name = serializers.SerializerMethodField()
    is_ready_for_billing = serializers.BooleanField(read_only=True)
    logo = serializers.ImageField(required=False, allow_null=True)
    logo_url = serializers.SerializerMethodField()
    upi_qr_code = serializers.ImageField(required=False, allow_null=True)
    upi_qr_code_url = serializers.SerializerMethodField()

    class Meta:
        model = CompanySettings
        fields = ["legal_name", "trade_name", "gst_registered", "gstin", "state_code", "state_name", "address", "phone",
                  "email", "payment_terms_days", "invoice_terms", "bank_details", "logo", "logo_url",
                  "upi_id", "upi_payee_name", "upi_qr_code", "upi_qr_code_url",
                  "is_ready_for_billing", "updated_at"]
        read_only_fields = ["updated_at"]

    def get_state_name(self, obj) -> str:
        return gst.STATES.get(obj.state_code, "")

    def get_logo_url(self, obj) -> str:
        if not obj.logo:
            return ""
        try:
            url = obj.logo.url
        except (ValueError, OSError):
            return ""
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def validate_logo(self, value):
        if value is None:
            return value
        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Company logo must be 5 MB or smaller.")
        image_format = getattr(getattr(value, "image", None), "format", "")
        if image_format not in {"PNG", "JPEG", "WEBP"}:
            raise serializers.ValidationError("Upload a PNG, JPG or WEBP logo image.")
        return value

    def get_upi_qr_code_url(self, obj) -> str:
        if not obj.upi_qr_code:
            return ""
        try:
            url = obj.upi_qr_code.url
        except (ValueError, OSError):
            return ""
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def validate_upi_qr_code(self, value):
        if value is None:
            return value
        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("UPI QR code image must be 5 MB or smaller.")
        image_format = getattr(getattr(value, "image", None), "format", "")
        if image_format not in {"PNG", "JPEG", "WEBP"}:
            raise serializers.ValidationError("Upload a PNG, JPG or WEBP QR code image.")
        return value

    def validate_upi_id(self, value):
        value = (value or "").strip()
        if not value:
            return ""
        # Standard UPI VPA shape, e.g. accounts@okaxis or 9876543210@ybl.
        import re
        if not re.fullmatch(r"[A-Za-z0-9._-]{2,100}@[A-Za-z0-9.-]{2,50}", value):
            raise serializers.ValidationError("Enter a valid UPI ID, for example name@bank.")
        return value

    def validate_gstin(self, value):
        return validate_gstin_field(value)

    def validate_state_code(self, value):
        return validate_state_field(value)

    def validate(self, attrs):
        current = self.instance
        gstin = attrs.get("gstin", current.gstin if current else "")
        state = attrs.get("state_code", current.state_code if current else "")
        attrs["state_code"] = reconcile_gstin_and_state(gstin, state)
        return attrs
