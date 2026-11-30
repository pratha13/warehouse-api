import re

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Role, User

USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,40}$")
ASSIGNABLE_ROLES = (Role.AUDITOR, Role.TECHNICIAN)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "date_joined", "last_login"]
        read_only_fields = fields


class PasswordField(serializers.CharField):
    def __init__(self, **kw):
        super().__init__(write_only=True, trim_whitespace=False, max_length=128, **kw)

    def run_validation(self, data=serializers.empty):
        value = super().run_validation(data)
        if value is not serializers.empty and any(c.isspace() for c in value):
            raise serializers.ValidationError("Password must not contain whitespace.")
        return value


class UserCreateSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = PasswordField()
    role = serializers.ChoiceField(choices=[r.value for r in ASSIGNABLE_ROLES])

    def validate_username(self, value):
        value = value.strip()
        if not USERNAME_RE.match(value):
            raise serializers.ValidationError("Use 3-40 letters, digits, dot, dash or underscore.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("That username is already taken.")
        return value

    def validate(self, attrs):
        try:
            validate_password(attrs["password"], user=User(username=attrs["username"]))
        except Exception as exc:  # DjangoValidationError
            raise serializers.ValidationError({"password": list(getattr(exc, "messages", [str(exc)]))})
        return attrs


class UserUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=[r.value for r in ASSIGNABLE_ROLES], required=False)
    is_active = serializers.BooleanField(required=False)
    password = PasswordField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide role, is_active or password.")
        if "password" in attrs:
            try:
                validate_password(attrs["password"], user=self.context["target"])
            except Exception as exc:
                raise serializers.ValidationError({"password": list(getattr(exc, "messages", [str(exc)]))})
        return attrs
