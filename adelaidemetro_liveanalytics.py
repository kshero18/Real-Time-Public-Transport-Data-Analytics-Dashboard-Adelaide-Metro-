from collections import defaultdict
from datetime import datetime, timezone
import argparse
from threading import Lock
from time import monotonic
from urllib.request import Request, urlopen

from flask import Flask, jsonify
from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2 as gtfs


BASE_URL = "https://gtfs.adelaidemetro.com.au/v1/realtime/"
ATTRIBUTION = "Adelaide Metro – Department for Infrastructure and Transport, South Australia"


def optional_field(message, field):
    return getattr(message, field) if message.HasField(field) else None


def merge_updates(trip_feed, vehicle_feed):
    """Return one row per stop update, preserving absent GTFS fields as null."""
    positions = defaultdict(list)
    for entity in vehicle_feed.entity:
        if entity.is_deleted or not entity.HasField("vehicle"):
            continue
        vehicle = entity.vehicle
        if not vehicle.trip.trip_id or not vehicle.HasField("position"):
            continue
        positions[vehicle.trip.trip_id].append(vehicle)

    rows = []
    for entity in trip_feed.entity:
        if entity.is_deleted or not entity.HasField("trip_update"):
            continue
        update = entity.trip_update
        trip = update.trip
        if not trip.trip_id:
            continue

        matches = [
            vehicle.position for vehicle in positions.get(trip.trip_id, ())
            if all(
                not getattr(trip, field)
                or not getattr(vehicle.trip, field)
                or getattr(trip, field) == getattr(vehicle.trip, field)
                for field in ("start_date", "start_time")
            )
        ]
        # More than one compatible vehicle leaves the trip occurrence ambiguous.
        position = matches[0] if len(matches) == 1 else gtfs.Position()
        for stop in update.stop_time_update:
            rows.append({
                "trip_id": trip.trip_id,
                "route_id": optional_field(trip, "route_id"),
                "stop_id": optional_field(stop, "stop_id"),
                "arrival_delay": optional_field(stop.arrival, "delay"),
                "departure_delay": optional_field(stop.departure, "delay"),
                "latitude": optional_field(position, "latitude"),
                "longitude": optional_field(position, "longitude"),
                "speed": optional_field(position, "speed"),
                "timestamp": optional_field(update, "timestamp"),
            })
    return rows


def fetch_feed(name):
    request = Request(
        BASE_URL + name,
        headers={"Accept": "application/x-google-protobuf", "User-Agent": "AdelaideMetroPortfolio/1.0"},
    )
    with urlopen(request, timeout=8) as response:
        feed = gtfs.FeedMessage.FromString(response.read())
    if not feed.IsInitialized():
        raise ValueError("GTFS feed is missing required fields.")
    if feed.header.incrementality == gtfs.FeedHeader.DIFFERENTIAL:
        raise ValueError("Expected a full GTFS feed snapshot.")
    return feed


def sample_feeds():
    """Generate two synthetic Adelaide-area rows without connecting to the feed."""
    trips = gtfs.FeedMessage()
    vehicles = gtfs.FeedMessage()
    for feed in (trips, vehicles):
        feed.header.gtfs_realtime_version = "2.0"
        feed.header.timestamp = 1764547200

    for i, (lat, lon, delay) in enumerate(((-34.921, 138.596, 0), (-34.936, 138.601, 180)), 1):
        trip_id = f"DEMO-{i}"
        update = trips.entity.add(id=trip_id).trip_update
        update.trip.trip_id = trip_id
        update.trip.route_id = f"DEMO-ROUTE-{i}"
        update.timestamp = trips.header.timestamp
        stop = update.stop_time_update.add(stop_id=f"DEMO-STOP-{i}")
        stop.arrival.delay = delay

        vehicle = vehicles.entity.add(id=trip_id).vehicle
        vehicle.trip.trip_id = trip_id
        vehicle.position.latitude = lat
        vehicle.position.longitude = lon

    return trips, vehicles


def create_app(fetch=fetch_feed, *, demo=False, clock=monotonic, refresh_seconds=60):
    app = Flask(__name__)
    lock = Lock()
    rows = None
    refreshed_at = None
    source_timestamp = None
    next_attempt = float("-inf")
    stale = False

    def snapshot():
        nonlocal rows, refreshed_at, source_timestamp, next_attempt, stale
        with lock:
            if clock() >= next_attempt:
                try:
                    trips, vehicles = sample_feeds() if demo else (
                        fetch("trip_updates"), fetch("vehicle_positions")
                    )
                    updated_rows = merge_updates(trips, vehicles)
                except (OSError, ValueError, DecodeError):
                    stale = rows is not None
                    app.logger.warning("Adelaide Metro feeds could not be refreshed.")
                else:
                    rows = updated_rows
                    refreshed_at = datetime.now(timezone.utc).isoformat()
                    source_timestamp = optional_field(trips.header, "timestamp")
                    stale = False
                finally:
                    next_attempt = clock() + refresh_seconds
            return rows, refreshed_at, source_timestamp, stale

    @app.get("/data")
    def data():
        current, _, _, is_stale = snapshot()
        if current is None:
            return jsonify(error="No snapshot is available yet. Check /status."), 503
        return jsonify(current), 200, {
            "Cache-Control": "no-store",
            "X-Data-Mode": "demo" if demo else "live",
            "X-Data-Stale": str(is_stale).lower(),
        }

    @app.get("/status")
    def status():
        current, updated_at, timestamp, is_stale = snapshot()
        return jsonify(
            mode="demo" if demo else "live",
            status="unavailable" if current is None else ("stale" if is_stale else "ok"),
            stop_update_rows=len(current) if current is not None else 0,
            refreshed_at_utc=updated_at,
            feed_timestamp_unix_seconds=timestamp,
            refresh_seconds=refresh_seconds,
            source="Synthetic demo data" if demo else ATTRIBUTION,
        ), 503 if current is None else 200

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve Adelaide Metro GTFS stop updates for Power BI.")
    parser.add_argument("--demo", action="store_true", help="Use synthetic data without internet access.")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    create_app(demo=args.demo).run(host="127.0.0.1", port=args.port)
