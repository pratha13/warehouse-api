from django.db import connection
from django.http import JsonResponse
from django.urls import include, path


def health(request):
    """Unauthenticated readiness probe; also proves the DB is reachable."""
    with connection.cursor() as cur:
        cur.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("", health),
    path("health/", health),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
]
