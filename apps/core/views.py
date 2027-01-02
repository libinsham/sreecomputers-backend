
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
    """The supplier details printed on invoices.
    Read: Super Admin, Manager, Accounts / Stock.
    Change: Super Admin only.
    """

    permission_classes = [SettingsPermission]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(responses=CompanySettingsSerializer)
    def get(self, request):
        return Response(
            CompanySettingsSerializer(
                CompanySettings.load(),
                context={"request": request},
            ).data
        )

    @extend_schema(
        request=CompanySettingsSerializer,
        responses=CompanySettingsSerializer,
    )
    def patch(self, request):
        current = CompanySettings.load()

        excluded_fields = (
            "state_name",
            "logo_url",
            "upi_qr_code_url",
            "is_ready_for_billing",
            "updated_at",
        )

        fields = [
            field
            for field in CompanySettingsSerializer.Meta.fields
            if hasattr(current, field) and field not in excluded_fields
        ]

        before = {}

        for field in fields:
            value = getattr(current, field)

            # Store file fields as strings, not ImageFieldFile objects.
            if field in ("logo", "upi_qr_code"):
                before[field] = value.name if value else ""
            else:
                before[field] = value

        serializer = CompanySettingsSerializer(
            current,
            data=request.data,
            partial=True,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)
        updated = serializer.save()

        changes = {}

        for field, old_value in before.items():
            value = getattr(updated, field)

            # Convert uploaded file fields to serializable filenames.
            if field in ("logo", "upi_qr_code"):
                new_value = value.name if value else ""
            else:
                new_value = value

            if old_value != new_value:
                changes[field] = {
                    "from": old_value,
                    "to": new_value,
                }

        audit.record(
            audit.SETTINGS_UPDATED,
            actor=request.user,
            target_type="CompanySettings",
            target_id="1",
            request=request,
            changes=changes,
        )

        return Response(
            CompanySettingsSerializer(
                updated,
                context={"request": request},
            ).data
        )


class StatesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=inline_serializer(
            "GstState",
            {
                "code": serializers.CharField(),
                "name": serializers.CharField(),
            },
            many=True,
        )
    )
    def get(self, request):
        return Response(
            [{"code": code, "name": name} for code, name in gst.STATES.items()]
        )
