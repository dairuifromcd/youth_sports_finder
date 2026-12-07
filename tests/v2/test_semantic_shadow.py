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

    def test_model_source_url_binds_unique_source_and_keeps_canonical_id(self):
        text = "Reed Kites are affiliated."
        self.excerpt(text)
        row = self.assess([{
            "kind": "identity", "source": self.case["sources"][0]["url"],
            "quote": "Reed  Kites are affiliated.", "name": "Reed Kites",
            "aliases": [], "affiliation": "affiliated",
        }])
        candidate = row["directory"]["candidates"][0]
        self.assertEqual(candidate["source"], "official")
        self.assertEqual(candidate["evidence"]["sourceId"], "official")
        self.assertEqual(candidate["evidence"]["sourceUrl"], self.case["sources"][0]["url"])

    def test_model_source_url_fails_closed_when_ambiguous_or_unknown(self):
        text = "Reed Kites are affiliated."
        self.excerpt(text)
        source_url = self.case["sources"][0]["url"]
        self.case["sources"].append({**self.case["sources"][0], "id": "mirror"})
        claim = {
            "kind": "identity", "source": source_url, "quote": text,
            "name": "Reed Kites", "aliases": [], "affiliation": "affiliated",
        }
        row = self.assess([claim])
        self.assertEqual(row["invalid"][0]["reason"], "unbound_quote")
        row = self.assess([{**claim, "source": "https://unknown.example.test/source"}])
        self.assertEqual(row["invalid"][0]["reason"], "unbound_quote")

    def test_model_quote_recovers_original_utf8_span_and_source_hash(self):
        prefix = "简介\n"
        original = "Players\u00a0must\n\tbe 12  years old."
        self.excerpt(prefix + original)
        row = self.assess([eligibility("Players must be 12 years old.", minimumAge=12)])
        candidate = row["junior"]["candidates"][0]
        evidence = candidate["evidence"]
        source_row = self.case["sources"][0]
        body = source_row["body"].encode()
        self.assertEqual(body[evidence["span"][0]:evidence["span"][1]].decode(), original)
        self.assertEqual(evidence["span"][0], len((self.heading + self.anchor + prefix).encode()))
        self.assertEqual(evidence["sourceSha256"], source_row["sha256"])

    def test_model_quote_must_recover_inside_excerpt(self):
        quote = "Reed Kites are affiliated."
        self.excerpt("Directory review is pending.")
        row = self.assess([{
            "kind": "identity", "source": "official", "quote": quote,
            "name": "Reed Kites", "aliases": [], "affiliation": "affiliated",
        }])
        self.assertEqual(row["invalid"][0]["reason"], "unbound_quote")
        self.assertEqual(row["directory"]["candidates"], [])

    def test_model_quote_rejects_ambiguity_even_when_one_match_is_exact(self):
        quote = "Reed Kites are affiliated."
        self.excerpt(quote + " Reed\u00a0Kites are affiliated.")
        row = self.assess([{
            "kind": "identity", "source": "official", "quote": quote,
            "name": "Reed Kites", "aliases": [], "affiliation": "affiliated",
        }])
        self.assertEqual(row["invalid"][0]["reason"], "unbound_quote")

    def test_model_quote_rejects_non_whitespace_content_change(self):
        self.excerpt("Reed Kites are affiliated.")
        row = self.assess([{
            "kind": "identity", "source": "official", "quote": "Reed Kites are not affiliated.",
            "name": "Reed Kites", "aliases": [], "affiliation": "affiliated",
        }])
        self.assertEqual(row["invalid"][0]["reason"], "unbound_quote")

    def test_recovered_training_quote_still_requires_independent_review(self):
        age_quote = "Players must be 12 years old."
        original_training = "Teams\u00a0train at Jetty  Hall."
        self.excerpt(age_quote + " " + original_training)
        age = eligibility(age_quote, minimumAge=12)
        age_row = self.assess([age])
        self.review["confirmedEligibility"] = [age_row["junior"]["candidates"][0]["candidateHash"]]
        row = self.assess([age, training("Teams train at Jetty Hall.", "Jetty  Hall")])
        self.assertEqual(row["training"][0]["reason"], "training_independent_manifest_required")
        self.assertEqual(row["training"][0]["evidence"]["sourceSha256"], self.case["sources"][0]["sha256"])

    def test_whitespace_only_training_fields_are_unbound(self):
        text = "Teams train at Jetty Hall."
        self.excerpt(text)
        for claim in (training(text, "  "), training(text, "Jetty Hall", address="\t")):
            with self.subTest(claim=claim):
                self.assertEqual(self.assess([claim])["training"][0]["reason"], "training_unbound_field")

    def test_independent_reviews_links_and_excerpts_remain_exact_only(self):
        self.review["directory"]["quote"] = self.heading.replace("Reed Kites", "Reed\u00a0Kites")
        row = self.assess()
        self.assertEqual(row["directory"]["reason"], "directory_unconfirmed")

        self.case["sources"][0]["excerpt"] = self.heading.replace("Reed Kites", "Reed\u00a0Kites")
        with self.assertRaisesRegex(ValueError, "excerpt_integrity"):
            shadow.load_case(self.case, DATE)

        self.case["sources"][0]["excerpt"] = None
        self.case["links"][0]["quote"] = self.anchor.replace("<a href", "<a  href")
        _, _, observations = shadow.load_case(self.case, DATE)
        self.assertEqual(observations, {})


if __name__ == "__main__":
    unittest.main()
