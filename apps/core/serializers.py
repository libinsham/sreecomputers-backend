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

    class Meta:
        model = CompanySettings
        fields = ["legal_name", "trade_name", "gst_registered", "gstin", "state_code", "state_name", "address", "phone",
                  "email", "payment_terms_days", "invoice_terms", "bank_details", "is_ready_for_billing", "updated_at"]
        read_only_fields = ["updated_at"]

    def get_state_name(self, obj) -> str:
        return gst.STATES.get(obj.state_code, "")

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
