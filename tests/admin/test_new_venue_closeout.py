"""M2 regression: new venue, evidence review, location and durable map projection.

Only the public source acquisition and official location HTTP response are mocked.
No real network, paid requests or formal data changes.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/admin"))
import server
from store import Store
from scripts.admin import live_collect
import live_collect as location_transport


class NewVenueCloseoutTests(unittest.TestCase):
    def test_address_split_only_for_complete_labelled_address(self):
        source = "https://closeout.example.test/training"
        name = "Closeout Fixture Sports Centre"
        for value in (name, name + ": Brisbane QLD 4000",
                      name + ": 12 Example Street, Brisbane QLD 4000 or other venue"):
            self.assertEqual(server.automation.training_venue_name(value, source), value)
        self.assertEqual(server.automation.training_venue_name(
            name + ": 12 Example Street, Brisbane QLD 4000", source), name)

    def test_new_venue_review_location_and_restart(self):
        association = {"id": "association-closeout-fixture", "name": "Closeout Fixture Basketball",
                       "sourceUrl": "https://closeout.example.test/", "checkedAt": "2026-12-08T12:00:00+10:00"}
        club = "Closeout Fixture Juniors"
        endpoint = association["sourceUrl"] + "club/fixture-juniors/"
        directory_url = association["sourceUrl"] + "clubs/"
        fragment = live_collect.anchor_fragment(club, endpoint)
        venue_name = "Closeout Fixture Sports Centre"
        address = "12 Example Street, Brisbane QLD 4000"

        def capture(url, value, authority, **extra):
            return {"url": url, "text": value, "sha256": hashlib.sha256(value.encode()).hexdigest(),
                    "checkedAt": association["checkedAt"], "type": "html", "authority": authority, **extra}

        directory = capture(directory_url, "Affiliated Junior Clubs\n" + fragment, "official_association")
        profile = capture(endpoint, club + " - " + association["name"] + "\nWeekly Training Days\n"
                          + club + " hosts weekly training sessions at various venues.\n"
                          + f"U10s-U14s: {venue_name}: {address}", "official_club", clubName=club)
        captured = {"association": association, "sources": [directory, profile],
                    "clubLinks": [{"name": club, "url": endpoint, "sourceUrl": directory_url,
                                   "sourceSha256": directory["sha256"], "fragment": fragment}]}
        point_response = {"geometryType": "esriGeometryPoint", "spatialReference": {"wkid": 4326},
                          "features": [{"attributes": {"address": "12 Example St Brisbane QLD",
                                                      "address_pid": 123, "lotplan": "1RP123", "geocode_type": "PC"},
                                        "geometry": {"x": 153.02, "y": -27.47}}]}

        for response in (point_response, {}):
            with self.subTest(location_available=bool(response)):
                slot = uuid.uuid4().hex
                store = Store("live", slot)
                try:
                    admin = server.Admin(store)
                    before = admin.state["outputs"]["summary.json"]["mapMarkerCount"]
                    with patch.object(live_collect, "collect", return_value=captured):
                        job_id = admin.mutate("/api/run", {
                            "target": association["name"], "operation": "new", "scope": "full",
                            "collectPublic": True, "authorize": False, "budget": 0})["id"]
                        admin.worker.join(10)
                        self.assertFalse(admin.worker.is_alive())
                    job = admin.state["jobs"][0]
                    self.assertEqual(job["semanticRequests"], 0)
                    matching = [item for item in admin.state["review"]
                                if item.get("facts", {}).get("kind") == "training"]
                    self.assertEqual(len(matching), 1, [row.get("reason") for row in admin.state["review"]])
                    item = matching[0]
                    pending_venue = next(row["value"] for row in item["facts"]["changes"]
                                         if row["group"] == "venues")
                    self.assertEqual(pending_venue["name"], venue_name)
                    self.assertEqual(admin.state["outputs"]["summary.json"]["mapMarkerCount"], before)
                    self.assertFalse(any(row["id"] == pending_venue["id"] for row in admin.state["baseline"]["venues"]))
                    with patch.object(location_transport.LiveCollector, "fetch",
                                      side_effect=lambda target, hosts: (200, {}, json.dumps(response).encode(), target)) as fetch:
                        admin.mutate("/api/review", {"jobId": job_id, "id": item["id"], "evidenceHash": item["evidenceHash"],
                                                    "decision": "confirmed", "note": "Independent synthetic fixture review."})
                    self.assertEqual(fetch.call_count, 1)
                    restarted = server.Admin(store)
                    venue = next(row for row in restarted.state["baseline"]["venues"] if row["id"] == pending_venue["id"])
                    self.assertEqual(venue["name"], venue_name)
                    self.assertEqual(venue["address"], address)
                    self.assertEqual(bool(venue.get("coordinates")), bool(response))
                    saved_club = next(row for row in restarted.state["baseline"]["clubs"] if row["name"] == club)
                    self.assertIsNone(saved_club.get("eligibilityNote"))
                    self.assertEqual(restarted.state["outputs"]["summary.json"]["mapMarkerCount"], before + bool(response))
                    features = [row for row in restarted.state["outputs"]["venues.geojson"]["features"]
                                if row["id"] == venue["id"]]
                    self.assertEqual(len(features), int(bool(response)))
                    if response:
                        self.assertEqual(features[0]["geometry"]["coordinates"], [153.02, -27.47])
                        self.assertEqual(features[0]["properties"]["precision"], "property")
                        self.assertEqual(features[0]["properties"]["licence"], "CC BY 4.0")
                    self.assertTrue(any(row["venueId"] == venue["id"] and row["evidenceStatus"] == "confirmed_regular"
                                        for row in restarted.state["baseline"]["clubVenues"]))
                finally:
                    store.close()
                    shutil.rmtree(store.path)


if __name__ == "__main__":
    unittest.main()
