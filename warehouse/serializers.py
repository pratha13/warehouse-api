import re

from rest_framework import serializers

from .models import Pallet, Shuttle, StockEvent

NUMBER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
BARCODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class LoadSerializer(serializers.Serializer):
    number = serializers.CharField(max_length=32)
    barcode = serializers.CharField(max_length=64)
    product_name = serializers.CharField(max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    location = serializers.RegexField(r"^[A-Ea-e][1-5]$", error_messages={
        "invalid": "Choose a location from A1 to E5 (columns A-E, rows 1-5)."})

    def validate_number(self, v):
        v = v.strip().upper()
        if not NUMBER_RE.match(v):
            raise serializers.ValidationError("Use letters, digits, dot, dash or underscore (max 32).")
        return v

    def validate_barcode(self, v):
        v = v.strip()
        if not BARCODE_RE.match(v):
            raise serializers.ValidationError("Barcode may contain letters, digits, dot, dash or underscore only.")
        return v

    def validate_product_name(self, v):
        v = " ".join(v.split())
        if not v or any(ord(c) < 32 for c in v):
            raise serializers.ValidationError("Enter a product name.")
        return v

    def validate_location(self, v):
        return v.upper()


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location.code", default=None, read_only=True)
    loaded_by = serializers.CharField(source="loaded_by.username", default=None, read_only=True)

    class Meta:
        model = Pallet
        fields = ["id", "number", "barcode", "product_name", "quantity", "location", "loaded_at", "loaded_by"]


class ShuttleSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "status_display", "battery_percent", "updated_at"]


class StockEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockEvent
        fields = ["id", "action", "pallet_number", "barcode", "product_name", "quantity", "location_code",
                  "performed_by_username", "created_at"]
