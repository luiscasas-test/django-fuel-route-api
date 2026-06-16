from __future__ import annotations

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from typing import Iterable, Sequence

EARTH_RADIUS_MILES = 3958.7613


@dataclass(frozen=True)
class Point:
    lat: float
    lon: float


def haversine_miles(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(radians, [a.lat, a.lon, b.lat, b.lon])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(h))


def bbox_with_padding(points: Sequence[Point], padding_miles: float) -> tuple[float, float, float, float]:
    min_lat = min(p.lat for p in points)
    max_lat = max(p.lat for p in points)
    min_lon = min(p.lon for p in points)
    max_lon = max(p.lon for p in points)
    mid_lat = (min_lat + max_lat) / 2

    lat_padding = padding_miles / 69.0
    lon_padding = padding_miles / max(1.0, 69.0 * cos(radians(mid_lat)))
    return (
        min_lat - lat_padding,
        max_lat + lat_padding,
        min_lon - lon_padding,
        max_lon + lon_padding,
    )


def cumulative_miles(points: Sequence[Point]) -> list[float]:
    values = [0.0]
    for idx in range(1, len(points)):
        values.append(values[-1] + haversine_miles(points[idx - 1], points[idx]))
    return values


def sample_route(points: Sequence[Point], cumulative: Sequence[float], interval_miles: float = 5.0) -> list[tuple[Point, float]]:
    if not points:
        return []
    samples: list[tuple[Point, float]] = [(points[0], 0.0)]
    next_mile = interval_miles
    for point, mile in zip(points[1:], cumulative[1:]):
        if mile >= next_mile:
            samples.append((point, mile))
            next_mile = mile + interval_miles
    if samples[-1][0] != points[-1]:
        samples.append((points[-1], cumulative[-1]))
    return samples


def nearest_route_sample(station: Point, samples: Iterable[tuple[Point, float]]) -> tuple[float, float]:
    """Return (distance_to_route_miles, route_mile_marker)."""
    best_distance = float("inf")
    best_mile = 0.0
    for point, mile_marker in samples:
        distance = haversine_miles(station, point)
        if distance < best_distance:
            best_distance = distance
            best_mile = mile_marker
    return best_distance, best_mile


def geojson_line_feature(coordinates_lon_lat: list[list[float]], properties: dict | None = None) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coordinates_lon_lat},
        "properties": properties or {},
    }


def geojson_point_feature(lon: float, lat: float, properties: dict | None = None) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": properties or {},
    }
