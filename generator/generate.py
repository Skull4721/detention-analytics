"""Synthetic trucking data generator.

Simulates drivers hauling loads between shippers and receivers and writes what
a carrier would really have on hand:

  facilities.csv   shipper/receiver locations with geofence radius
  drivers.csv      driver roster
  loads.csv        load assignments with pickup/delivery appointments
  customers.csv    customer accounts
  gps_pings.csv    ELD-style GPS pings every 5 minutes (with realistic dirt:
                   duplicates, missing values, GPS jumps)
  invoices.csv     detention the carrier actually billed (only some of it)
  truth_stops.csv  ground-truth arrival/departure times, used ONLY to measure
                   how accurate the ETL's stop detection is

  python generator/generate.py --drivers 25 --days 60 --out data/raw --seed 42
"""

from __future__ import annotations

import argparse
import csv
import math
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

PING_MINUTES = 5
AVG_MPH = 52
EARTH_RADIUS_MI = 3958.8

SHIPPER_NAMES = [
    "Prairie Grain Co-op", "Black Hills Cold Storage", "Missouri River Foods", "Badlands Packaging",
    "Northern Plains Meat Co", "Sioux Valley Dairy", "Great Plains Paper", "Red River Produce",
    "Heartland Beverage", "Bison Building Supply", "Platte Valley Ethanol", "Laramie Steel",
    "Cheyenne Plastics", "Dakota Pet Foods", "Big Sky Lumber", "Flint Hills Chemical",
    "Sandhills Feed Mill", "Iron Range Metals", "Cornbelt Canning", "Prairie Wind Parts",
]
RECEIVER_NAMES = [
    "Midwest Grocers DC", "FreshMart Distribution", "ValuShop Regional DC", "Twin Cities Cold Chain",
    "Omaha Food Hub", "Denver Retail DC", "Des Moines Wholesale", "Sioux Falls Crossdock",
    "Kansas City Consolidators", "Fargo Supply Center", "Lincoln Home Goods DC", "Billings Market DC",
    "Bismarck Food Service", "Wichita Wholesale Club", "Rapid City Distribution", "Casper Supply Co",
    "Topeka Retail DC", "Minot Grocery DC", "Grand Island Foods", "Pierre Wholesale",
]
CUSTOMERS = [
    ("C01", "Northstar Retail"), ("C02", "Plains Provisions"), ("C03", "Summit Grocers"),
    ("C04", "Midland Industrial"), ("C05", "Riverbend Foods"), ("C06", "Keystone Building Products"),
]
FIRST = ["Alex", "Sam", "Jordan", "Casey", "Taylor", "Morgan", "Riley", "Jamie", "Drew", "Avery",
         "Cody", "Dale", "Rita", "Luis", "Tanya", "Marcus", "Hank", "Joy", "Wes", "Nora"]
LAST = ["Hansen", "Olson", "Larson", "Peterson", "Miller", "Garcia", "Nguyen", "Brooks",
        "Reyes", "Walker", "Young", "King", "Lopez", "Hill", "Ward", "Price"]


@dataclass
class Facility:
    facility_id: str
    name: str
    kind: str  # shipper | receiver
    lat: float
    lon: float
    radius_m: int
    mean_dwell_min: float  # how slow this dock is
    on_time_rate: float  # how often trucks get in at appointment time


def haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(a))


