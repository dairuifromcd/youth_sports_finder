"""Full offline entry admission and evidence preparation probes."""
import datetime as dt
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.v2 import pilot_onboard as pilot
from scripts.v2 import pilot_evidence
from scripts.v2 import pilot_readiness as readiness
from scripts.v2 import semantic_api as api
from scripts.v2 import semantic_shadow as shadow
from combine import check_official_entries

DATE = dt.date(2026, 12, 6)
BASE = "https://association.example"
OWN_WEBSITE = "https://sports.example/alpha"
OTHER_WEBSITE = "https://sports.example/beta"
OWN_FACEBOOK = "https://www.facebook.com/AlphaBasketball"
OTHER_FACEBOOK = "https://www.facebook.com/BetaBasketball"
REGISTRATION = "https://registration.example/form?organisationId=other"


def source(slug, url, body):
    return {"id": slug, "url": url, "body": body, "sha256": api.digest(body.encode()),
            "checkedAt": DATE.isoformat() + "T09:00:00+00:00", "access": "accessible", "bodyRead": True}


class PilotOnboardTests(unittest.TestCase):
    def sample(self):
        profile_url = BASE + "/club/alpha/"
        directory = source("directory", BASE + "/clubs/",
                           '<main><h2>Clubs</h2><a href="/club/alpha/">Alpha Basketball</a></main>')
        profile = source("alpha", profile_url, f"""<main><h1>Alpha Basketball</h1><h2>Training</h2>
<p>Les équipes s’entraînent. Alpha ordinary teams train at Alpha School.</p>
<h2>Club Contacts</h2><a href="{OWN_WEBSITE}">Website</a>
<a href="{OTHER_WEBSITE}">Website</a>
<a href="{OWN_FACEBOOK}">Facebook</a><a href="{OTHER_FACEBOOK}">Facebook</a>
<a href="{REGISTRATION}">Registration</a></main>""")
        cfg = {"associationId": "association", "directoryUrl": directory["url"], "directoryHeading": "Clubs",
               "evaluationDate": DATE.isoformat(), "profilePrefix": "/club/", "contactHeadings": ["Club Contacts"],
               "trainingHeadings": ["Training"], "researchOnlyHosts": ["registration.example"],
               "reviewedProfileEntries": {"alpha": [
                   {"type": "website", "url": OWN_WEBSITE, "sourceSha256": profile["sha256"]},
                   {"type": "facebook_page", "url": OWN_FACEBOOK, "sourceSha256": profile["sha256"]}]}}
        return cfg, directory, profile

    def run_admission(self, cfg, directory, profile):
        with patch.object(pilot, "capture", side_effect=[directory, profile]):
            batch, trusted = pilot.prepare(cfg)
        with patch.object(api, "invoke", side_effect=AssertionError("unexpected network")):
            result = shadow.run(batch, trusted, DATE)
        return batch, trusted, result["cases"][0]

    def test_wrong_destinations_on_same_host_and_generic_facebook_label_go_to_review(self):
        cfg, directory, profile = self.sample()
        _, _, result = self.run_admission(cfg, directory, profile)
        entries = {entry["url"]: entry for entry in result["entries"]}
        for url in (OTHER_WEBSITE, OTHER_FACEBOOK):
            self.assertEqual(entries[url]["result"], "review")
            self.assertEqual(entries[url]["attribution"], "unconfirmed")
        for url in (OWN_WEBSITE, OWN_FACEBOOK):
            self.assertEqual(entries[url]["result"], "would_accept")
            self.assertFalse(entries[url]["bodyRead"])
        self.assertEqual(entries[profile["url"]]["entryType"], "association_profile")
        self.assertEqual(entries[profile["url"]]["result"], "would_accept")
        self.assertNotIn(REGISTRATION, entries)

    def test_stale_profile_approval_goes_to_review(self):
        cfg, directory, profile = self.sample()
        changed = source("alpha", profile["url"], profile["body"].replace("Alpha School", "New School"))
        _, _, row = self.run_admission(cfg, directory, changed)
        entries = {entry["url"]: entry for entry in row["entries"]}
        self.assertEqual(entries[OWN_FACEBOOK]["result"], "review")
        self.assertEqual(entries[OWN_WEBSITE]["result"], "review")
        self.assertEqual(entries[profile["url"]]["result"], "would_accept")

    def test_review_packets_have_original_byte_spans_and_no_trusted_training_claims(self):
        cfg, directory, profile = self.sample()
        batch, trusted, row = self.run_admission(cfg, directory, profile)
        self.assertEqual(row["gateRecords"], [])
        packet = pilot.review_packet(batch, trusted, cfg)["cases"][0]
        reference = packet["trainingCandidates"][0]["reference"]
        self.assertEqual(packet["status"], "review_only")
        self.assertEqual(len(packet["linkCandidates"]), 5)
        start, end = reference["span"]
        excerpt = profile["body"].encode()[start:end]
        self.assertIn("équipes".encode(), excerpt)
        self.assertEqual(reference["sourceSha256"], profile["sha256"])
        self.assertEqual(reference["contextSha256"], api.digest(excerpt))
        self.assertNotIn("quote", reference)
        self.assertNotIn("finding", packet["trainingCandidates"][0])
        self.assertNotIn("evidence", packet)
        self.assertEqual(row["training"], [])

    def test_legacy_contact_and_registration_no_longer_match_entry_contract(self):
        for kind in ("contact", "registration"):
            answer = {"status": "ok", "claims": [{"kind": "entry", "link": "entry-2",
                                                 "entryType": kind, "attribution": "supported"}]}
            envelope, rows, rejects = shadow.valid_claims(answer)
            self.assertEqual(envelope, "partial")
            self.assertEqual(rows, [])
            self.assertEqual(rejects[0]["reason"], "schema_claim")

    def test_separate_training_reference_and_original_capture_pass_real_gate(self):
        cfg, directory, profile = self.sample()
        reference = {"alpha": [{"venueId": "alpha-school", "sourceLiteral": "Alpha School"}]}
        (api.ROOT / "output").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=api.ROOT / "output") as folder:
            private = Path(folder)
            captures = private / "captures"
            captures.mkdir()
            for record in (directory, profile):
                (captures / (record["id"] + ".html")).write_bytes(record["body"].encode())
            with patch.object(pilot, "capture", side_effect=[directory, profile]), patch.object(pilot_evidence, "PRIVATE", private):
                manifest, result, restrictions = pilot_evidence.gate(cfg, reference)
            self.assertEqual(result["counts"]["would_accept"], 1)
            self.assertEqual(restrictions, {"alpha": None})
            self.assertEqual({row["kind"] for row in manifest["evidence"]}, {"affiliation", "eligibility", "training"})
            (captures / "alpha.html").write_bytes(b"changed original capture")
            with patch.object(pilot, "capture", side_effect=[directory, profile]), patch.object(pilot_evidence, "PRIVATE", private):
                _, result, _ = pilot_evidence.gate(cfg, reference)
            self.assertEqual(result["counts"]["would_accept"], 0)

    def test_p3_api_configuration_retains_separate_history_and_limits(self):
        p3 = api.Settings(max_tokens=8192, timeout=90, profile="p3")
        self.assertEqual((p3.model, p3.thinking, p3.effort, p3.retries), ("deepseek-flash", True, "high", 1))
        p3_path, p3_requests, p3_budget = p3.budget()
        old_path, old_requests, old_budget = api.Settings().budget()
        self.assertNotEqual(p3_path, old_path)
        self.assertEqual((p3_requests, p3_budget, old_requests, old_budget), (100, 1.0, 60, 0.50))

    def test_projection_accepts_minimized_current_entries_and_rejects_legacy_or_nested_metadata(self):
        check_official_entries([{"type": "facebook_page", "url": OWN_FACEBOOK},
                                {"type": "website", "url": OWN_WEBSITE}])
        for invalid in (
            {"type": "registration", "url": REGISTRATION},
            {"type": "contact", "url": OWN_WEBSITE},
            {"type": "website", "url": OWN_WEBSITE, "body": "source body"},
            {"type": "facebook_page", "url": "https://www.facebook.com/share/id"},
            {"type": "facebook_group", "url": "https://www.facebook.com/groups/id/posts/123"},
            {"type": "facebook_page", "url": "https://www.facebook.com/events/123"},
            {"type": "facebook_page", "url": "https://www.facebook.com/watch/"},
            {"type": "facebook_page", "url": OWN_FACEBOOK + "/posts/123"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_official_entries([invalid])
            if invalid["type"].startswith("facebook_"):
                self.assertFalse(shadow.official_entry_type(invalid["url"], invalid["type"]))

    def test_projection_holds_nonlicensed_coordinate_candidates(self):
        record = {"point": [153.12, -27.67], "layer": 9, "address": "School Drive",
                  "addressSource": BASE, "coordinateSource": BASE, "checkedOn": DATE.isoformat(), "code": "5590"}
        unlicensed = readiness.venue_projection("campus", "School", record)
        self.assertIsNone(unlicensed["coordinates"])
        self.assertEqual(unlicensed["geocodingStatus"], "coordinate_rights_pending")
        licensed = readiness.venue_projection("campus", "School", {**record, "layer": 5})
        self.assertEqual(licensed["coordinates"]["precision"], "school_campus")
        self.assertEqual(licensed["coordinates"]["licence"], "CC BY 4.0")


if __name__ == "__main__":
    unittest.main()
