import unittest

from adelaidemetro_liveanalytics import create_app, merge_updates, sample_feeds


class TransitTest(unittest.TestCase):
    def test_demo_distinguishes_zero_from_missing(self):
        client = create_app(demo=True).test_client()
        response = client.get("/data")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Data-Mode"], "demo")
        row = response.get_json()[0]
        self.assertEqual(row["arrival_delay"], 0)
        self.assertIsNone(row["departure_delay"])
        self.assertIsNone(row["speed"])
        self.assertEqual(client.get("/status").get_json()["stop_update_rows"], 2)

    def test_mismatched_or_ambiguous_trip_does_not_join(self):
        trips, vehicles = sample_feeds()
        first = trips.entity[0].trip_update
        first.trip.start_date = "20251201"
        vehicles.entity[0].vehicle.trip.start_date = "20251202"
        self.assertIsNone(merge_updates(trips, vehicles)[0]["latitude"])
        first.trip.ClearField("start_date")
        duplicate = vehicles.entity.add(id="duplicate")
        duplicate.vehicle.CopyFrom(vehicles.entity[0].vehicle)
        self.assertIsNone(merge_updates(trips, vehicles)[0]["latitude"])

    def test_failed_refresh_preserves_good_rows_then_recovers(self):
        now = 0
        failure = False
        trips, vehicles = sample_feeds()

        def fetch(dataset):
            if failure:
                raise OSError("offline")
            return trips if dataset == "trip_updates" else vehicles

        client = create_app(fetch, clock=lambda: now).test_client()
        initial = client.get("/data").get_json()
        failure = True
        now = 61
        failed = client.get("/data")
        self.assertEqual(failed.get_json(), initial)
        self.assertEqual(failed.headers["X-Data-Stale"], "true")
        self.assertEqual(client.get("/status").get_json()["status"], "stale")

        failure = False
        now = 122
        self.assertEqual(client.get("/status").get_json()["status"], "ok")

    def test_initial_fetch_failure_is_unavailable(self):
        def fetch(_):
            raise ValueError("corrupt feed")

        client = create_app(fetch).test_client()
        self.assertEqual(client.get("/data").status_code, 503)
        self.assertEqual(client.get("/status").status_code, 503)


if __name__ == "__main__":
    unittest.main()