def jitter(lat: float, lon: float, meters: float, rng: random.Random) -> tuple[float, float]:
    """Random point within `meters` of (lat, lon)."""
    r = meters * math.sqrt(rng.random())
    theta = rng.uniform(0, 2 * math.pi)
    dlat = (r * math.cos(theta)) / 111_320
    dlon = (r * math.sin(theta)) / (111_320 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


def ring_point(lat: float, lon: float, min_m: float, max_m: float,
               rng: random.Random) -> tuple[float, float]:
    """Random point between min_m and max_m from (lat, lon), i.e. outside the fence."""
    r = rng.uniform(min_m, max_m)
    theta = rng.uniform(0, 2 * math.pi)
    dlat = (r * math.cos(theta)) / 111_320
    dlon = (r * math.sin(theta)) / (111_320 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


def make_facilities(rng: random.Random) -> list[Facility]:
    facilities = []
    for kind, names, prefix in (("shipper", SHIPPER_NAMES, "S"), ("receiver", RECEIVER_NAMES, "R")):
        for i, name in enumerate(names):
            # ~20% of docks are chronically slow; that's what the analysis should surface.
            slow = rng.random() < 0.2
            facilities.append(
                Facility(
                    facility_id=f"{prefix}{i + 1:03d}",
                    name=name,
                    kind=kind,
                    lat=round(rng.uniform(38.5, 47.0), 5),
                    lon=round(rng.uniform(-105.0, -94.0), 5),
                    radius_m=rng.choice([300, 400, 500]),
                    mean_dwell_min=rng.uniform(200, 330) if slow else rng.uniform(55, 130),
                    on_time_rate=rng.uniform(0.75, 0.95),
                )
            )
    return facilities


class DriverSim:
    """Walks one driver through time, emitting a GPS ping every 5 minutes."""

    def __init__(self, driver_id: str, lat: float, lon: float, start: datetime,
                 rng: random.Random) -> None:
        self.driver_id = driver_id
        self.lat, self.lon = lat, lon
        self.t = start
        self.rng = rng
        self.pings: list[tuple[str, datetime, float, float, float]] = []

    def _ping(self, lat: float, lon: float, speed: float) -> None:
        self.pings.append((self.driver_id, self.t, round(lat, 6), round(lon, 6), round(speed, 1)))
        self.t += timedelta(minutes=PING_MINUTES)

    def drive_to(self, lat: float, lon: float) -> None:
        miles = haversine_mi(self.lat, self.lon, lat, lon) * 1.2  # roads aren't straight
        steps = max(1, round(miles / AVG_MPH * 60 / PING_MINUTES))
        start_lat, start_lon = self.lat, self.lon
        for i in range(1, steps + 1):
            f = i / steps
            self._ping(start_lat + (lat - start_lat) * f, start_lon + (lon - start_lon) * f,
                       max(0.0, self.rng.gauss(AVG_MPH + 8, 6)))
        self.lat, self.lon = lat, lon

    def wait_until(self, when: datetime, where_lat: float, where_lon: float, spread_m: float) -> None:
        while self.t < when:
            lat, lon = jitter(where_lat, where_lon, spread_m, self.rng)
            self._ping(lat, lon, 0.0)

    def dwell(self, fac: Facility, minutes: float) -> tuple[datetime, datetime]:
        """Sit inside the facility geofence. Returns true (arrival, departure)."""
        # drive_to() already logged the ping at the gate, one interval ago.
        arrival = self.t - timedelta(minutes=PING_MINUTES)
        departure = arrival + timedelta(seconds=round(minutes * 60))
        while self.t < departure:
            lat, lon = jitter(fac.lat, fac.lon, fac.radius_m * 0.6, self.rng)
            self._ping(lat, lon, self.rng.choice([0.0, 0.0, 0.0, 3.0]))
        # Exact departure falls between pings; record the true value.
        return arrival, departure


def simulate(drivers: int, days: int, seed: int, out: Path) -> dict[str, int]:
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    facilities = make_facilities(rng)
    shippers = [f for f in facilities if f.kind == "shipper"]
    receivers = [f for f in facilities if f.kind == "receiver"]
    start = datetime(2026, 9, 1, 6, 0, tzinfo=UTC)
    end = start + timedelta(days=days)

    loads, truths, pings, invoices = [], [], [], []
    driver_rows = []
    load_no = 0

    for d in range(drivers):
        driver_id = f"D{d + 1:03d}"
        driver_rows.append((driver_id, f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                            (start - timedelta(days=rng.randint(30, 2000))).date().isoformat()))
        sim = DriverSim(driver_id, 44.08 + rng.uniform(-1, 1), -103.23 + rng.uniform(-1, 1),
                        start + timedelta(minutes=rng.randrange(0, 240, PING_MINUTES)), rng)

        while sim.t < end - timedelta(days=2):
            load_no += 1
            load_id = f"L{load_no:06d}"
            customer_id = rng.choice(CUSTOMERS)[0]
            pu, de = rng.choice(shippers), rng.choice(receivers)
            stops = []
            for stop_type, fac in (("pickup", pu), ("delivery", de)):
                miles = haversine_mi(sim.lat, sim.lon, fac.lat, fac.lon) * 1.2
                eta = sim.t + timedelta(minutes=miles / AVG_MPH * 60)
                # Appointment on the hour, set so a driver can normally make it.
                appt = (eta + timedelta(minutes=rng.randint(20, 150))).replace(minute=0, second=0, microsecond=0)
                sim.drive_to(*ring_point(fac.lat, fac.lon, fac.radius_m * 2, fac.radius_m * 4, rng))  # stage nearby
                on_time = rng.random() < fac.on_time_rate
                target = appt - timedelta(minutes=rng.randint(5, 30)) if on_time \
                    else appt + timedelta(minutes=rng.randint(20, 120))
                sim.wait_until(target, sim.lat, sim.lon, 40)  # truck stop / street parking
                sim.drive_to(*jitter(fac.lat, fac.lon, fac.radius_m * 0.5, rng))
                dwell = max(25.0, rng.lognormvariate(math.log(fac.mean_dwell_min), 0.35))
                arrival, departure = sim.dwell(fac, dwell)
                stops.append((stop_type, fac, appt))
                truths.append((load_id, stop_type, driver_id, fac.facility_id,
                               arrival.isoformat(), departure.isoformat()))
                # The carrier only bills detention when a driver remembers to report it.
                over_free = (departure - max(arrival, appt)).total_seconds() / 60 - 120
                hours = math.floor(max(over_free, 0) / 15) * 15 / 60
                if hours > 0 and arrival <= appt + timedelta(minutes=15) and rng.random() < 0.4:
                    invoices.append((f"INV-{load_id}-{stop_type[0].upper()}", load_id, stop_type,
                                     round(hours * 75, 2), (departure + timedelta(days=3)).date().isoformat()))
            loads.append((load_id, customer_id, driver_id,
                          stops[0][1].facility_id, stops[0][2].isoformat(),
                          stops[1][1].facility_id, stops[1][2].isoformat(),
                          round(rng.uniform(900, 3200), 2)))
            if rng.random() < 0.35:  # 10-hour break at a truck stop
                lat, lon = sim.lat + rng.uniform(-0.3, 0.3), sim.lon + rng.uniform(-0.3, 0.3)
                sim.drive_to(lat, lon)
                sim.wait_until(sim.t + timedelta(hours=10), lat, lon, 60)
        pings.extend(sim.pings)

    pings = dirty(pings, rng)

    def write(name: str, header: list[str], rows: list) -> None:
        with open(out / name, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)

    write("facilities.csv", ["facility_id", "name", "facility_type", "lat", "lon", "geofence_radius_m"],
          [(f.facility_id, f.name, f.kind, f.lat, f.lon, f.radius_m) for f in facilities])
    write("customers.csv", ["customer_id", "customer_name"], CUSTOMERS)
    write("drivers.csv", ["driver_id", "driver_name", "hire_date"], driver_rows)
    write("loads.csv", ["load_id", "customer_id", "driver_id", "pickup_facility_id", "pickup_appt",
                        "delivery_facility_id", "delivery_appt", "linehaul_rate"], loads)
    write("gps_pings.csv", ["driver_id", "ts", "lat", "lon", "speed_mph"], pings)
    write("invoices.csv", ["invoice_id", "load_id", "stop_type", "detention_billed", "invoice_date"],
          invoices)
    write("truth_stops.csv", ["load_id", "stop_type", "driver_id", "facility_id",
                              "true_arrival", "true_departure"], truths)
    return {"facilities": len(facilities), "drivers": drivers, "loads": len(loads),
            "pings": len(pings), "invoices": len(invoices)}


def dirty(pings: list[tuple], rng: random.Random) -> list[tuple]:
    """Add the kinds of problems real ELD exports have."""
    out = []
    for p in pings:
        driver_id, ts, lat, lon, speed = p
        ts_s = ts.isoformat()
        roll = rng.random()
        if roll < 0.005:  # duplicate transmission
            out.append((driver_id, ts_s, lat, lon, speed))
        elif roll < 0.007:  # lost fix
            lat, lon = "", ""
        elif roll < 0.008:  # missing timestamp
            ts_s = ""
        elif roll < 0.0085:  # GPS jump to somewhere absurd
            lat, lon = round(lat + rng.uniform(3, 6), 6), round(lon - rng.uniform(3, 6), 6)
        out.append((driver_id, ts_s, lat, lon, speed))
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--drivers", type=int, default=25)
    p.add_argument("--days", type=int, default=60)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=Path("data/raw"))
    args = p.parse_args()
    counts = simulate(args.drivers, args.days, args.seed, args.out)
    print("Wrote " + ", ".join(f"{v:,} {k}" for k, v in counts.items()) + f" to {args.out}/")


if __name__ == "__main__":
    main()
