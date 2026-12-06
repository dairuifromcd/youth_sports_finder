import datetime as dt
import json
import unittest
from unittest.mock import patch

from scripts.v2 import semantic_api as api, semantic_shadow as shadow

DATE = dt.date(2026, 12, 6)
CHECKED = "2026-11-17T06:00:00+00:00"


def source(text, *, excerpt=None):
    return {
        "id": "official", "url": "https://district.example.test/clubs",
        "body": text, "excerpt": excerpt, "sha256": api.digest(text.encode()),
        "access": "accessible", "bodyRead": True, "checkedAt": CHECKED,
    }


def eligibility(quote, **changes):
    return {
        "kind": "eligibility", "source": "official", "quote": quote, "status": "eligible",
        "scope": "club", "minimumAge": None, "maximumAge": None, "studentsOnly": None,
        "restriction": None, **changes,
    }


def training(quote, venue, **changes):
    return {
        "kind": "training", "source": "official", "quote": quote, "venue": venue,
        "address": None, "activity": "regular", "relationship": "active",
        "subject": "target", "endsOn": None, **changes,
    }


class SemanticShadowTests(unittest.TestCase):
    def setUp(self):
        self.heading = "<h2>Reed Kites — affiliated Club</h2>"
        self.anchor = '<a href="https://www.facebook.com/groups/7367579813/">Group</a>'
        text = self.heading + self.anchor
        self.club = {"id": "reed", "name": "Reed Kites", "associationId": "district"}
        self.case = {"id": "reed", "club": self.club, "sources": [source(text)], "links": [{
            "id": "group", "source": "official", "url": "https://www.facebook.com/groups/7367579813/",
            "quote": self.anchor, "scope": "Reed Kites", "label": "Group",
            "access": "blocked", "bodyRead": False, "checkedAt": CHECKED, "targetCheckedAt": CHECKED,
            "method": "href",
        }], "analyze": False}
        _, _, observations = shadow.load_case(self.case, DATE)
        self.review = {"directory": {"source": "official", "sourceSha256": self.case["sources"][0]["sha256"],
                                    "clubId": "reed", "clubName": self.club["name"], "associationId": "district",
                                    "quote": self.heading},
                       "entries": {"group": {"observationHash": observations["group"]["observationHash"],
                                             "entryType": "facebook_group", "finding": "supported",
                                             "basis": "official_structure", "note": "Scoped association anchor"}}}

    def assess(self, claims=None):
        self.case["analyze"] = claims is not None
        answer = {"status": "ok", "claims": claims}
        with patch.object(api, "analyze", return_value=({"status": "cache_hit"}, answer)) as analyze:
            result = shadow.run({"schemaVersion": 1, "cases": [self.case]}, {"reed": self.review}, DATE)
        self.assertEqual(analyze.call_count, int(claims is not None))
        return result["cases"][0]

    def excerpt(self, text):
        row = source(self.heading + self.anchor + text, excerpt=text)
        self.case["sources"] = [row]
        self.review["directory"]["sourceSha256"] = row["sha256"]
        self.review["entries"] = {}

    def test_structured_directory_preserves_numeric_group_without_ai(self):
        row = self.assess()
        self.assertEqual(row["directory"]["result"], "would_accept")
        self.assertEqual(row["entries"][0]["result"], "would_accept")
        self.assertEqual(row["entries"][0]["access"], "blocked")
        self.assertFalse(row["entries"][0]["bodyRead"])
        self.assertEqual(row["entries"][0]["targetCheckedAt"], CHECKED)
        self.assertEqual(row["junior"]["juniorEligibility"], "unknown")

    def test_link_must_be_actual_url_and_bound_to_reviewed_observation(self):
        self.case["links"][0]["url"] = "https://www.facebook.com/groups/222/"
        row = self.assess([{"kind": "entry", "entryType": "facebook_group",
                            "link": "group", "attribution": "supported"}])
        self.assertEqual(row["entries"][0]["reason"], "unbound_url")
        self.assertEqual(row["invalid"][0]["reason"], "unbound_url")

    def test_partial_response_keeps_independent_claims_and_rejects_age_inconsistency(self):
        text = "Players must be 18 or older. Ordinary teams train at Jetty Hall."
        self.excerpt(text)
        row = self.assess([{"kind": "entry", "link": []},
                           eligibility("Players must be 18 or older.", minimumAge=18),
                           training("Ordinary teams train at Jetty Hall.", "Jetty Hall")])
        self.assertEqual(row["envelope"], "partial")
        self.assertEqual(row["invalid"][0]["reason"], "schema_claim")
        self.assertFalse(row["junior"]["candidates"][0]["consistent"])
        self.assertEqual(row["training"][0]["reason"], "training_junior_unconfirmed")

    def test_other_club_training_is_rejected_independently_of_junior(self):
        text = "Acorn Kites train at Topaz Court."
        self.excerpt(text)
        row = self.assess([training(text, "Topaz Court", subject="other")])
        self.assertEqual(row["training"][0]["reason"], "training_wrong_subject")

    def test_transfer_requires_matching_minimized_context(self):
        context = {"target": "Reed Kites", "sources": [], "links": []}
        approval = {"basis": "synthetic", "review": "fixture", "contextHash": api.fingerprint(context)}
        self.assertTrue(shadow.transfer_permitted(context, approval))
        self.assertFalse(shadow.transfer_permitted({**context, "target": "other"}, approval))
        sensitive = {**context, "target": "private-user@example.test"}
        self.assertFalse(shadow.transfer_permitted(sensitive, {**approval, "contextHash": api.fingerprint(sensitive)}))

    def test_model_mode_schema_and_private_context_are_bound_to_cache(self):
        context = {"target": "Reed Kites"}
        base, key = api.request_payload(context, {}, api.Settings(), "A")
        nonthinking, alternative = api.request_payload(context, {}, api.Settings(thinking=False), "A")
        self.assertNotEqual(key, alternative)
        self.assertNotEqual(key, api.request_payload(context, {}, api.Settings(), "B")[1])
        self.assertEqual(base["thinking"], {"type": "enabled"})
        self.assertEqual(nonthinking["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", nonthinking)
        self.assertEqual(base["response_format"], {"type": "json_object"})
        self.assertNotIn("tools", base)
        self.assertEqual(json.loads(base["messages"][1]["content"]), context)


if __name__ == "__main__":
    unittest.main()
