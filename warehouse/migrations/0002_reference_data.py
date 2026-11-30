from django.db import migrations

COLUMNS = "ABCDE"


def create_reference_data(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    Shuttle = apps.get_model("warehouse", "Shuttle")
    for row in range(1, 6):
        for col in COLUMNS:
            Location.objects.get_or_create(
                code=f"{col}{row}", defaults={"column": col, "row": row, "is_transfer_point": (col == "A" and row == 1)})
    Shuttle.objects.get_or_create(identifier="SHUTTLE-01", defaults={"status": "idle", "battery_percent": 87})


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]
    operations = [migrations.RunPython(create_reference_data, migrations.RunPython.noop)]
