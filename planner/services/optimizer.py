from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import floor

from django.conf import settings
from django.db.models import QuerySet

from planner.models import FuelStation
from planner.services.geometry import (
    Point,
    bbox_with_padding,
    cumulative_miles,
    geojson_line_feature,
    geojson_point_feature,
    nearest_route_sample,
    sample_route,
)


@dataclass
class CandidateStation:
    id: int | None
    opis_truckstop_id: int | None
    name: str
    address: str
    city: str
    state: str
    retail_price: float
    lat: float | None
    lon: float | None
    mile_marker: float
    distance_from_route_miles: float
    virtual: bool = False


def route_points_from_geojson(route_geometry: dict) -> list[Point]:
    coordinates = route_geometry.get("coordinates") or []
    return [Point(lat=float(lat), lon=float(lon)) for lon, lat in coordinates]


def _station_queryset_in_bbox(points: list[Point], buffer_miles: float) -> QuerySet[FuelStation]:
    min_lat, max_lat, min_lon, max_lon = bbox_with_padding(points, buffer_miles)
    return FuelStation.objects.filter(
        latitude__isnull=False,
        longitude__isnull=False,
        latitude__gte=min_lat,
        latitude__lte=max_lat,
        longitude__gte=min_lon,
        longitude__lte=max_lon,
    )


def find_route_candidate_stations(
    route_geometry: dict,
    buffer_miles: float | None = None,
    bucket_miles: float | None = None,
    stations_per_bucket: int | None = None,
) -> list[CandidateStation]:
    """Find cheaper, nearby stations without scanning every route coordinate per station."""
    buffer_miles = buffer_miles if buffer_miles is not None else settings.STATION_ROUTE_BUFFER_MILES
    bucket_miles = bucket_miles if bucket_miles is not None else settings.STATION_BUCKET_MILES
    stations_per_bucket = stations_per_bucket if stations_per_bucket is not None else settings.STATIONS_PER_BUCKET

    route_points = route_points_from_geojson(route_geometry)
    if len(route_points) < 2:
        return []

    cumulative = cumulative_miles(route_points)
    sampled = sample_route(route_points, cumulative, interval_miles=5.0)

    raw_candidates: list[CandidateStation] = []
    for station in _station_queryset_in_bbox(route_points, buffer_miles).iterator(chunk_size=1000):
        station_point = Point(lat=station.latitude, lon=station.longitude)
        distance_to_route, mile_marker = nearest_route_sample(station_point, sampled)
        if distance_to_route <= buffer_miles:
            raw_candidates.append(
                CandidateStation(
                    id=station.id,
                    opis_truckstop_id=station.opis_truckstop_id,
                    name=station.truckstop_name,
                    address=station.address,
                    city=station.city,
                    state=station.state,
                    retail_price=float(station.retail_price),
                    lat=station.latitude,
                    lon=station.longitude,
                    mile_marker=mile_marker,
                    distance_from_route_miles=distance_to_route,
                )
            )

    # Keep only a few cheapest stations in each route bucket. This makes optimization fast
    # and avoids returning 20 nearly identical stations around the same mile marker.
    buckets: dict[int, list[CandidateStation]] = {}
    for station in raw_candidates:
        bucket = floor(station.mile_marker / bucket_miles)
        buckets.setdefault(bucket, []).append(station)

    trimmed: list[CandidateStation] = []
    for bucket_stations in buckets.values():
        bucket_stations.sort(key=lambda s: (s.retail_price, s.distance_from_route_miles))
        trimmed.extend(bucket_stations[:stations_per_bucket])

    trimmed.sort(key=lambda s: (s.mile_marker, s.retail_price))
    return trimmed


def _virtual_start_station(candidates: list[CandidateStation], max_start_offset_miles: float = 50.0) -> CandidateStation | None:
    near_start = [station for station in candidates if station.mile_marker <= max_start_offset_miles]
    if not near_start and candidates:
        near_start = candidates[: min(5, len(candidates))]
    if not near_start:
        return None
    cheapest = min(near_start, key=lambda s: (s.retail_price, s.distance_from_route_miles))
    return CandidateStation(
        id=cheapest.id,
        opis_truckstop_id=cheapest.opis_truckstop_id,
        name=f"Start-area fuel: {cheapest.name}",
        address=cheapest.address,
        city=cheapest.city,
        state=cheapest.state,
        retail_price=cheapest.retail_price,
        lat=cheapest.lat,
        lon=cheapest.lon,
        mile_marker=0.0,
        distance_from_route_miles=cheapest.distance_from_route_miles,
        virtual=True,
    )


