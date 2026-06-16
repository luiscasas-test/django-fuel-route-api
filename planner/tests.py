from django.test import TestCase, override_settings

from planner.models import FuelStation
from planner.services.optimizer import optimize_fuel_plan


@override_settings(STATION_ROUTE_BUFFER_MILES=30, STATION_BUCKET_MILES=100, STATIONS_PER_BUCKET=5)
class FuelOptimizerTests(TestCase):
    def test_optimizer_returns_feasible_stops(self):
        FuelStation.objects.create(
            opis_truckstop_id=1,
            truckstop_name="Cheap Start Fuel",
            address="1 Test Rd",
            city="Start",
            state="TX",
            rack_id=1,
            retail_price="3.000",
            latitude=0.0,
            longitude=0.0,
            geocode_status="matched",
        )
        FuelStation.objects.create(
            opis_truckstop_id=2,
            truckstop_name="Mid Fuel",
            address="2 Test Rd",
            city="Mid",
            state="TX",
            rack_id=1,
            retail_price="3.500",
            latitude=0.0,
            longitude=7.0,
            geocode_status="matched",
        )

        # Roughly 552 miles along the equator, so the 500-mile range requires a stop.
        geometry = {
            "type": "LineString",
            "coordinates": [[0, 0], [2, 0], [4, 0], [6, 0], [8, 0]],
        }
        plan = optimize_fuel_plan(geometry, route_distance_miles=552, vehicle_range_miles=500, mpg=10)

        self.assertIsNone(plan.get("error"))
        self.assertGreaterEqual(len(plan["stops"]), 2)
        for stop in plan["stops"]:
            self.assertLessEqual(stop["next_segment_miles"], 500)
        self.assertGreater(plan["total_cost_usd"], 0)
