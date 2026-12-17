from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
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

    @extend_schema(responses=CompanySettingsSerializer)
    def get(self, request):
        return Response(CompanySettingsSerializer(CompanySettings.load()).data)

    @extend_schema(request=CompanySettingsSerializer, responses=CompanySettingsSerializer)
    def patch(self, request):
        current = CompanySettings.load()
        before = {f: getattr(current, f) for f in CompanySettingsSerializer.Meta.fields if hasattr(current, f) and f not in
                  ("state_name", "is_ready_for_billing", "updated_at")}
        ser = CompanySettingsSerializer(current, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        updated = ser.save()
        changes = {f: {"from": v, "to": getattr(updated, f)} for f, v in before.items() if v != getattr(updated, f)}
        audit.record(audit.SETTINGS_UPDATED, actor=request.user, target_type="CompanySettings", target_id="1",
                     request=request, changes=changes)
        return Response(CompanySettingsSerializer(updated).data)


class StatesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer("GstState", {"code": serializers.CharField(), "name": serializers.CharField()}, many=True))
    def get(self, request):
        return Response([{"code": c, "name": n} for c, n in gst.STATES.items()])
