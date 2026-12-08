"""Offline regressions for human decisions bound to captured sources."""
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/admin"), str(ROOT / "scripts/v2")]
import review

CHECKED = "2026-01-01T13:00:00+10:00"
CLUB = {"id": "club-1", "associationId": "association-1", "name": "Fixture Juniors"}
SOURCE = "https://association.example.org/clubs"


def capture(text, url=SOURCE):
    return {"text": text, "sha256": review.semantic_api.digest(text.encode()), "url": url, "checkedAt": CHECKED}


def request(item, decision="confirmed"):
    return {"id": item["id"], "evidenceHash": item["evidenceHash"],
            "decision": decision, "note": "Synthetic independent reviewer read the excerpt."}


def item_for(fragment, value, **case):
    return review.make_item(capture(fragment), {"club": CLUB, "fragment": fragment, **case},
                            {"id": CLUB["id"], "group": "clubs", "action": "upsert", "value": value})


class ReviewTests(unittest.TestCase):
    def test_semantic_transfer_is_exact_and_stages_no_data(self):
        excerpt = "Fixture Juniors teams train every week."
        item = review.make_transfer_item(capture(excerpt + "\nAn unrelated paragraph."), CLUB, excerpt)
        shown = item["facts"]["case"]["sources"][0]
        self.assertEqual(shown["body"], excerpt)
        self.assertEqual(review.decide(item, request(item))["candidates"], [])
        contact = "Contact user@example.test about juniors."
        with self.assertRaisesRegex(ValueError, "cannot be transferred"):
            review.make_transfer_item(capture(contact), CLUB, contact)

    def test_only_explicit_end_stages_historical_status(self):
        venue = {"id": "venue-1", "name": "Fixture Hall"}
        relation = {"id": "relation-1", "checkedAt": CHECKED}
        neutral = "Fixture Juniors train at Fixture Hall."
        with self.assertRaisesRegex(ValueError, "No explicit"):
            review.make_inactive_item(capture(neutral), CLUB, relation, venue, neutral)
        ended = "Fixture Juniors no longer train at Fixture Hall."
        item = review.make_inactive_item(capture(ended), CLUB, relation, venue, ended)
        self.assertEqual(review.decide(item, request(item, "rejected"))["candidates"], [])
        self.assertEqual(review.decide(item, request(item))["candidates"][-1]["value"]["evidenceStatus"],
                         "historical")

    def test_reject_confirm_replay_and_changes_bound(self):
        fragment = '<a href="https://club.example.org">Fixture Juniors</a>'
        item = item_for(fragment, {**CLUB, "sourceUrl": SOURCE, "checkedAt": CHECKED}, kind="affiliation")
        self.assertEqual(review.decide(item, request(item, "rejected"))["candidates"], [])
        self.assertEqual(review.decide(item, request(item))["candidates"][0]["value"]["name"], CLUB["name"])
        item["facts"]["changes"][0]["value"]["name"] = "Somebody Else"
        with self.assertRaisesRegex(ValueError, "binding changed"):
            review.decide(item, request(item))

        fixed = item_for(fragment, {**CLUB, "sourceUrl": SOURCE, "checkedAt": CHECKED}, kind="affiliation")
        fixed["status"] = "confirmed"
        with self.assertRaisesRegex(ValueError, "already been reviewed"):
            review.decide(fixed, request(fixed))

    def test_entry_requires_exact_bound_href(self):
        link = "https://www.facebook.com/profile.php?id=123"
        fragment = f'<a href="{link}">Fixture Juniors Facebook</a>'
        value = {"officialEntries": [{"type": "facebook_page", "url": link}]}
        item = item_for(fragment, value, kind="official_entry", url=link)
        self.assertTrue(review.decide(item, request(item))["candidates"])
        with self.assertRaisesRegex(ValueError, "not bound"):
            item_for(fragment, {"officialEntries": [{"type": "facebook_page",
                     "url": link.replace("123", "456")}]}, kind="official_entry", url=link.replace("123", "456"))

    def test_source_version_and_duplicate_quote_are_rejected(self):
        item = capture("Fixture Juniors")
        item["text"] += " revised"
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            review.evidence_excerpt(item, "Fixture Juniors")
        with self.assertRaisesRegex(ValueError, "absent or ambiguous"):
            review.evidence_excerpt(capture("Fixture Juniors and Fixture Juniors"), "Fixture Juniors")

    def test_training_confirmation_requires_claim_gate_and_never_adds_coordinates(self):
        case = {"club": CLUB, "venueId": "fixture-hall", "venueName": "Fixture Community Hall"}
        messages = {
            "affiliation": "The Association affiliates Fixture Juniors.",
            "eligibility": "Fixture Juniors fields junior basketball teams.",
            "training": "Fixture Juniors teams train at Fixture Community Hall.",
        }
        scratch = ROOT / "output"
        scratch.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=scratch) as scratch_dir:
            root = Path(scratch_dir)
            sources = {}
            for kind, text in messages.items():
                (root / kind).write_text(text, encoding="utf-8")
                sources[kind] = {"capture": capture(text), "fragment": text,
                                 "bodyPath": kind, "authority": "official_association"}
            item = review.make_training_item(sources, case)
            with self.assertRaisesRegex(ValueError, "capture store"):
                review.decide(item, request(item))
            decision = review.decide(item, request(item), evidence_dir=root)
            self.assertTrue(decision["claimGateDecisionKey"])
            venue = next(row["value"] for row in decision["candidates"] if row["group"] == "venues")
            self.assertNotIn("coordinates", venue)
            self.assertEqual(venue["geocodingStatus"], "unmatched")
            (root / "training").write_text("Fixture Juniors no longer train there.", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Claim Gate"):
                review.decide(item, request(item), evidence_dir=root)


if __name__ == "__main__":
    unittest.main()
