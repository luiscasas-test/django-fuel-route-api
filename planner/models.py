from django.db import models


class FuelStation(models.Model):
    opis_truckstop_id = models.IntegerField(db_index=True)
    truckstop_name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=120, db_index=True)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.IntegerField(null=True, blank=True)
    retail_price = models.DecimalField(max_digits=6, decimal_places=3, db_index=True)
    latitude = models.FloatField(null=True, blank=True, db_index=True)
    longitude = models.FloatField(null=True, blank=True, db_index=True)
    geocode_status = models.CharField(max_length=40, default="pending", db_index=True)
    geocode_match = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["latitude", "longitude"]),
            models.Index(fields=["state", "retail_price"]),
            models.Index(fields=["opis_truckstop_id", "truckstop_name"]),
        ]
        ordering = ["retail_price", "truckstop_name"]

    def __str__(self) -> str:
        return f"{self.truckstop_name} - {self.city}, {self.state} (${self.retail_price})"


class GeocodeCache(models.Model):
    query = models.CharField(max_length=500, unique=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    display_name = models.CharField(max_length=500, blank=True, default="")
    provider = models.CharField(max_length=40, default="nominatim")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["provider", "query"])]

    def __str__(self) -> str:
        return f"{self.query} ({self.latitude}, {self.longitude})"
