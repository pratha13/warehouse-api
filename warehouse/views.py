from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import CanOperateStock, CanViewDashboard

from . import services
from .models import Location, OccupancySnapshot, Pallet, Shuttle, StockEvent
from .serializers import LoadSerializer, PalletSerializer, ShuttleSerializer, StockEventSerializer


def warehouse_state():
    pallets = {p.location.code: p for p in
               Pallet.objects.filter(status=Pallet.Status.IN_STOCK).select_related("location", "loaded_by")}
    cells = []
    for loc in Location.objects.all():
        pallet = pallets.get(loc.code)
        cells.append({
            "code": loc.code, "column": loc.column, "row": loc.row,
            "is_transfer_point": loc.is_transfer_point,
            "state": "transfer" if loc.is_transfer_point else ("occupied" if pallet else "free"),
            "pallet": PalletSerializer(pallet).data if pallet else None,
        })
    capacity = services.storage_capacity()
    occupied = len(pallets)
    return {"locations": cells, "summary": {"capacity": capacity, "occupied": occupied, "free": capacity - occupied},
            "generated_at": timezone.now()}


class WarehouseView(APIView):
    """Polled by the UI every few seconds."""

    def get(self, request):
        return Response(warehouse_state())


class LoadView(APIView):
    permission_classes = [CanOperateStock]

    def post(self, request):
        ser = LoadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            pallet = services.load_pallet(request.user, **d)
        except services.WarehouseError as e:
            return Response({"detail": e.message, "code": e.code, **({"errors": e.errors} if e.errors else {})},
                            status=e.status)
        return Response({"pallet": PalletSerializer(pallet).data, "warehouse": warehouse_state()}, status=201)


class UnloadView(APIView):
    permission_classes = [CanOperateStock]

    def post(self, request, code):
        try:
            pallet, loc_code = services.unload_location(request.user, code)
        except services.WarehouseError as e:
            return Response({"detail": e.message, "code": e.code}, status=e.status)
        return Response({"unloaded": {"number": pallet.number, "product_name": pallet.product_name,
                                      "quantity": pallet.quantity, "from_location": loc_code, "returned_to": "A1"},
                         "warehouse": warehouse_state()})


class ShuttleView(APIView):
    def get(self, request):
        shuttle = Shuttle.objects.first()
        if not shuttle:
            raise NotFound("No shuttle configured.")
        return Response(ShuttleSerializer(shuttle).data)


class DashboardView(APIView):
    permission_classes = [CanViewDashboard]

    def get(self, request):
        capacity = services.storage_capacity()
        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).select_related("location", "loaded_by")
        occupied = in_stock.count()
        today = timezone.localdate()
        days = [today - timedelta(days=i) for i in range(6, -1, -1)]
        snaps = {s.date: s for s in OccupancySnapshot.objects.filter(date__lte=today)}
        last_known = None
        earlier = [s for d, s in sorted(snaps.items()) if d < days[0]]
        if earlier:
            last_known = earlier[-1]
        history = []
        for d in days:
            if d == today:
                history.append({"date": d, "occupied": occupied, "free": capacity - occupied, "capacity": capacity,
                                "source": "live"})
                continue
            snap = snaps.get(d)
            if snap:
                last_known = snap
                source = "sample" if snap.is_sample else "recorded"
            elif last_known:
                snap, source = last_known, "carried_forward"  # no operations that day -> unchanged
            else:
                history.append({"date": d, "occupied": None, "free": None, "capacity": capacity, "source": "none"})
                continue
            history.append({"date": d, "occupied": snap.occupied, "free": snap.capacity - snap.occupied,
                            "capacity": snap.capacity, "source": source})
        units = in_stock.aggregate(t=Sum("quantity"))["t"] or 0
        oldest = in_stock.order_by("loaded_at").first()
        return Response({
            "current": {"capacity": capacity, "occupied": occupied, "free": capacity - occupied,
                        "occupancy_percent": round(100 * occupied / capacity, 1) if capacity else 0,
                        "total_units": units},
            "history": history,
            "oldest_pallet": PalletSerializer(oldest).data if oldest else None,
            "pallets": PalletSerializer(in_stock.order_by("location__row", "location__column"), many=True).data,
            "recent_events": StockEventSerializer(StockEvent.objects.all()[:15], many=True).data,
            "shuttle": ShuttleSerializer(Shuttle.objects.first()).data if Shuttle.objects.exists() else None,
        })
