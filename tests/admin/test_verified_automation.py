"""Offline regression for scoped junior training and facts-only analysis."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/v2")]
from scripts.admin import automation, live_collect

ASSOCIATION = {"id": "association-example", "name": "Example Basketball",
               "sourceUrl": "https://association.example.test/", "checkedAt": "2026-12-08T12:00:00+10:00"}
CLUB = {"id": "club-example", "name": "Example Juniors", "associationId": ASSOCIATION["id"],
        "sourceUrl": "https://association.example.test/clubs/", "checkedAt": ASSOCIATION["checkedAt"],
        "website": "https://exampleclub.example.test/"}
VENUE = {"id": "venue-example", "name": "Example Sports Centre", "address": "42 Example Street"}
RELATION = {"id": "relation-example", "clubId": CLUB["id"], "venueId": VENUE["id"],
            "activityType": "regular_team_training", "evidenceStatus": "confirmed_regular",
            "sourceUrl": CLUB["sourceUrl"], "checkedAt": ASSOCIATION["checkedAt"]}
BLOCK = "Weekly Training Days\nExample Juniors hosts weekly training sessions at various venues.\nU10s-U14s: Example Sports Centre"


def capture(url, text, authority, **attrs):
    return {"url": url, "sha256": automation.sha256(text.encode()).hexdigest(), "text": text,
            "checkedAt": ASSOCIATION["checkedAt"], "type": "html", "authority": authority, **attrs}


class VerifiedAutomationTests(unittest.TestCase):
    def exercise(self, block=BLOCK, training_known=True):
        endpoint = "https://association.example.test/club/example-juniors/"
        fragment = live_collect.anchor_fragment(CLUB["name"], endpoint)
        directory = capture(CLUB["sourceUrl"], "Affiliated Junior Clubs\n" + fragment, "official_association")
        profile = capture(endpoint, "Example Juniors - Example Basketball\n" + block, "official_club",
                          clubName=CLUB["name"])
        collector = {
            "association": ASSOCIATION,
            "sources": [directory, profile],
            "clubLinks": [{"name": CLUB["name"], "url": endpoint, "sourceUrl": directory["url"],
                           "sourceSha256": directory["sha256"], "fragment": fragment}],
        }
        baseline = {"associations": [ASSOCIATION], "clubs": [CLUB], "venues": [VENUE],
                    "clubVenues": [RELATION] if training_known else []}
        request = {"target": ASSOCIATION["id"], "mode": "live", "scope": "full", "collectPublic": True,
                   "authorizeNetwork": True}
        output = ROOT / "output"
        output.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output) as directory, patch.object(
            live_collect, "collect", return_value=collector
        ):
            return automation.run(request, baseline, lambda: False, lambda _: None, private_dir=Path(directory))

    def test_known_training_is_gated_and_structured_packet_has_no_original_prose(self):
        result = self.exercise()
        self.assertEqual(result["status"], "completed")
        relation = next(row for row in result["candidates"] if row["group"] == "clubVenues")
        self.assertEqual(relation["id"], RELATION["id"])
        self.assertEqual(relation["value"]["venueId"], VENUE["id"])
        self.assertEqual(relation["proof"]["verification"], "deterministic_rule")
        links = next(row["value"]["officialEntries"] for row in result["candidates"] if row["group"] == "clubs")
        self.assertEqual({row["type"] for row in links}, {"association_profile", "website"})
        packet, = result["semanticFacts"]
        self.assertEqual(packet["facts"][-1]["venue"], VENUE["name"])
        self.assertNotIn("hosts weekly", json.dumps(packet))
        self.assertNotIn("U10s", json.dumps(packet))
        self.assertEqual(result["review"], [])

    def test_only_unambiguous_named_stop_notice_saves_historical_status(self):
        notice = "Training Update\nExample Juniors no longer trains at Example Sports Centre."
        result = self.exercise(notice)
        self.assertEqual([row["value"]["evidenceStatus"] for row in result["candidates"]
                          if row["group"] == "clubVenues"], ["historical"])
        ambiguous = self.exercise(notice + "\n" + BLOCK)
        self.assertFalse(any(row["group"] == "clubVenues" for row in ambiguous["candidates"]))
        self.assertTrue(any(row.get("facts", {}).get("kind") == "inactive_training" for row in ambiguous["review"]))

    def test_generic_or_unbound_facts_do_not_auto_confirm_training(self):
        cases = [("Another Club instead of named Club", BLOCK.replace(CLUB["name"], "Another Club"), True),
                 ("heading without junior group", BLOCK.replace("U10s-U14s:", "Senior teams:"), True),
                 ("venue unmatched", BLOCK, False),
                 ("unrelated intervening heading", BLOCK.replace("\nU10", "\nCompetition\nU10"), True)]
        for why, block, known in cases:
            with self.subTest(why=why):
                result = self.exercise(block, known)
                self.assertFalse(any(row["group"] == "clubVenues" for row in result["candidates"]))
                self.assertFalse(any(row["kind"] == "training" for row in result["semanticFacts"][0]["facts"]))


if __name__ == "__main__":
    unittest.main()
