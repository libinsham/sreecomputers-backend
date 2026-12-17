from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Role, User


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class UserSerializer(serializers.ModelSerializer):
    """Read-only representation, also used for /auth/me/."""

    role_display = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone", "role", "role_display", "is_active"]
        read_only_fields = fields


class UserManageSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone", "role", "is_active", "password"]
        read_only_fields = ["id"]

    def validate_password(self, value):
        validate_password(value, user=self.instance)
        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "This field is required."})
        if self.instance is not None and self.instance.role == Role.SUPER_ADMIN:
            demoting = "role" in attrs and attrs["role"] != Role.SUPER_ADMIN
            deactivating = attrs.get("is_active") is False
            if demoting or deactivating:
                others = (
                    User.objects.filter(role=Role.SUPER_ADMIN, is_active=True).exclude(pk=self.instance.pk).exists()
                )
                if not others:
                    raise serializers.ValidationError("At least one active Super Admin must remain.")
        request = self.context.get("request")
        if self.instance is not None and request and self.instance.pk == request.user.pk:
            if attrs.get("is_active") is False:
                raise serializers.ValidationError("You cannot deactivate your own account.")
            if "role" in attrs and attrs["role"] != self.instance.role:
                raise serializers.ValidationError("You cannot change your own role.")
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance
