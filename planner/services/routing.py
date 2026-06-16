from __future__ import annotations

import requests
from django.conf import settings
from django.core.exceptions import ValidationError


def get_osrm_route(start_lon: float, start_lat: float, finish_lon: float, finish_lat: float) -> dict:
    """Call OSRM once and return route geometry, miles, and duration."""
    coordinates = f"{start_lon},{start_lat};{finish_lon},{finish_lat}"
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coordinates}"
    response = requests.get(
        url,
        params={
            "overview": "full",
            "geometries": "geojson",
            "steps": "false",
            "alternatives": "false",
        },
        timeout=25,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise ValidationError(f"Routing provider failed: {payload.get('message', payload)}")

    route = payload["routes"][0]
    return {
        "distance_meters": route["distance"],
        "distance_miles": route["distance"] / 1609.344,
        "duration_seconds": route["duration"],
        "duration_minutes": route["duration"] / 60,
        "geometry": route["geometry"],
        "provider": "OSRM",
        "provider_calls": 1,
    }
