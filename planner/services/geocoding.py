from __future__ import annotations

import requests
from django.conf import settings
from django.core.exceptions import ValidationError

from planner.models import GeocodeCache

USER_AGENT = "django-fuel-route-assessment/1.0 (local assessment project)"


def normalize_location_query(value: str) -> str:
    cleaned = " ".join(str(value or "").strip().split())
    if not cleaned:
        raise ValidationError("Location cannot be empty.")
    return cleaned


def geocode_us_location(value: str) -> dict:
    """Geocode a user-supplied US location and cache it in SQLite."""
    query = normalize_location_query(value)
    cached = GeocodeCache.objects.filter(query__iexact=query, provider="nominatim").first()
    if cached:
        return {
            "query": query,
            "latitude": cached.latitude,
            "longitude": cached.longitude,
            "display_name": cached.display_name,
            "cached": True,
        }

    response = requests.get(
        f"{settings.NOMINATIM_BASE_URL}/search",
        params={
            "q": query,
            "format": "jsonv2",
            "limit": 1,
            "countrycodes": "us",
            "addressdetails": 1,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=12,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload:
        raise ValidationError(f"Could not geocode location in the USA: {query}")

    first = payload[0]
    latitude = float(first["lat"])
    longitude = float(first["lon"])
    display_name = first.get("display_name", query)
    GeocodeCache.objects.update_or_create(
        query=query,
        provider="nominatim",
        defaults={
            "latitude": latitude,
            "longitude": longitude,
            "display_name": display_name,
        },
    )
    return {
        "query": query,
        "latitude": latitude,
        "longitude": longitude,
        "display_name": display_name,
        "cached": False,
    }
