from __future__ import annotations

import json
from json import JSONDecodeError

import requests
from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from planner.models import FuelStation
from planner.services.geocoding import geocode_us_location
from planner.services.optimizer import build_map_feature_collection, optimize_fuel_plan
from planner.services.routing import get_osrm_route


@require_GET
def health_check(_: HttpRequest) -> JsonResponse:
    return JsonResponse(
        {
            "status": "ok",
            "geocoded_station_count": FuelStation.objects.filter(latitude__isnull=False, longitude__isnull=False).count(),
            "total_station_count": FuelStation.objects.count(),
        }
    )


def _json_body(request: HttpRequest) -> dict:
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except JSONDecodeError as exc:
        raise ValidationError(f"Invalid JSON body: {exc}") from exc


def _coordinate_payload(prefix: str, body: dict) -> tuple[float, float] | None:
    lat = body.get(f"{prefix}_lat")
    lon = body.get(f"{prefix}_lon")
    if lat is None or lon is None:
        return None
    return float(lat), float(lon)


@csrf_exempt
@require_POST
def route_fuel_plan(request: HttpRequest) -> JsonResponse:
    """
    POST /api/route-fuel/
    {
      "start": "New York, NY",
      "finish": "Los Angeles, CA"
    }

    Optional: send start_lat/start_lon/finish_lat/finish_lon to skip geocoding.
    """
    try:
        body = _json_body(request)
        start_coords = _coordinate_payload("start", body)
        finish_coords = _coordinate_payload("finish", body)

        if start_coords:
            start = {
                "query": body.get("start") or "Provided start coordinates",
                "latitude": start_coords[0],
                "longitude": start_coords[1],
                "display_name": body.get("start") or "Provided start coordinates",
                "cached": False,
            }
        else:
            start = geocode_us_location(body.get("start"))

        if finish_coords:
            finish = {
                "query": body.get("finish") or "Provided finish coordinates",
                "latitude": finish_coords[0],
                "longitude": finish_coords[1],
                "display_name": body.get("finish") or "Provided finish coordinates",
                "cached": False,
            }
        else:
            finish = geocode_us_location(body.get("finish"))

        route = get_osrm_route(
            start_lon=start["longitude"],
            start_lat=start["latitude"],
            finish_lon=finish["longitude"],
            finish_lat=finish["latitude"],
        )
        fuel_plan = optimize_fuel_plan(route["geometry"], route["distance_miles"])
        map_geojson = build_map_feature_collection(route["geometry"], fuel_plan)

        return JsonResponse(
            {
                "start": start,
                "finish": finish,
                "route": {
                    "provider": route["provider"],
                    "distance_miles": round(route["distance_miles"], 1),
                    "duration_minutes": round(route["duration_minutes"], 1),
                    "geometry": route["geometry"],
                    "routing_api_calls": route["provider_calls"],
                },
                "fuel_plan": fuel_plan,
                "map": map_geojson,
            },
            json_dumps_params={"indent": 2},
        )
    except ValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except requests.HTTPError as exc:
        return JsonResponse({"error": f"External API error: {exc}"}, status=502)
    except requests.RequestException as exc:
        return JsonResponse({"error": f"External API request failed: {exc}"}, status=502)
    except Exception as exc:  # Keep local demo friendly; replace with logging in production.
        return JsonResponse({"error": f"Unexpected server error: {exc}"}, status=500)
