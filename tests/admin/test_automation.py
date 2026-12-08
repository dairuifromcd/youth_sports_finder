"""Offline runner acceptance with synthetic records and the approved input manifest."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.admin import automation


class OfflineAutomationTests(unittest.TestCase):
    def setUp(self):
        self.storage = tempfile.TemporaryDirectory(dir=automation.combine.ROOT / "output")
        self.addCleanup(self.storage.cleanup)
        self.private = Path(self.storage.name)
        self.baseline = {group: [] for group in automation.combine.GROUPS}
        self.baseline["summary"] = {"checkedAt": automation.CHECKED_AT}
        self.log = []
        no_network = patch("socket.socket.connect", side_effect=AssertionError("Unexpected network request"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def run_job(self, **options):
        request = {"mode": "test", "target": "Synthetic Basketball", **options}
        return automation.run(request, self.baseline, lambda: False, self.log.append, private_dir=self.private)

    def accept_fixture(self, result):
        for operation in result["candidates"]:
            self.baseline[operation["group"]].append(operation["value"])
        automation.combine.validate(self.baseline)

    def test_establish_association_and_update_same_ids(self):
        result = self.run_job()
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["semanticRequests"], 0)
        self.assertEqual(result["estimatedCostUsd"], 0)
        self.assertEqual(result["simulatedRequests"], 1)
        self.assertEqual(len(result["candidates"]), 5)
        self.assertEqual(len(self.log), 2)
        self.accept_fixture(result)
        self.assertEqual(self.run_job()["candidates"], [])
        source = self.baseline["associations"][0]["sourceUrl"]
        updated = self.run_job(target=source, scope="clubs", scenario="alternate")
        self.assertEqual(len(updated["candidates"]), 1)
        club, = updated["candidates"]
        self.assertEqual(club["group"], "clubs")
        self.assertEqual(club["id"], self.baseline["clubs"][0]["id"])
        self.assertIn("updated-club", club["value"]["officialEntries"][0]["url"])
        self.assertEqual(club["before"], self.baseline["clubs"][0])
        venues = self.run_job(target=source, scope="venues", scenario="alternate")
        self.assertEqual([item["group"] for item in venues["candidates"]], ["venues"])

    def test_accepts_official_url_and_validates_map(self):
        result = self.run_job(target="https://fixture.example.test")
        self.accept_fixture(result)
        snapshot = automation.combine.combine([self.baseline])
        self.assertEqual(snapshot["summary.json"]["confirmedRelationships"], 1)
        self.assertEqual(snapshot["summary.json"]["mapMarkerCount"], 1)
        self.assertEqual(snapshot["venues.geojson"]["features"][0]["geometry"]["coordinates"], [153.02, -27.47])

    def test_review_and_budget_and_failure_are_observable(self):
        partial = self.run_job(scenario="partial")
        self.assertEqual(partial["status"], "partial")
        self.assertTrue(partial["candidates"])
        self.assertIn("unclear", partial["review"][0]["reason"])
        for options, expected in [
            ({"budget": 0}, "budget_exhausted"),
            ({"scenario": "failed"}, "failed"),
            ({"scope": "venues"}, "review_required"),
        ]:
            result = self.run_job(**options)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["candidates"], [])
            self.assertTrue(result["review"])

    def test_manual_only_association_can_be_targeted_without_public_source(self):
        manual = [{"id": "owner-id", "name": "Owner Verified Association", "checkedAt": "2026-01-01"}]
        by_id = self.run_job(target="owner-id", targetAssociations=manual)
        batch = self.run_job(batch=True, targetAssociations=manual)
        self.assertEqual(by_id["candidates"], batch["candidates"])
        self.assertEqual(by_id["candidates"][0]["id"], "owner-id")

    def test_cancellation_discards_work_in_progress(self):
        checks = iter((False, True))
        result = automation.run({"mode": "test", "target": "Cancel Test"}, self.baseline,
                                lambda: next(checks), self.log.append, private_dir=self.private)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(result["candidates"], [])

    def test_real_replay_avoids_regressing_approved_data(self):
        baseline = json.loads((automation.combine.ROOT / "public/data/v2/combined/pilot.json").read_bytes())
        initial = copy.deepcopy(baseline)
        self.baseline = baseline
        result = self.run_job(mode="real", batch=True, authorizeNetwork=True)
        self.assertEqual(result["requestedBudgetUsd"], 5)
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["semanticRequests"], 0)
        self.assertEqual(result["candidates"], [])
        self.assertEqual(len(result["review"]), 5)
        self.assertEqual(initial, baseline)
        self.assertEqual(list(self.private.iterdir()), [])

    def test_real_reviewed_source_packet_emits_only_independently_bound_directory(self):
        name, aid, cid = "Synthetic Basketball", "packet-association", "packet-club"
        checked = "2026-01-01T12:00:00+10:00"
        url = "https://packet.example.test/directory"
        body = "<h1>Official directory</h1><p>Packet Juniors</p>"
        body_hash = automation.sha256(body.encode()).hexdigest()
        key = automation.sha256(automation.label(name).encode()).hexdigest()
        intake = self.private / "automation-intake" / key
        intake.mkdir(parents=True)
        packet = {"schemaVersion": 1, "association": {
            "id": aid, "name": name, "sourceUrl": url, "checkedAt": checked,
        }, "batch": {"schemaVersion": 1, "cases": [{
            "id": "packet", "club": {"id": cid, "name": "Packet Juniors", "associationId": aid},
            "analyze": True, "links": [], "sources": [{
                "id": "directory", "body": body, "checkedAt": checked, "sha256": body_hash,
                "url": url, "access": "accessible", "bodyRead": True,
            }],
        }]}, "reviews": {"packet": {"directory": {
            "source": "directory", "sourceSha256": body_hash, "quote": "<p>Packet Juniors</p>",
            "associationId": aid, "clubId": cid, "clubName": "Packet Juniors",
        }}}}
        (intake / "packet.json").write_text(json.dumps(packet))
        result = self.run_job(mode="real", scope="clubs", authorizeNetwork=True)
        self.assertEqual(result["status"], "partial")  # No per-context transfer approval.
        self.assertEqual(result["semanticRequests"], 0)
        self.assertEqual([row["group"] for row in result["candidates"]], ["associations", "clubs"])
        self.assertIn("transfer_not_approved", result["review"][0]["reason"])
        shadow = automation.semantic_shadow
        as_of = automation.date.today()
        club, sources, links = shadow.load_case(packet["batch"]["cases"][0], as_of)
        packet["transfer"] = {"packet": {
            "basis": "synthetic", "review": "Test-only synthetic input",
            "contextHash": automation.semantic_api.fingerprint(shadow.context_for(club, sources, links, as_of)),
        }}
        (intake / "packet.json").write_text(json.dumps(packet))
        response = json.dumps({
            "model": "deepseek-flash",
            "usage": {"prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 100, "completion_tokens": 10},
            "choices": [{"finish_reason": "stop", "message": {"content": '{"status":"no_facts","claims":[]}'}}],
        })
        with patch.object(automation.semantic_api, "credential", return_value="synthetic"), patch.object(
            automation.semantic_api, "invoke", return_value=(200, None, 0.1, response)
        ) as invoke:
            denied = self.run_job(mode="real", scope="clubs", authorizeNetwork=True, budget=.00001)
            self.assertIn("budget_limit", denied["review"][0]["reason"])
            self.assertEqual(denied["semanticRequests"], 0)
            live = self.run_job(mode="real", scope="clubs", authorizeNetwork=True)
            self.assertEqual(live["semanticRequests"], 1, live)
            self.assertGreater(live["estimatedCostUsd"], 0)
            payload, _, timeout = invoke.call_args.args
            self.assertEqual(timeout, 90)
            self.assertEqual(payload["max_tokens"], 8192)
            self.assertEqual(payload["reasoning_effort"], "high")
            cached = self.run_job(mode="real", scope="clubs", authorizeNetwork=False)
            self.assertEqual(cached["semanticRequests"], 0)
            self.assertEqual(invoke.call_count, 1)
        self.assertEqual(len(list((self.private / "semantic-api").rglob("attempt-*.json"))), 1)
        self.accept_fixture(result)
        packet["reviews"]["packet"]["directory"]["sourceSha256"] = "invalid"
        (intake / "packet.json").write_text(json.dumps(packet))
        self.baseline["associations"].clear()
        result = self.run_job(mode="real", scope="clubs", authorizeNetwork=True)
        self.assertEqual(result["candidates"], [])

    def test_symlinked_fixture_capture_is_rejected(self):
        evidence = self.private / "fixture-evidence"
        evidence.mkdir()
        key = automation.sha256(automation.FIXTURE_SOURCE.encode()).hexdigest()
        local_test_file = self.private / "outside-cache.html"
        local_test_file.write_text(automation.FIXTURE_SOURCE)
        (evidence / (key + ".html")).symlink_to(local_test_file)
        with self.assertRaises(ValueError):
            self.run_job()

    def test_replaced_private_directory_cannot_redirect_fixture_writes(self):
        private = self.private / "test-private"
        private.mkdir()
        fake_real = self.private / "fake-real"
        fake_real.mkdir()
        moved = self.private / "moved-test-private"
        fd = os.open(private, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            private.rename(moved)
            private.symlink_to(fake_real)
            args = ({"mode": "test", "target": "Synthetic"}, self.baseline,
                    lambda: False, self.log.append)
            with self.assertRaises(OSError):
                automation.run(*args, private_dir=private)
            with self.assertRaises(ValueError):
                automation.run(*args, private_dir=private, private_fd=fd)
            self.assertEqual(list(fake_real.iterdir()), [])
            self.assertTrue((moved / "fixture-evidence").is_dir())
        finally:
            os.close(fd)

    def test_production_location_requires_gated_training_and_checked_cached_location(self):
        url = "https://packet.example.test"
        address = "10 Fixture Street, Brisbane QLD 4000"
        checked = "2026-01-01T12:00:00+10:00"
        directory = self.private / "location-cache"
        directory.mkdir()

        def capture(path, body):
            destination = url + path
            key = automation.sha256(destination.encode()).hexdigest()
            digest = automation.sha256(body.encode()).hexdigest()
            (directory / (key + ".json")).write_text(json.dumps({
                "url": destination, "html": body, "sha256": digest, "checkedAt": checked,
            }))
            return digest

        exact_address = capture("/address", "<p>Fixture Hall " + address + "</p>")
        exact_point = capture("/coordinates", json.dumps({"features": [{
            "attributes": {"name": "Fixture Hall"}, "geometry": {"x": 153.01, "y": -27.46},
        }], "spatialReference": {"wkid": 4326}}))
        record = {
            "version": 1, "venueId": "venue", "venueName": "Fixture Hall", "address": address,
            "suburb": "Brisbane", "state": "QLD", "postcode": "4000",
            "addressUrl": url + "/address", "addressSha256": exact_address,
            "identityTerms": ["Fixture Hall"], "resolutionReason": "Synthetic reviewed address",
            "coordinateUrl": url + "/coordinates", "coordinateSha256": exact_point,
            "identityFields": {"name": ["Fixture Hall"]},
            "sourceType": "verified_open_geospatial_fallback", "precision": "property",
            "source": "Fixture GIS", "attribution": "Synthetic source",
            "licence": "Synthetic", "licenceUrl": url + "/licence",
        }
        case = {"gateRecords": [{
            "decisionKey": "verified", "result": "would_accept", "associationId": "association",
            "clubId": "club", "venueId": "venue",
        }]}
        training = {
            "result": "would_accept", "decisionKey": "verified", "venue": "Fixture Hall",
            "address": address, "evidence": {"sourceUrl": url + "/training", "checkedAt": checked},
        }
        args = (case, training, {"id": "association"}, [record], automation.ReviewedLocationCache(directory))
        venue, evidence, relation = automation.training_rows(*args)
        self.assertEqual(venue["coordinates"]["latitude"], -27.46)
        self.assertEqual(relation["evidenceId"], evidence["id"])
        self.assertEqual(relation["evidenceStatus"], "confirmed_regular")
        capture("/address", "<p>Fixture Hall relocated</p>")
        unresolved, _, preserved = automation.training_rows(*args)
        self.assertIsNone(unresolved["coordinates"])
        self.assertEqual(unresolved["geocodingStatus"], "pending_location")
        self.assertEqual(preserved["evidenceStatus"], "confirmed_regular")
        training["address"] = None
        self.assertEqual(automation.training_rows(*args)[0]["address"], "")
        case["gateRecords"].clear()
        with self.assertRaisesRegex(ValueError, "Training evidence"):
            automation.training_rows(*args)

    def test_private_and_invalid_urls_are_rejected(self):
        for invalid in ("https://127.0.0.1/admin", "http://db.local", "https://user@example.test",
                        "file:///tmp/test", "http://169.254.169.254", "https://example.test?q=private"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_job(target=invalid)
