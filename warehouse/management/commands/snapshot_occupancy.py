from django.core.management.base import BaseCommand

from warehouse.services import record_today_snapshot


class Command(BaseCommand):
    help = "Record today's occupancy snapshot (optional cron; operations already keep it current)."

    def handle(self, *args, **opts):
        record_today_snapshot()
        self.stdout.write("snapshot recorded")
