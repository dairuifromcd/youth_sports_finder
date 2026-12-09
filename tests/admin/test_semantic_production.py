"""Offline production-path regressions for semantic training review.

Baseline: 0777de8d07c3c6c8182ce58374fe982f397a9542.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/admin"), str(ROOT / "scripts/v2")]

from scripts.admin import automation, review
from scripts.v2 import semantic_api


CHECKED = "2026-12-08T09:30:00+10:00"
CLUB = {
    "id": "club-fixture-juniors",
    "associationId": "association-fixture",
    "name": "Fixture Juniors",
}
VENUE = "Fixture Community Hall"
FRAGMENTS = {
    "affiliation": "Fixture Association lists Fixture Juniors as an affiliated junior club.",
    "eligibility": "Fixture Juniors offers junior basketball teams for ages 8 to 18.",
    "training": "Fixture Juniors teams train weekly at Fixture Community Hall — juniors welcome.",
}
HISTORICAL_TRAINING = (
    "Fixture Juniors used to train at Fixture Community Hall and no longer train there."
)
SOURCE_SPECS = {
    "affiliation": ("https://association.example.test/affiliated-clubs", "official_association"),
    "eligibility": ("https://fixture-juniors.example.test/junior-basketball", "official_club"),
    "training": ("https://association.example.test/training-venues", "official_association"),
}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def capture(kind, training_fragment=None):
    url, authority = SOURCE_SPECS[kind]
    fragment = training_fragment or FRAGMENTS[kind]
    text = "<main><p>Fixture source heading</p><p>" + fragment + "</p></main>"
    return {
        "url": url,
        "text": text,
        "sha256": digest(text),
        "checkedAt": CHECKED,
        "authority": authority,
    }


def training_row(excerpt, *, relationship="active", reason="training_attribution_or_conflict"):
    fields = {
        "source": "excerpt",
        "venue": VENUE,
        "address": None,
        "activity": "regular",
        "relationship": relationship,
        "subject": "target",
        "endsOn": None,
    }
    return {
        **fields,
        "kind": "training",
        "result": "review",
        "reason": reason,
        "evidence": {
            "sourceId": "excerpt",
            "sourceSha256": digest(excerpt),
            "span": [0, len(excerpt.encode("utf-8"))],
        },
        "candidateHash": semantic_api.fingerprint(fields),
    }


def live_outcome(*, training_fragment=None, relationship="active",
                 reason="training_attribution_or_conflict"):
    excerpt = training_fragment or FRAGMENTS["training"]
    return {"analysis": {"status": "live_ok"},
            "training": [training_row(excerpt, relationship=relationship, reason=reason)]}



class SemanticProductionTests(unittest.TestCase):
    def setUp(self):
        output = ROOT / "output"
        output.mkdir(exist_ok=True)
        self.storage = TemporaryDirectory(dir=output)
        self.addCleanup(self.storage.cleanup)
        self.private = Path(self.storage.name) / "private"
        self.private.mkdir()
        self.baseline = {
            "associations": [],
            "clubs": [],
            "evidence": [],
            "venues": [],
            "clubVenues": [],
        }
        no_network = patch("socket.socket.connect", side_effect=AssertionError("network disabled"))
        no_network.start()
        self.addCleanup(no_network.stop)

    def prepared_transfer(self, *, training_fragment=None):
        sources = {
            kind: capture(kind, training_fragment if kind == "training" else None)
            for kind in FRAGMENTS
        }
        bindings = {}
        directory_fd = os.open(self.private, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            for kind, source in sources.items():
                binding = automation.bind_capture(
                    source,
                    training_fragment if kind == "training" and training_fragment else FRAGMENTS[kind],
                    self.private,
                    private_fd=directory_fd,
                )
                self.assertTrue(binding)
                bindings[kind] = binding
        finally:
            os.close(directory_fd)
        excerpt = training_fragment or FRAGMENTS["training"]
        transfer = review.make_transfer_item(
            sources["training"], CLUB, excerpt, bindings=bindings
        )
        return sources, transfer

    def assert_trace_contains(self, value, needle):
        rendered = json.dumps(value, ensure_ascii=False, sort_keys=True)
        self.assertIn(needle, rendered)

    def test_training_review_is_independent_and_stages_only_after_decision(self):
        sources, transfer = self.prepared_transfer()
        outcome = live_outcome()
        baseline_before = copy.deepcopy(self.baseline)

        items = automation.semantic_training_reviews(
            transfer, outcome, self.baseline, self.private
        )

        self.assertEqual(self.baseline, baseline_before)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["status"], "pending_review")
        self.assertIn("modelTrace", item["facts"])
        self.assert_trace_contains(item["facts"]["modelTrace"], "live_ok")
        self.assert_trace_contains(
            item["facts"]["modelTrace"], outcome["training"][0]["candidateHash"]
        )
        quotes = {row["kind"]: row["quote"] for row in item["facts"]["evidence"]}
        self.assertEqual(quotes, FRAGMENTS)
        self.assertEqual(
            {row["sourceSha256"] for row in item["facts"]["evidence"]},
            {source["sha256"] for source in sources.values()},
        )

        payload = {
            "id": item["id"],
            "evidenceHash": item["evidenceHash"],
            "decision": "confirmed",
            "note": "Synthetic reviewer checked all three exact official excerpts.",
        }
        decision = review.decide(
            item,
            payload,
            evidence_dir=self.private / "review-evidence",
        )

        self.assertEqual(self.baseline, baseline_before)
        self.assertEqual(
            {row["group"] for row in decision["candidates"]},
            {"venues", "evidence", "clubVenues"},
        )
        relation = next(
            row["value"] for row in decision["candidates"]
            if row["group"] == "clubVenues"
        )
        self.assertEqual(relation["activityType"], "regular_team_training")
        self.assertEqual(relation["evidenceStatus"], "confirmed_regular")

    def test_training_review_rejects_wrong_quote_hash(self):
        _, transfer = self.prepared_transfer()
        outcome = live_outcome()
        outcome["training"][0]["evidence"]["sourceSha256"] = digest(
            "A different training statement."
        )

        self.assertEqual(automation.semantic_training_reviews(transfer, outcome, self.baseline, self.private), [])

    def test_model_identity_conflict_is_not_promoted(self):
        _, transfer = self.prepared_transfer()
        outcome = live_outcome()
        outcome["directory"] = {"identityReview": True}
        self.assertEqual(automation.semantic_training_reviews(transfer, outcome, self.baseline, self.private), [])

    def test_explicit_historical_claim_is_not_queued_as_current_training(self):
        _, transfer = self.prepared_transfer(training_fragment=HISTORICAL_TRAINING)
        outcome = live_outcome(
            training_fragment=HISTORICAL_TRAINING,
            relationship="historical",
        )

        items = automation.semantic_training_reviews(
            transfer, outcome, self.baseline, self.private
        )

        self.assertEqual(items, [])


if __name__ == "__main__":
    unittest.main()
