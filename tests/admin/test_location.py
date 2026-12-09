import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/admin"), str(ROOT / "scripts/v2")]
import location


class FakeCollector:
    def __init__(self, payload, *, redirect=None):
        self.calls = []
        self.payload = payload
        self.redirect = redirect

    def fetch(self, target, hosts):
        self.calls.append((target, hosts))
        return 200, {}, json.dumps(self.payload).encode(), self.redirect or target


class VerifiedLocationTests(unittest.TestCase):
    def setUp(self):
        self.venue = {"id": "hall", "name": "Fixture Hall", "address": "", "coordinates": None,
                      "geocodingStatus": "pending_location"}
        self.proof = {"sourceUrl": "https://fixture.example.test/training",
                      "quote": "Junior teams train at Fixture Hall: 12 Example Street, Brisbane QLD 4000."}
        self.point_response = {"geometryType": "esriGeometryPoint", "spatialReference": {"wkid": 4326},
                               "features": [{"attributes": {"address": "12 Example St Brisbane QLD",
                                                            "address_pid": 123, "lotplan": "1RP123",
                                                            "geocode_type": "PC"},
                                             "geometry": {"x": 153.02, "y": -27.47}}]}

    def test_unverified_and_ambiguous_venue_addresses_never_trigger_lookup(self):
        collector = FakeCollector(self.point_response)
        for evidence in (None, {**self.proof, "quote": "Teams train at Fixture Hall. Office: 12 Example Street, Brisbane QLD 4000"},
                         {**self.proof, "quote": self.proof["quote"] + " Fixture Hall: 23 Other Road, Brisbane QLD 4000."}):
            with self.subTest(evidence=evidence):
                self.assertEqual(location.resolve(self.venue, {}, evidence=evidence, collector=collector), self.venue)
        self.assertEqual(collector.calls, [])

    def test_exact_qscf_point_can_follow_bound_training_address(self):
        collector = FakeCollector(self.point_response)
        venue = location.resolve(self.venue, {}, evidence=self.proof, collector=collector)
        self.assertEqual(venue["coordinates"]["longitude"], 153.02)
        self.assertEqual(venue["addressSourceUrl"], self.proof["sourceUrl"])
        self.assertEqual(venue["coordinates"]["precision"], "property")
        self.assertEqual(len(collector.calls), 1)
        target, hosts = collector.calls[0]
        self.assertEqual(hosts, {"spatial-gis.information.qld.gov.au"})
        self.assertEqual(parse_qs(urlsplit(target).query)["outSR"], ["4326"])

    def test_failed_coordinate_lookup_preserves_address_without_marker(self):
        for collector in (None, FakeCollector({}),
                          FakeCollector(self.point_response, redirect="https://different.example.test/")):
            with self.subTest(collector=collector):
                venue = location.resolve(self.venue, {}, evidence=self.proof, collector=collector)
                self.assertEqual(venue["address"], "12 Example Street, Brisbane QLD 4000")
                self.assertIsNone(venue["coordinates"])
                self.assertEqual(venue["geocodingStatus"], "coordinate_unresolved")

    def test_reuse_requires_unique_name_and_exact_bound_address(self):
        old = location.resolve(self.venue, {}, evidence=self.proof,
                               collector=FakeCollector(self.point_response))
        old["id"] = "old"
        collector = FakeCollector({})
        self.assertEqual(location.resolve(self.venue, {"venues": [old]}, evidence=self.proof,
                                          collector=collector)["coordinates"], old["coordinates"])
        self.assertEqual(collector.calls, [])
        duplicate = {**old, "id": "duplicate"}
        result = location.resolve(self.venue, {"venues": [old, duplicate]}, evidence=self.proof)
        self.assertIsNone(result["coordinates"])

    def test_existing_school_adapter_requires_matching_address_and_explicit_wgs84(self):
        school = {**self.venue, "name": "Runcorn SHS Stadium"}
        evidence = {**self.proof, "quote": "Runcorn SHS Stadium: 132 Hill Road, Runcorn QLD 4113"}
        response = {"spatialReference": {"wkid": 4326}, "features": [{
            "attributes": {"centre_name": "Runcorn SHS", "centre_code": "2167"},
            "geometry": {"x": 153.05, "y": -27.61},
        }]}
        collector = FakeCollector(response)
        result = location.resolve(school, {}, evidence=evidence, collector=collector)
        self.assertEqual(result["coordinates"]["precision"], "school_campus")
        self.assertEqual(len(collector.calls), 1)
        response["spatialReference"]["wkid"] = 7844
        self.assertIsNone(location.resolve(school, {}, evidence=evidence,
                                           collector=FakeCollector(response))["coordinates"])


if __name__ == "__main__":
    unittest.main()
