from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.models import FuelStation


class Command(BaseCommand):
    help = "Import the fuel-price CSV and optionally geocode stations using the free US Census batch geocoder."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            default=str(settings.BASE_DIR / "data" / "fuel-prices-for-be-assessment.csv"),
            help="Path to the OPIS fuel-price CSV.",
        )
        parser.add_argument("--clear", action="store_true", help="Delete existing stations before import.")
        parser.add_argument("--geocode", action="store_true", help="Geocode imported stations with US Census batch API.")
        parser.add_argument(
            "--batch-size",
            type=int,
            default=5000,
            help="Census batch size. The Census limit is 10,000 rows / 5MB, so 5,000 is conservative.",
        )
        parser.add_argument(
            "--max-rows",
            type=int,
            default=0,
            help="Import only the first N rows for quick local testing. 0 imports all rows.",
        )

    def handle(self, *args, **options):
        csv_path = Path(options["file"])
        if not csv_path.exists():
            raise CommandError(f"CSV file not found: {csv_path}")

        if options["clear"]:
            FuelStation.objects.all().delete()
            self.stdout.write(self.style.WARNING("Cleared existing fuel stations."))

        imported = self._import_csv(csv_path, max_rows=options["max_rows"])
        self.stdout.write(self.style.SUCCESS(f"Imported/updated {imported} fuel station rows."))

        if options["geocode"]:
            updated = self._geocode_pending(batch_size=options["batch_size"])
            self.stdout.write(self.style.SUCCESS(f"Geocoded/updated {updated} station rows."))
        else:
            self.stdout.write(
                self.style.WARNING(
                    "Stations were imported without coordinates. Run again with --geocode before using route optimization."
                )
            )

    @transaction.atomic
    def _import_csv(self, csv_path: Path, max_rows: int = 0) -> int:
        count = 0
        with csv_path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            required = {
                "OPIS Truckstop ID",
                "Truckstop Name",
                "Address",
                "City",
                "State",
                "Rack ID",
                "Retail Price",
            }
            missing = required.difference(reader.fieldnames or [])
            if missing:
                raise CommandError(f"Missing required CSV columns: {', '.join(sorted(missing))}")

            for row in reader:
                if max_rows and count >= max_rows:
                    break
                try:
                    price = Decimal(str(row["Retail Price"]).strip())
                except (InvalidOperation, TypeError):
                    continue

                opis_id = int(row["OPIS Truckstop ID"])
                rack_id = int(row["Rack ID"] or 0)
                name = self._clean(row["Truckstop Name"])
                address = self._clean(row["Address"])
                city = self._clean(row["City"]).title()
                state = self._clean(row["State"]).upper()[:2]

                # There can be duplicate OPIS IDs in the source file, so use the natural row identity.
                FuelStation.objects.update_or_create(
                    opis_truckstop_id=opis_id,
                    truckstop_name=name,
                    address=address,
                    city=city,
                    state=state,
                    rack_id=rack_id,
                    defaults={"retail_price": price},
                )
                count += 1
        return count

    def _geocode_pending(self, batch_size: int) -> int:
        pending = list(
            FuelStation.objects.filter(latitude__isnull=True, longitude__isnull=True).order_by("id")
        )
        total_updated = 0
        for start in range(0, len(pending), batch_size):
            chunk = pending[start : start + batch_size]
            total_updated += self._geocode_chunk(chunk)
            self.stdout.write(f"Processed geocode batch {start // batch_size + 1}: {len(chunk)} rows")
        return total_updated

    def _geocode_chunk(self, stations: list[FuelStation]) -> int:
        if not stations:
            return 0

        batch_csv = io.StringIO()
        writer = csv.writer(batch_csv, lineterminator="\n")
        for station in stations:
            # Census batch format: id,street,city,state,zip. ZIP is optional here because the source lacks ZIP.
            writer.writerow([station.id, station.address, station.city, station.state, ""])

        response = requests.post(
            settings.CENSUS_BATCH_GEOCODER_URL,
            data={"benchmark": "Public_AR_Current"},
            files={"addressFile": ("fuel_stations.csv", batch_csv.getvalue(), "text/csv")},
            timeout=120,
        )
        response.raise_for_status()

        updated = 0
        rows = csv.reader(io.StringIO(response.text))
        station_by_id = {str(station.id): station for station in stations}
        for row in rows:
            if len(row) < 6:
                continue
            station = station_by_id.get(str(row[0]))
            if not station:
                continue
            match_status = row[2]
            matched_address = row[4] if len(row) > 4 else ""
            coordinates = row[5] if len(row) > 5 else ""
            if match_status.lower() == "match" and "," in coordinates:
                lon_raw, lat_raw = coordinates.split(",", 1)
                station.longitude = float(lon_raw)
                station.latitude = float(lat_raw)
                station.geocode_status = "matched"
                station.geocode_match = matched_address[:255]
            else:
                station.geocode_status = "not_matched"
                station.geocode_match = matched_address[:255]
            station.save(update_fields=["longitude", "latitude", "geocode_status", "geocode_match", "updated_at"])
            updated += 1
        return updated

    @staticmethod
    def _clean(value: str) -> str:
        return " ".join(str(value or "").strip().split())
