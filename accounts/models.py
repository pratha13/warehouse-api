from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    AUDITOR = "auditor", "Auditor"
    TECHNICIAN = "technician", "Technician"


class User(AbstractUser):
    """Django user with a single role. Access removal = is_active False (audit trail is kept)."""

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.AUDITOR)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("username"), name="uniq_username_ci"),
        ]
