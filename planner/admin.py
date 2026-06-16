from django.contrib import admin
from .models import FuelStation, GeocodeCache


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    list_display = (
        "truckstop_name",
        "city",
        "state",
        "retail_price",
        "latitude",
        "longitude",
        "geocode_status",
    )
    list_filter = ("state", "geocode_status")
    search_fields = ("truckstop_name", "address", "city", "state")


@admin.register(GeocodeCache)
class GeocodeCacheAdmin(admin.ModelAdmin):
    list_display = ("query", "latitude", "longitude", "provider", "updated_at")
    search_fields = ("query", "display_name")
