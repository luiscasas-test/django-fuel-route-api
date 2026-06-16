# Fuel Route API — Django Backend Assessment

A Django API that accepts a USA start and finish location, returns the driving route as GeoJSON, chooses cost-effective fuel stops along the route, and calculates total fuel cost for a vehicle with a 500-mile range and 10 MPG fuel efficiency.

## Tech choices

- **Django 6.0.6** — latest stable Django release at the time of this exercise.
- **SQLite** for local setup and demo simplicity.
- **OSRM public demo server** for one driving-route call per request.
- **Nominatim** for start/finish geocoding, cached in SQLite.
- **US Census batch geocoder** for one-time fuel-station geocoding, because the provided CSV has addresses but no latitude/longitude.

## Why this design is fast

The attached fuel-price file has 8,151 station rows but no coordinates. Runtime geocoding those rows would be slow and would abuse free APIs, so the station list is geocoded once during setup and stored in the database.

For each API request:

1. Start and finish are geocoded and cached. You can also send coordinates to skip geocoding.
2. OSRM is called once to get the route geometry.
3. The API filters cached fuel stations near the route, keeps only the cheapest few stations per route segment, and runs a dynamic-programming optimization so no fuel segment exceeds 500 miles.

## Local setup

Use Python 3.12+ because Django 6 supports Python 3.12, 3.13, and 3.14.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
```

Import the provided CSV:

```bash
python manage.py load_fuel_stations --clear
```

Geocode the stations using the free US Census batch geocoder:

```bash
python manage.py load_fuel_stations --geocode
```

For a single import + geocode run:

```bash
python manage.py load_fuel_stations --clear --geocode
```

Run the API:

```bash
python manage.py runserver
```

## Endpoints

### Health check

```http
GET /api/health/
```

Example response:

```json
{
  "status": "ok",
  "geocoded_station_count": 8151,
  "total_station_count": 8151
}
```

### Route + fuel plan

```http
POST /api/route-fuel/
Content-Type: application/json

{
  "start": "Seattle, WA",
  "finish": "Los Angeles, CA"
}
```

You can also skip Nominatim geocoding by providing coordinates:

```json
{
  "start": "Seattle, WA",
  "start_lat": 47.6062,
  "start_lon": -122.3321,
  "finish": "Los Angeles, CA",
  "finish_lat": 34.0522,
  "finish_lon": -118.2437
}
```

## Response shape

```json
{
  "start": {
    "query": "Seattle, WA",
    "latitude": 47.6038321,
    "longitude": -122.330062,
    "display_name": "Seattle, King County, Washington, United States",
    "cached": false
  },
  "finish": {
    "query": "Los Angeles, CA",
    "latitude": 34.0536909,
    "longitude": -118.242766,
    "display_name": "Los Angeles, Los Angeles County, California, United States",
    "cached": false
  },
  "route": {
    "provider": "OSRM",
    "distance_miles": 1135.4,
    "duration_minutes": 1032.8,
    "geometry": {
      "type": "LineString",
      "coordinates": [[-122.3301, 47.6038], [-122.3, 47.5]]
    },
    "routing_api_calls": 1
  },
  "fuel_plan": {
    "mpg": 10,
    "vehicle_range_miles": 500,
    "tank_capacity_gallons": 50,
    "total_gallons": 113.54,
    "total_cost_usd": 392.18,
    "stops": [
      {
        "sequence": 1,
        "mile_marker": 0,
        "next_segment_miles": 421.7,
        "gallons": 42.17,
        "fuel_cost_usd": 134.94,
        "station": {
          "name": "Start-area fuel: Example Truck Stop",
          "city": "Seattle",
          "state": "WA",
          "retail_price_usd_per_gallon": 3.2,
          "latitude": 47.6,
          "longitude": -122.3,
          "distance_from_route_miles": 2.1
        }
      }
    ]
  },
  "map": {
    "type": "FeatureCollection",
    "features": []
  }
}
```

The `map` value is a GeoJSON FeatureCollection containing the route line and fuel-stop point markers. It can be pasted into geojson.io or rendered by Leaflet/MapLibre.

## Optimization logic

- Max range: 500 miles.
- MPG: 10.
- Tank capacity: 50 gallons.
- Candidate stations are stations within `STATION_ROUTE_BUFFER_MILES` of the route.
- To keep the request quick, stations are bucketed by mile marker and the cheapest few per bucket are used.
- Dynamic programming finds the lowest-cost sequence of stops where every segment is within the 500-mile range.
- Total cost is calculated as gallons purchased for each route segment multiplied by that stop's retail price.

## Assignment notes / assumptions

- The provided CSV does not include station coordinates, so the project includes a one-time station geocoding command.
- Runtime routing uses one OSRM call per request.
- First-time start/finish geocoding uses two Nominatim calls. Repeated requests use the SQLite cache. You may send coordinates to avoid these calls.
- The public OSRM endpoint is fine for an assessment demo, but a production version should self-host OSRM or use a paid/free-tier provider with clear SLA and rate limits.
- The public Nominatim endpoint should be used politely and not for bulk geocoding. That is why station geocoding uses the US Census batch geocoder instead.

## Postman / Loom demo flow

1. Show the CSV import and station count:
   ```bash
   python manage.py load_fuel_stations --clear --geocode
   python manage.py runserver
   ```
2. In Postman, call `GET /api/health/`.
3. In Postman, call `POST /api/route-fuel/` with Seattle to Los Angeles.
4. Explain that the response includes route geometry, fuel stops, per-stop cost, and total cost.
5. Open `planner/services/optimizer.py` and briefly explain filtering, bucketing, and dynamic programming.

## Run tests

```bash
python manage.py test
```
