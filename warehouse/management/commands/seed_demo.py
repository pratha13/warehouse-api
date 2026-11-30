"""Idempotent demo data: users (from EVAL_* env), grid, shuttle, sample pallets, 6 days of sample history.

Re-running never duplicates rows or touches non-demo data. Sample pallets/events are only created on a
warehouse that has never held a pallet. `--reset-warehouse` is the only destructive option (see below).
"""
import os
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

from accounts.models import Role, User
from warehouse.models import Location, OccupancySnapshot, Pallet, Shuttle, StockEvent

DEMO_ACCOUNTS = [
    ("ADMIN", "demo_admin", Role.ADMIN),
    ("AUDITOR", "demo_auditor", Role.AUDITOR),
    ("TECHNICIAN", "demo_technician", Role.TECHNICIAN),
]

# location, number, barcode, product, qty, hours ago loaded
SAMPLE_PALLETS = [
    ("B1", "PLT-1001", "4006381333931", "Cordless drill 18V", 24, 130),
    ("C1", "PLT-1002", "4006381333948", "Safety gloves (pairs)", 400, 120),
    ("E1", "PLT-1003", "5012345678900", "LED panel 600x600", 60, 100),
    ("A2", "PLT-1004", "5012345678917", "Copper pipe 15mm (m)", 900, 96),
    ("C2", "PLT-1005", "5012345678924", "Cable ties 300mm (bags)", 150, 80),
    ("D2", "PLT-1006", "7612345000011", "Hydraulic oil 20L", 18, 72),
    ("B3", "PLT-1007", "7612345000028", "Pallet wrap film", 48, 50),
    ("E3", "PLT-1008", "7612345000035", "M8 bolt kit", 320, 48),
    ("A4", "PLT-1009", "8801234567893", "Packing tape (cartons)", 40, 30),
    ("C4", "PLT-1010", "8801234567909", "Thermal labels 100x150", 75, 26),
    ("D4", "PLT-1011", "8801234567916", "Forklift battery cell", 12, 20),
    ("B5", "PLT-1012", "8801234567923", "Stretch sleeves", 200, 8),
    ("D5", "PLT-1013", "8801234567930", "Aluminium profile 2m", 110, 5),
    ("E5", "PLT-1014", "8801234567947", "Nitrile gloves (boxes)", 500, 2),
]
# Closing occupied-count for the 6 days before today (oldest first). Fixed, so history is reproducible.
SAMPLE_HISTORY = [7, 10, 9, 12, 13, 11]


class Command(BaseCommand):
    help = "Create/update demo users and seed sample warehouse data (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--reset-warehouse", action="store_true",
                            help="DESTRUCTIVE: delete all pallets, events and snapshots, then reseed.")
        parser.add_argument("--confirm-sqlite-path", default=None,
                            help="Required with --reset-warehouse; must equal the active SQLite file path.")

    def handle(self, *args, **opts):
        if opts["reset_warehouse"]:
            self._reset(opts["confirm_sqlite_path"])
        with transaction.atomic():
            self._users()
            self._reference()
            self._sample_data()
        self.stdout.write(self.style.SUCCESS("seed_demo complete"))

    def _reset(self, confirm):
        if connection.vendor != "sqlite":
            raise CommandError("--reset-warehouse only works on SQLite evaluation databases.")
        path = str(connection.settings_dict["NAME"])
        if not confirm or os.path.abspath(confirm) != os.path.abspath(path):
            raise CommandError(f"Refusing reset: pass --confirm-sqlite-path {path}")
        StockEvent.objects.all().delete()
        Pallet.objects.all().delete()
        OccupancySnapshot.objects.all().delete()
        self.stdout.write(self.style.WARNING(f"Warehouse data reset in {path}"))

    def _users(self):
        for key, default_name, role in DEMO_ACCOUNTS:
            username = os.environ.get(f"EVAL_{key}_USERNAME") or default_name
            password = os.environ.get(f"EVAL_{key}_PASSWORD")
            if not password:
                self.stdout.write(self.style.WARNING(f"EVAL_{key}_PASSWORD not set; skipping {username}"))
                continue
            user = User.objects.filter(username__iexact=username).first()
            if user is None:
                User.objects.create_user(username=username, password=password, role=role)
                self.stdout.write(f"created {role} {username}")
                continue
            changed_pw = not user.check_password(password)
            user.role, user.is_active = role, True
            if changed_pw:
                user.set_password(password)
                Token.objects.filter(user=user).delete()
            user.save()
            self.stdout.write(f"updated {role} {username}")

    def _reference(self):
        for row in range(1, 6):
            for col in "ABCDE":
                Location.objects.get_or_create(code=f"{col}{row}", defaults={
                    "column": col, "row": row, "is_transfer_point": col == "A" and row == 1})
        Shuttle.objects.get_or_create(identifier="SHUTTLE-01", defaults={"status": "idle", "battery_percent": 87})

    def _sample_data(self):
        capacity = Location.objects.filter(is_transfer_point=False).count()
        today = timezone.localdate()
        for i, occupied in enumerate(SAMPLE_HISTORY):
            day = today - timedelta(days=len(SAMPLE_HISTORY) - i)
            OccupancySnapshot.objects.get_or_create(
                date=day, defaults={"occupied": occupied, "capacity": capacity, "is_sample": True})
        if Pallet.objects.exists() or StockEvent.objects.exists():
            return  # warehouse already in use: never inject sample stock
        tech = User.objects.filter(role=Role.TECHNICIAN).first()
        now = timezone.now()
        for code, number, barcode, product, qty, hours in SAMPLE_PALLETS:
            at = now - timedelta(hours=hours)
            pallet = Pallet.objects.create(
                number=number, barcode=barcode, product_name=product, quantity=qty,
                location=Location.objects.get(code=code), loaded_at=at, loaded_by=tech)
            StockEvent.objects.create(
                action="load", pallet=pallet, pallet_number=number, barcode=barcode, product_name=product,
                quantity=qty, location_code=code, performed_by=tech,
                performed_by_username=tech.username if tech else "seed", created_at=at)
        OccupancySnapshot.objects.update_or_create(
            date=today, defaults={"occupied": len(SAMPLE_PALLETS), "capacity": capacity, "is_sample": False})
