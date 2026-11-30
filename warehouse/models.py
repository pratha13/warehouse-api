from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class Location(models.Model):
    """One cell of the 5x5 grid. A1 is the transfer point; the other 24 are storage."""

    code = models.CharField(max_length=3, unique=True)  # e.g. "B2"
    column = models.CharField(max_length=1)  # A-E
    row = models.PositiveSmallIntegerField()  # 1-5
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]

    def __str__(self):
        return self.code


class Pallet(models.Model):
    class Status(models.TextChoices):
        IN_STOCK = "in_stock", "In stock"
        UNLOADED = "unloaded", "Unloaded"

    number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(1_000_000)])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IN_STOCK)
    # A storage location holds one pallet: enforced by OneToOne (NULL once unloaded).
    location = models.OneToOneField(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="pallet")
    loaded_at = models.DateTimeField()
    unloaded_at = models.DateTimeField(null=True, blank=True)
    loaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            # Number / barcode are unique among pallets currently in stock; they may be reused after unload.
            models.UniqueConstraint(fields=["number"], condition=Q(status="in_stock"), name="uniq_instock_number"),
            models.UniqueConstraint(fields=["barcode"], condition=Q(status="in_stock"), name="uniq_instock_barcode"),
            models.CheckConstraint(
                condition=(Q(status="in_stock", location__isnull=False) | Q(status="unloaded", location__isnull=True)),
                name="pallet_location_matches_status",
            ),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="pallet_quantity_positive"),
        ]
        indexes = [models.Index(fields=["status"])]


class StockEvent(models.Model):
    """Append-only audit log. Fields are snapshots so history survives user/pallet changes."""

    class Action(models.TextChoices):
        LOAD = "load", "Load"
        UNLOAD = "unload", "Unload"

    action = models.CharField(max_length=8, choices=Action.choices)
    pallet = models.ForeignKey(Pallet, null=True, on_delete=models.SET_NULL, related_name="events")
    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    location_code = models.CharField(max_length=3)
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    performed_by_username = models.CharField(max_length=150)
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at", "-id"]


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        MOVING = "moving", "Moving"
        CHARGING = "charging", "Charging"
        FAULT = "fault", "Fault"
        OFFLINE = "offline", "Offline"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(battery_percent__lte=100), name="shuttle_battery_0_100")]


class OccupancySnapshot(models.Model):
    """End-of-day occupancy for one local date. Today's row is rewritten after every load/unload,
    so a day's value is the state at the last operation of that day (= closing state)."""

    date = models.DateField(unique=True)
    occupied = models.PositiveSmallIntegerField()
    capacity = models.PositiveSmallIntegerField()
    is_sample = models.BooleanField(default=False)

    class Meta:
        ordering = ["date"]