def optimize_fuel_plan(
    route_geometry: dict,
    route_distance_miles: float,
    vehicle_range_miles: float | None = None,
    mpg: float | None = None,
) -> dict:
    vehicle_range_miles = vehicle_range_miles if vehicle_range_miles is not None else settings.FUEL_RANGE_MILES
    mpg = mpg if mpg is not None else settings.FUEL_MPG

    candidates = find_route_candidate_stations(route_geometry)
    if not candidates:
        return {
            "error": "No geocoded fuel stations were found near this route. Run: python manage.py load_fuel_stations --geocode",
            "mpg": mpg,
            "vehicle_range_miles": vehicle_range_miles,
            "total_gallons": round(route_distance_miles / mpg, 2),
            "total_cost_usd": None,
            "stops": [],
            "candidate_count": 0,
        }

    start = _virtual_start_station(candidates)
    if not start:
        return {
            "error": "Could not choose a start-area station.",
            "mpg": mpg,
            "vehicle_range_miles": vehicle_range_miles,
            "total_gallons": round(route_distance_miles / mpg, 2),
            "total_cost_usd": None,
            "stops": [],
            "candidate_count": len(candidates),
        }

    destination = CandidateStation(
        id=None,
        opis_truckstop_id=None,
        name="Destination",
        address="",
        city="",
        state="",
        retail_price=0.0,
        lat=None,
        lon=None,
        mile_marker=route_distance_miles,
        distance_from_route_miles=0.0,
        virtual=True,
    )

    nodes = [start]
    # Exclude stations too close to start duplicate and impossible/after destination.
    nodes.extend(
        station for station in candidates if 1.0 < station.mile_marker < max(1.0, route_distance_miles - 1.0)
    )
    nodes.append(destination)
    nodes.sort(key=lambda s: (s.mile_marker, s.retail_price))

    # Deduplicate stations that collapsed to the same mile/name/address after bucketing.
    deduped: list[CandidateStation] = []
    seen: set[tuple[str, str, int]] = set()
    for node in nodes:
        key = (node.name, node.address, round(node.mile_marker))
        if key not in seen:
            deduped.append(node)
            seen.add(key)
    nodes = deduped

    n = len(nodes)
    inf = float("inf")
    dp = [inf] * n
    prev: list[int | None] = [None] * n
    dp[0] = 0.0

    for i in range(n):
        if dp[i] == inf:
            continue
        for j in range(i + 1, n):
            segment_miles = nodes[j].mile_marker - nodes[i].mile_marker
            if segment_miles < -0.01:
                continue
            if segment_miles > vehicle_range_miles:
                break
            segment_cost = (segment_miles / mpg) * nodes[i].retail_price
            new_cost = dp[i] + segment_cost
            if new_cost < dp[j]:
                dp[j] = new_cost
                prev[j] = i

    if dp[-1] == inf:
        return {
            "error": "No feasible fuel plan found. Increase route buffer or check geocoded station coverage.",
            "mpg": mpg,
            "vehicle_range_miles": vehicle_range_miles,
            "total_gallons": round(route_distance_miles / mpg, 2),
            "total_cost_usd": None,
            "stops": [],
            "candidate_count": len(candidates),
        }

    path_indexes: list[int] = []
    cursor: int | None = n - 1
    while cursor is not None:
        path_indexes.append(cursor)
        cursor = prev[cursor]
    path_indexes.reverse()

    stops: list[dict] = []
    for sequence, node_index in enumerate(path_indexes[:-1], start=1):
        current = nodes[node_index]
        next_node = nodes[path_indexes[sequence]]
        segment_miles = next_node.mile_marker - current.mile_marker
        gallons = segment_miles / mpg
        cost = gallons * current.retail_price
        stops.append(
            {
                "sequence": sequence,
                "mile_marker": round(current.mile_marker, 1),
                "next_segment_miles": round(segment_miles, 1),
                "gallons": round(gallons, 2),
                "fuel_cost_usd": round(cost, 2),
                "station": {
                    "id": current.id,
                    "opis_truckstop_id": current.opis_truckstop_id,
                    "name": current.name,
                    "address": current.address,
                    "city": current.city,
                    "state": current.state,
                    "retail_price_usd_per_gallon": round(current.retail_price, 3),
                    "latitude": current.lat,
                    "longitude": current.lon,
                    "distance_from_route_miles": round(current.distance_from_route_miles, 1),
                    "virtual_start_area": current.virtual and current.mile_marker == 0.0,
                },
            }
        )

    return {
        "mpg": mpg,
        "vehicle_range_miles": vehicle_range_miles,
        "tank_capacity_gallons": round(vehicle_range_miles / mpg, 2),
        "total_gallons": round(route_distance_miles / mpg, 2),
        "total_cost_usd": round(dp[-1], 2),
        "stops": stops,
        "candidate_count": len(candidates),
        "assumption": "The cost calculation assumes the trip fuel is purchased at the selected start-area/en-route stops, with no segment over the 500-mile range.",
    }


def build_map_feature_collection(route_geometry: dict, fuel_plan: dict) -> dict:
    route_coordinates = route_geometry.get("coordinates", [])
    features = [
        geojson_line_feature(route_coordinates, {"kind": "route"}),
    ]
    for stop in fuel_plan.get("stops", []):
        station = stop.get("station", {})
        lat = station.get("latitude")
        lon = station.get("longitude")
        if lat is None or lon is None:
            continue
        features.append(
            geojson_point_feature(
                lon=lon,
                lat=lat,
                properties={
                    "kind": "fuel_stop",
                    "sequence": stop["sequence"],
                    "name": station.get("name"),
                    "price": station.get("retail_price_usd_per_gallon"),
                    "mile_marker": stop.get("mile_marker"),
                    "gallons": stop.get("gallons"),
                    "fuel_cost_usd": stop.get("fuel_cost_usd"),
                },
            )
        )
    return {"type": "FeatureCollection", "features": features}
