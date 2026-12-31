from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import audit
from apps.core.permissions import SettingsPermission

from . import gst
from .models import CompanySettings
from .serializers import CompanySettingsSerializer


class CompanySettingsView(APIView):
    """The supplier details printed on invoices. Read: Super Admin, Manager, Accounts / Stock. Change: Super Admin only."""

    permission_classes = [SettingsPermission]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(responses=CompanySettingsSerializer)
    def get(self, request):
        return Response(CompanySettingsSerializer(CompanySettings.load(), context={"request": request}).data)

    @extend_schema(request=CompanySettingsSerializer, responses=CompanySettingsSerializer)
    def patch(self, request):
        current = CompanySettings.load()
        fields = [f for f in CompanySettingsSerializer.Meta.fields if hasattr(current, f)
                  and f not in ("state_name", "logo_url", "is_ready_for_billing", "updated_at")]
        before = {}
        for field in fields:
            value = getattr(current, field)
            before[field] = (getattr(value, "name", "") or "") if field == "logo" else value
        ser = CompanySettingsSerializer(
            current,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        ser.is_valid(raise_exception=True)
        updated = ser.save()
        changes = {}
        for field, old_value in before.items():
            value = getattr(updated, field)
            new_value = (getattr(value, "name", "") or "") if field == "logo" else value
            if old_value != new_value:
                changes[field] = {"from": old_value, "to": new_value}
        audit.record(audit.SETTINGS_UPDATED, actor=request.user, target_type="CompanySettings", target_id="1",
                     request=request, changes=changes)
        return Response(CompanySettingsSerializer(updated, context={"request": request}).data)


class StatesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer("GstState", {"code": serializers.CharField(), "name": serializers.CharField()}, many=True))
    def get(self, request):
        return Response([{"code": c, "name": n} for c, n in gst.STATES.items()])
