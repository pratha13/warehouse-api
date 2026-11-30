"""Business rules for load/unload. All mutations are atomic and lock the target location row."""
import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Location, OccupancySnapshot, Pallet, Shuttle, StockEvent

BLOCKING_SHUTTLE_STATES = (Shuttle.Status.FAULT, Shuttle.Status.OFFLINE)
LOCATION_RE = re.compile(r"^[A-E][1-5]$")


class WarehouseError(Exception):
    def __init__(self, message, *, status=400, code="error", errors=None):
        super().__init__(message)
        self.message, self.status, self.code, self.errors = message, status, code, errors


def storage_capacity():
    return Location.objects.filter(is_transfer_point=False).count()


def occupied_count():
    return Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()


def record_today_snapshot():
    OccupancySnapshot.objects.update_or_create(
        date=timezone.localdate(),
        defaults={"occupied": occupied_count(), "capacity": storage_capacity(), "is_sample": False},
    )


def _ensure_shuttle_available():
    shuttle = Shuttle.objects.first()
    if shuttle and shuttle.status in BLOCKING_SHUTTLE_STATES:
        raise WarehouseError(
            f"Shuttle {shuttle.identifier} is {shuttle.get_status_display().lower()}; stock operations are paused.",
            status=503, code="shuttle_unavailable",
        )


def _lock_location(code):
    code = (code or "").strip().upper()
    try:
        return Location.objects.select_for_update().get(code=code)
    except Location.DoesNotExist:
        raise WarehouseError(f"Location {code or '?'} does not exist.", status=404, code="location_not_found",
                             errors={"location": [f"Location {code or '?'} does not exist."]})


@transaction.atomic
def load_pallet(user, *, number, barcode, product_name, quantity, location):
    _ensure_shuttle_available()
    loc = _lock_location(location)
    if loc.is_transfer_point:
        raise WarehouseError("A1 is the transfer point and cannot store a pallet.", status=400, code="invalid_destination",
                             errors={"location": ["A1 is the transfer point; choose a storage location."]})
    if Pallet.objects.filter(location=loc, status=Pallet.Status.IN_STOCK).exists():
        raise WarehouseError(f"Location {loc.code} is already occupied.", status=409, code="location_occupied",
                             errors={"location": [f"{loc.code} is already occupied."]})
    in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
    if in_stock.filter(number=number).exists():
        raise WarehouseError(f"Pallet {number} is already in the warehouse.", status=409, code="duplicate_pallet",
                             errors={"number": ["A pallet with this number is already in stock."]})
    if in_stock.filter(barcode=barcode).exists():
        raise WarehouseError(f"Barcode {barcode} is already on a pallet in the warehouse.", status=409,
                             code="duplicate_barcode", errors={"barcode": ["This barcode is already in stock."]})
    now = timezone.now()
    try:
        with transaction.atomic():
            pallet = Pallet.objects.create(
                number=number, barcode=barcode, product_name=product_name, quantity=quantity,
                location=loc, loaded_at=now, loaded_by=user,
            )
    except IntegrityError:  # lost a race with a concurrent request; DB constraints are the backstop
        raise WarehouseError("Another operation changed this location or pallet at the same time. Refresh and retry.",
                             status=409, code="conflict")
    StockEvent.objects.create(
        action=StockEvent.Action.LOAD, pallet=pallet, pallet_number=number, barcode=barcode,
        product_name=product_name, quantity=quantity, location_code=loc.code,
        performed_by=user, performed_by_username=user.username, created_at=now,
    )
    record_today_snapshot()
    return pallet


@transaction.atomic
def unload_location(user, code):
    _ensure_shuttle_available()
    loc = _lock_location(code)
    if loc.is_transfer_point:
        raise WarehouseError("A1 is the transfer point; there is nothing to unload from it.", status=400,
                             code="invalid_location")
    pallet = Pallet.objects.select_for_update().filter(location=loc, status=Pallet.Status.IN_STOCK).first()
    if pallet is None:
        raise WarehouseError(f"Location {loc.code} is already empty.", status=409, code="location_empty")
    now = timezone.now()
    pallet.status = Pallet.Status.UNLOADED
    pallet.location = None
    pallet.unloaded_at = now
    pallet.save(update_fields=["status", "location", "unloaded_at"])
    StockEvent.objects.create(
        action=StockEvent.Action.UNLOAD, pallet=pallet, pallet_number=pallet.number, barcode=pallet.barcode,
        product_name=pallet.product_name, quantity=pallet.quantity, location_code=loc.code,
        performed_by=user, performed_by_username=user.username, created_at=now,
    )
    record_today_snapshot()
    return pallet, loc.code
