from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import Role, User
from .permissions import IsAdmin
from .serializers import UserCreateSerializer, UserSerializer, UserUpdateSerializer


class LoginView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        username = request.data.get("username") if isinstance(request.data, dict) else None
        password = request.data.get("password") if isinstance(request.data, dict) else None
        if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
            return Response({"detail": "Enter a username and password.", "code": "validation_error"}, status=400)
        # Case-insensitive username match; authenticate() rejects inactive users.
        match = User.objects.filter(username__iexact=username.strip()).first()
        user = authenticate(request, username=match.username, password=password) if match else None
        if user is None:
            return Response({"detail": "Incorrect username or password, or the account has been removed.",
                             "code": "invalid_credentials"}, status=401)
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": UserSerializer(user).data})


class LogoutView(APIView):
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserListCreateView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        return Response(UserSerializer(User.objects.order_by("username"), many=True).data)

    def post(self, request):
        ser = UserCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        user = User.objects.create_user(username=d["username"], password=d["password"], role=d["role"])
        return Response(UserSerializer(user).data, status=201)


class UserDetailView(APIView):
    """PATCH: change role / reset password / restore access. DELETE: remove access (deactivate).

    Rules: admin accounts are provisioned by `seed_demo`/createadmin only, so other admins are
    immutable here; an admin may only reset their *own* password.
    """

    permission_classes = [IsAdmin]

    def _target(self, request, pk):
        try:
            target = User.objects.select_for_update().get(pk=pk)
        except User.DoesNotExist:
            from rest_framework.exceptions import NotFound
            raise NotFound("User not found.")
        if target.role == Role.ADMIN and target.pk != request.user.pk:
            raise PermissionDenied("Admin accounts cannot be changed by other admins.")
        return target

    @transaction.atomic
    def patch(self, request, pk):
        target = self._target(request, pk)
        ser = UserUpdateSerializer(data=request.data, context={"target": target})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if target.pk == request.user.pk and set(d) - {"password"}:
            raise PermissionDenied("You can only reset your own password, not your role or access.")
        if "role" in d:
            target.role = d["role"]
        if "is_active" in d:
            target.is_active = d["is_active"]
        if "password" in d:
            target.set_password(d["password"])
        target.save()
        if "password" in d or not target.is_active:
            Token.objects.filter(user=target).delete()  # force re-login / revoke sessions
        return Response(UserSerializer(target).data)

    @transaction.atomic
    def delete(self, request, pk):
        target = self._target(request, pk)
        if target.pk == request.user.pk:
            raise PermissionDenied("You cannot remove your own access.")
        target.is_active = False
        target.save(update_fields=["is_active"])
        Token.objects.filter(user=target).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
