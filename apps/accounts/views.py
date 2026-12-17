from django.contrib.auth import authenticate
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.permissions import IsSuperAdmin, role_permission

from . import audit
from .models import Role, User
from .serializers import LoginSerializer, LogoutSerializer, UserManageSerializer, UserSerializer

TRACKED_USER_FIELDS = ["username", "email", "first_name", "last_name", "phone", "role", "is_active"]


class LoginView(APIView):
    """Returns a JWT pair. Failure is returned as a normal 401 response (not raised) so the audit entry is kept."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    serializer_class = LoginSerializer

    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        username = ser.validated_data["username"]
        user = authenticate(request, username=username, password=ser.validated_data["password"])
        if user is None or not user.is_active:
            audit.record(audit.LOGIN_FAILED, request=request, actor_username=username[:150])
            return Response({"detail": "Invalid username or password."}, status=status.HTTP_401_UNAUTHORIZED)
        refresh = RefreshToken.for_user(user)
        audit.record(audit.LOGIN_SUCCESS, actor=user, target=user, request=request)
        return Response({"access": str(refresh.access_token), "refresh": str(refresh), "user": UserSerializer(user).data})


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = LogoutSerializer

    def post(self, request):
        ser = LogoutSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            token = RefreshToken(ser.validated_data["refresh"])
            if str(token.get("user_id")) != str(request.user.pk):
                return Response({"detail": "Token does not belong to this user."}, status=status.HTTP_400_BAD_REQUEST)
            token.blacklist()
        except TokenError:
            return Response({"detail": "Invalid or expired refresh token."}, status=status.HTTP_400_BAD_REQUEST)
        audit.record(audit.LOGOUT, actor=request.user, target=request.user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserSerializer

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Super Admin only. Users are deactivated, never deleted."""

    queryset = User.objects.all().order_by("username")
    serializer_class = UserManageSerializer
    permission_classes = [IsSuperAdmin]
    filterset_fields = ["role", "is_active"]

    @staticmethod
    def _snapshot(user):
        return {f: getattr(user, f) for f in TRACKED_USER_FIELDS}

    def perform_create(self, serializer):
        user = serializer.save()
        audit.record(audit.USER_CREATED, actor=self.request.user, target=user, request=self.request,
                     changes={"role": user.role, "username": user.username})

    def perform_update(self, serializer):
        before = self._snapshot(serializer.instance)
        password_changed = "password" in serializer.validated_data
        user = serializer.save()
        after = self._snapshot(user)
        diff = {f: {"from": before[f], "to": after[f]} for f in before if before[f] != after[f]}
        if password_changed:
            diff["password"] = "changed"
        audit.record(audit.USER_UPDATED, actor=self.request.user, target=user, request=self.request, changes=diff)

    def _set_active(self, request, active):
        user = self.get_object()
        if not active:
            ser = UserManageSerializer(user, data={"is_active": False}, partial=True, context={"request": request})
            ser.is_valid(raise_exception=True)
        user.is_active = active
        user.save(update_fields=["is_active"])
        audit.record(audit.USER_ACTIVATED if active else audit.USER_DEACTIVATED,
                     actor=request.user, target=user, request=request)
        return Response(UserManageSerializer(user).data)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        return self._set_active(request, False)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return self._set_active(request, True)


class DirectoryUsersView(APIView):
    """Minimal staff list for assignment / sharing dropdowns (id, name, role only). Super Admin and Manager."""

    permission_classes = [role_permission({Role.SUPER_ADMIN, Role.MANAGER}, set(), "Only a Manager or Super Admin can list staff.")]

    @extend_schema(
        parameters=[OpenApiParameter("role", str, description="Comma-separated roles to include")],
        responses=inline_serializer("DirectoryUser", {"id": serializers.IntegerField(), "name": serializers.CharField(),
                                                       "username": serializers.CharField(), "role": serializers.CharField()}, many=True),
    )
    def get(self, request):
        users = User.objects.filter(is_active=True).order_by("first_name", "username")
        role = request.query_params.get("role")
        if role:
            users = users.filter(role__in=role.split(","))
        return Response([{"id": u.pk, "name": u.get_full_name() or u.username, "username": u.username, "role": u.role} for u in users])
