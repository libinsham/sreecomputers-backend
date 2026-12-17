from rest_framework import serializers
from apps.core.serializers import reconcile_gstin_and_state, validate_gstin_field, validate_state_field
from .models import Company, Customer, FollowUp, Lead, LeadSource
from .selectors import visible_companies, visible_customers


class LeadSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeadSource
        fields = "__all__"
        read_only_fields = ["id"]


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]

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


class CustomerSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)

    class Meta:
        model = Customer
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at", "updated_at", "company_name"]

    def validate_gstin(self, value):
        return validate_gstin_field(value)

    def validate_state_code(self, value):
        return validate_state_field(value)

    def validate_company(self, value):
        request = self.context.get("request")
        if value and request and not visible_companies(request.user).filter(pk=value.pk).exists():
            raise serializers.ValidationError("You cannot link a company you are not allowed to access.")
        return value

    def validate(self, attrs):
        current = self.instance
        gstin = attrs.get("gstin", current.gstin if current else "")
        state = attrs.get("state_code", current.state_code if current else "")
        attrs["state_code"] = reconcile_gstin_and_state(gstin, state)
        return attrs


class LeadSerializer(serializers.ModelSerializer):
    source_name = serializers.CharField(source="source.name", read_only=True)
    assigned_name = serializers.CharField(source="assigned_to.get_full_name", read_only=True)

    class Meta:
        model = Lead
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at", "updated_at", "converted_at", "converted_by"]

    def validate_customer(self, value):
        request = self.context.get("request")
        if value and request and not visible_customers(request.user).filter(pk=value.pk).exists():
            raise serializers.ValidationError("You cannot link a customer you are not allowed to access.")
        return value

    def validate_company(self, value):
        request = self.context.get("request")
        if value and request and not visible_companies(request.user).filter(pk=value.pk).exists():
            raise serializers.ValidationError("You cannot link a company you are not allowed to access.")
        return value


class FollowUpSerializer(serializers.ModelSerializer):
    class Meta:
        model = FollowUp
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at"]
