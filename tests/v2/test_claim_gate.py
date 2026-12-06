import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.v2 import decision_ledger
from scripts.v2.claim_gate import ClaimGateError, assess, loads_json_no_duplicates


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DATE = dt.date(2026, 12, 5)
ASSOCIATION_ID = "assoc-alpha"
CLUB_ID = "club-beta"
VENUE_ID = "venue-hall"
SOURCE_TEXT = (
    "SECRET_SOURCE_TEXT Official club page. "
    "Alpha Association affiliates Beta Club. "
    "Youth teams are eligible. "
    "Beta Club teams train at Community Hall."
)


class ClaimGateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(
            prefix=".claim-gate-test-",
            dir=PROJECT_ROOT,
        )
        self.root = Path(self.temporary.name)
        self.evidence_dir = self.root / "evidence"
        self.evidence_dir.mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def _write_source(self, text=SOURCE_TEXT, relative="source.html"):
        path = self.evidence_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path, text.encode("utf-8")

    def _record(
        self,
        *,
        record_id,
        kind,
        finding,
        body_path="source.html",
        body=None,
        association_id=ASSOCIATION_ID,
        club_id=CLUB_ID,
        venue_id=VENUE_ID,
        activity_period=None,
        source_authority="official_club",
        checked_at="2026-01-02T10:30:00+10:00",
    ):
        if body is None:
            body = SOURCE_TEXT.encode("utf-8")
        record = {
            "id": record_id,
            "kind": kind,
            "associationId": association_id,
            "clubId": club_id,
            "sourceUrl": "https://club.example.test/teams",
            "sourceAuthority": source_authority,
            "bodyPath": body_path,
            "sourceSha256": hashlib.sha256(body).hexdigest(),
            "checkedAt": checked_at,
            "span": [0, len(body)],
            "contextSpan": [0, len(body)],
            "contextSha256": hashlib.sha256(body).hexdigest(),
            "extractionMethod": "manual_review",
            "extractionVersion": "manual-v1",
            "finding": finding,
        }
        if kind == "training":
            record["venueId"] = venue_id
            if activity_period is not None:
                record["activityPeriod"] = activity_period
        return record

    def _records(self, *, eligibility="confirmed", training="ordinary_training"):
        return [
            self._record(
                record_id="aff-1",
                kind="affiliation",
                finding="confirmed",
                source_authority="official_association",
            ),
            self._record(
                record_id="elig-1",
                kind="eligibility",
                finding=eligibility,
            ),
            self._record(
                record_id="train-1",
                kind="training",
                finding=training,
            ),
        ]

    def _claim(
        self,
        *,
        affiliation_id="aff-1",
        eligibility_id="elig-1",
        training_id="train-1",
        venue_id=VENUE_ID,
    ):
        return {
            "associationId": ASSOCIATION_ID,
            "clubId": CLUB_ID,
            "venueId": venue_id,
            "activityType": "regular_team_training",
            "affiliationEvidenceId": affiliation_id,
            "eligibilityEvidenceId": eligibility_id,
            "trainingEvidenceId": training_id,
        }

    def _claims(self, *claims):
        return {"schemaVersion": 1, "claims": list(claims)}

    def _evidence(self, *records):
        return {"schemaVersion": 1, "evidence": list(records)}

    def _assess(self, claims, records, evaluation_date=EVALUATION_DATE):
        return assess(
            claims,
            records,
            self.evidence_dir,
            evaluation_date,
        )

    def _write_input(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_six_shadow_classification_analogues(self):
        cases = []
        cases.append(("positive", None, None, None, None, "would_accept"))
        cases.append(("missing", "missing-aff", None, None, None, "review"))
        cases.append(("ineligible", None, "ineligible", None, None, "reject"))
        cases.append(("competition", None, None, "competition", None, "reject"))
        cases.append(
            ("endpoint", None, None, None, "different-hall", "reject")
        )
        cases.append(("source", None, None, None, None, "review"))

        for name, affiliation_id, eligibility, training, venue_id, expected in cases:
            with self.subTest(name=name):
                source, body = self._write_source(
                    relative=f"{name}.html",
                    text=SOURCE_TEXT,
                )
                records = self._records(
                    eligibility=eligibility or "confirmed",
                    training=training or "ordinary_training",
                )
                for record in records:
                    record["bodyPath"] = source.name
                    record["sourceSha256"] = hashlib.sha256(body).hexdigest()
                    record["span"] = [0, len(body)]
                    record["contextSpan"] = [0, len(body)]
                    record["contextSha256"] = hashlib.sha256(body).hexdigest()
                claim = self._claim(
                    affiliation_id=affiliation_id or "aff-1",
                    training_id="train-1",
                    venue_id=venue_id or VENUE_ID,
                )
                if name == "source":
                    source.write_text(SOURCE_TEXT + " changed", encoding="utf-8")
                result = self._assess(self._claims(claim), self._evidence(*records))
                self.assertEqual(result["decisions"][0]["result"], expected)
                self.assertEqual(result["mode"], "shadow")
                self.assertEqual(result["counts"]["candidates"], 1)

    def test_common_source_supports_three_distinct_evidence_records(self):
        self._write_source()
        result = self._assess(
            self._claims(self._claim()),
            self._evidence(*self._records()),
        )
        decision = result["decisions"][0]
        self.assertEqual(decision["result"], "would_accept")
        self.assertEqual(decision["reason"], "all_required_evidence_confirmed")
        self.assertEqual(decision["associationId"], ASSOCIATION_ID)
        self.assertEqual(decision["clubId"], CLUB_ID)
        self.assertEqual(decision["venueId"], VENUE_ID)
        self.assertEqual(result["counts"]["would_accept"], 1)

    def test_negative_context_holds_positive_training_at_review(self):
        text = (
            "Alpha Association affiliates Beta Club. Youth teams are eligible. "
            "Beta Club no longer train at Community Hall."
        )
        source, body = self._write_source(text=text)
        records = self._records()
        for record in records:
            record["bodyPath"] = source.name
            record["sourceSha256"] = hashlib.sha256(body).hexdigest()
            record["span"] = [0, len(body)]
            record["contextSpan"] = [0, len(body)]
            record["contextSha256"] = hashlib.sha256(body).hexdigest()
        result = self._assess(self._claims(self._claim()), self._evidence(*records))
        decision = result["decisions"][0]
        self.assertEqual(decision["result"], "review")
        self.assertEqual(decision["reason"], "training_context_contradiction")

    def test_explicit_training_negation_overrides_positive_manifest_finding(self):
        cases = (
            ("Beta Club teams train weekly at Community Hall.", "would_accept"),
            ("Training is not held at Community Hall.", "review"),
            ("Beta Club teams do not train at Community Hall.", "review"),
            ("Beta Club teams never train at Community Hall.", "review"),
        )
        self._write_source()
        for sentence, expected in cases:
            with self.subTest(sentence=sentence):
                _, body = self._write_source(text=sentence, relative="training.html")
                training = self._record(
                    record_id="train-1", kind="training", finding="ordinary_training",
                    body_path="training.html", body=body,
                )
                records = [*self._records()[:2], training]
                result = self._assess(self._claims(self._claim()), self._evidence(*records))
                decision = result["decisions"][0]
                self.assertEqual(decision["result"], expected)
                if expected == "review":
                    self.assertEqual(decision["reason"], "training_context_contradiction")

    def test_unselected_versioned_negative_blocks_positive_claim(self):
        self._write_source()
        records = self._records()
        records.append(
            self._record(
                record_id="train-negative",
                kind="training",
                finding="negated",
            )
        )
        result = self._assess(self._claims(self._claim()), self._evidence(*records))
        decision = result["decisions"][0]
        self.assertEqual(decision["result"], "reject")
        self.assertEqual(decision["reason"], "training_negated")

    def test_expired_corroborating_period_blocks_positive_claim(self):
        self._write_source()
        records = self._records()
        records.append(
            self._record(
                record_id="train-old-period",
                kind="training",
                finding="ordinary_training",
                activity_period={"status": "current", "endsOn": "2026-01-01"},
            )
        )
        result = self._assess(self._claims(self._claim()), self._evidence(*records))
        decision = result["decisions"][0]
        self.assertEqual(decision["result"], "reject")
        self.assertEqual(decision["reason"], "training_period_expired")

    def test_future_start_and_unparseable_activity_date_never_accept(self):
        self._write_source()
        cases = [
            {"status": "current", "startsOn": "2027-01-01"},
            {"status": "undated", "endsOn": None},
        ]
        for period in cases:
            with self.subTest(period=period):
                records = self._records()
                records[2]["activityPeriod"] = period
                result = self._assess(self._claims(self._claim()), self._evidence(*records))
                self.assertEqual(result["decisions"][0]["result"], "review")

    def test_valid_undated_activity_and_old_checked_at_can_accept(self):
        self._write_source()
        records = self._records()
        records[0]["checkedAt"] = "2020-01-02T10:30:00+10:00"
        records[2]["activityPeriod"] = {"status": "undated"}
        result = self._assess(self._claims(self._claim()), self._evidence(*records))
        self.assertEqual(result["decisions"][0]["result"], "would_accept")

    def test_changed_and_missing_source_bytes_reopen_original_acceptance(self):
        source, _body = self._write_source()
        claims = self._claims(self._claim())
        evidence = self._evidence(*self._records())
        accepted = self._assess(claims, evidence)["decisions"][0]
        self.assertEqual(accepted["result"], "would_accept")

        source.write_text(SOURCE_TEXT + " changed", encoding="utf-8")
        changed = self._assess(claims, evidence)["decisions"][0]
        self.assertEqual(changed["result"], "review")
        self.assertNotEqual(changed["decisionKey"], accepted["decisionKey"])

        source.unlink()
        missing = self._assess(claims, evidence)["decisions"][0]
        self.assertEqual(missing["result"], "review")
        self.assertNotEqual(missing["decisionKey"], accepted["decisionKey"])
        self.assertNotEqual(missing["decisionKey"], changed["decisionKey"])

    def test_reorder_and_duplicate_claims_keep_stable_keys(self):
        self._write_source()
        claim = self._claim()
        records = self._records()
        first = self._assess(
            self._claims(claim, claim),
            self._evidence(*records),
        )
        unrelated = self._claim(affiliation_id="missing-aff")
        second = self._assess(
            self._claims(unrelated, claim),
            self._evidence(*reversed(records)),
        )
        self.assertEqual(first["counts"]["candidates"], 2)
        self.assertEqual(first["decisions"][0]["decisionKey"], first["decisions"][1]["decisionKey"])
        original_key = first["decisions"][0]["decisionKey"]
        self.assertEqual(second["decisions"][1]["decisionKey"], original_key)
        self.assertNotEqual(second["decisions"][0]["decisionKey"], original_key)

    def test_invalid_enum_values_isolate_one_candidate(self):
        self._write_source()
        for key, value in (("kind", {}), ("sourceAuthority", []), ("extractionMethod", {}),
                           ("activityPeriod", {"status": []})):
            with self.subTest(field=key):
                records = self._records()
                other = {**records[-1], "id": "bad-record", "clubId": "other-club", key: value}
                invalid = {**self._claim(training_id="bad-record"), "clubId": "other-club"}
                results = self._assess(self._claims(invalid, self._claim()), self._evidence(other, *records))
                self.assertNotEqual(results["decisions"][0]["result"], "would_accept")
                self.assertEqual(results["decisions"][1]["result"], "would_accept")

    def test_reordered_conflicts_keep_same_reason_and_key(self):
        self._write_source()
        records = self._records() + [
            self._record(record_id="old", kind="training", finding="ordinary_training",
                         activity_period={"status": "discontinued"}),
            self._record(record_id="neg", kind="training", finding="negated"),
        ]
        first = self._assess(self._claims(self._claim()), self._evidence(*records))
        second = self._assess(self._claims(self._claim()), self._evidence(*reversed(records)))
        self.assertEqual(first, second)
        self.assertEqual(first["decisions"][0]["result"], "reject")

    def test_supported_restricted_juniors_can_qualify(self):
        self._write_source()
        result = self._assess(self._claims(self._claim()), self._evidence(*self._records(eligibility="restricted")))
        self.assertEqual(result["decisions"][0]["result"], "would_accept")
        self.assertEqual(result["decisions"][0]["reason"], "junior_eligibility_restricted")

    def test_bounded_and_nonempty_span(self):
        for text in ("<b> </b>", "x" * (16 * 1024 + 1)):
            with self.subTest(body_size=len(text)):
                _, body = self._write_source(text=text)
                training = self._record(record_id="train-1", kind="training",
                                        finding="ordinary_training", body=body)
                records = self._records()[:2] + [training]
                for affiliation_or_eligibility in records[:2]:
                    affiliation_or_eligibility.update(sourceSha256=training["sourceSha256"],
                                                      contextSpan=training["contextSpan"],
                                                      span=training["span"],
                                                      contextSha256=training["contextSha256"])
                result = self._assess(self._claims(self._claim()), self._evidence(*records))
                self.assertNotEqual(result["decisions"][0]["result"], "would_accept")

    def test_fifo_input_fails_without_waiting(self):
        fifo = self.evidence_dir / "fifo"
        os.mkfifo(fifo)
        command = [sys.executable, "-B", "scripts/v2/claim_gate.py", "--claims", str(fifo),
                   "--evidence", str(fifo), "--evaluation-date", EVALUATION_DATE.isoformat()]
        result = subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 2)

    def test_ledger_duplicate_replay_adds_once_then_reuses(self):
        self._write_source()
        decisions = self._assess(
            self._claims(self._claim(), self._claim()),
            self._evidence(*self._records()),
        )["decisions"]
        ledger_path = self.root / "private" / "decisions.json"
        first = decision_ledger.record_decisions(ledger_path, decisions)
        self.assertEqual(first, {"added": 1, "reused": 0})
        stored = json.loads(ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(len(stored["decisions"]), 1)
        second = decision_ledger.record_decisions(ledger_path, decisions)
        self.assertEqual(second, {"added": 0, "reused": 1})

    def test_changed_inputs_add_reopened_decision(self):
        source, _body = self._write_source()
        claims = self._claims(self._claim())
        evidence = self._evidence(*self._records())
        ledger_path = self.root / "private" / "decisions.json"
        original = self._assess(claims, evidence)["decisions"]
        self.assertEqual(
            decision_ledger.record_decisions(ledger_path, original),
            {"added": 1, "reused": 0},
        )
        source.write_text(SOURCE_TEXT + " changed", encoding="utf-8")
        reopened = self._assess(claims, evidence)["decisions"]
        self.assertNotEqual(original[0]["decisionKey"], reopened[0]["decisionKey"])
        self.assertEqual(
            decision_ledger.record_decisions(ledger_path, reopened),
            {"added": 1, "reused": 0},
        )

    def test_ledger_replace_failure_preserves_previous_file(self):
        self._write_source()
        claims = self._claims(self._claim())
        evidence = self._evidence(*self._records())
        ledger_path = self.root / "private" / "decisions.json"
        first = self._assess(claims, evidence)["decisions"]
        decision_ledger.record_decisions(ledger_path, first)
        before = ledger_path.read_bytes()
        changed = self._assess(
            claims,
            evidence,
            EVALUATION_DATE + dt.timedelta(days=1),
        )["decisions"]
        with mock.patch.object(
            decision_ledger.os,
            "replace",
            side_effect=OSError("synthetic replacement failure"),
        ):
            with self.assertRaises(decision_ledger.LedgerError):
                decision_ledger.record_decisions(ledger_path, changed)
        self.assertEqual(ledger_path.read_bytes(), before)
        temporary_files = list(ledger_path.parent.glob(f".{ledger_path.name}.*.tmp"))
        self.assertEqual(temporary_files, [])

    def test_corrupt_ledger_fails_closed(self):
        ledger_path = self.root / "private" / "decisions.json"
        ledger_path.parent.mkdir(parents=True)
        original = b'{"schemaVersion":1}'
        ledger_path.write_bytes(original)
        with self.assertRaises(decision_ledger.LedgerError):
            decision_ledger.read_ledger(ledger_path)
        self.assertEqual(ledger_path.read_bytes(), original)

    def test_source_symlink_is_never_accepted(self):
        real_source, body = self._write_source(relative="real-source.html")
        link = self.evidence_dir / "source.html"
        link.symlink_to(real_source.name)
        records = self._records()
        self.assertEqual(records[0]["sourceSha256"], hashlib.sha256(body).hexdigest())
        result = self._assess(self._claims(self._claim()), self._evidence(*records))
        self.assertEqual(result["decisions"][0]["result"], "review")

    def test_strict_json_rejects_duplicate_keys(self):
        with self.assertRaises(ClaimGateError):
            loads_json_no_duplicates('{"schemaVersion":1,"schemaVersion":1}')

    def test_cli_default_is_dry_run_and_does_not_create_ledger_paths(self):
        self._write_source()
        claims_path = self._write_input("claims.json", self._claims(self._claim()))
        evidence_path = self.evidence_dir / "manifest.json"
        evidence_path.write_text(
            json.dumps(self._evidence(*self._records())),
            encoding="utf-8",
        )

        default_target = decision_ledger.LEDGER_PATH
        default_lock = default_target.with_name(f".{default_target.name}.lock")
        before_target = default_target.read_bytes() if default_target.exists() else None
        before_lock = default_lock.read_bytes() if default_lock.exists() else None

        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                "scripts/v2/claim_gate.py",
                "--claims",
                str(claims_path),
                "--evidence",
                str(evidence_path),
                "--evaluation-date",
                EVALUATION_DATE.isoformat(),
            ],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["mode"], "shadow")
        self.assertEqual(result["decisions"][0]["result"], "would_accept")
        self.assertFalse(result["ledger"]["written"])
        self.assertNotIn("club.example.test", completed.stdout)
        self.assertNotIn("SECRET_SOURCE_TEXT", completed.stdout)
        self.assertNotIn(str(self.root), completed.stdout)

        after_target = default_target.read_bytes() if default_target.exists() else None
        after_lock = default_lock.read_bytes() if default_lock.exists() else None
        self.assertEqual(after_target, before_target)
        self.assertEqual(after_lock, before_lock)

    def test_cli_rejects_duplicate_json_without_echoing_input(self):
        evidence_path = self._write_input("evidence.json", self._evidence(*self._records()))
        claims_path = self.root / "claims.json"
        claims_path.write_text(
            '{"schemaVersion":1,"schemaVersion":1,"claims":[]}',
            encoding="utf-8",
        )
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                "scripts/v2/claim_gate.py",
                "--claims",
                str(claims_path),
                "--evidence",
                str(evidence_path),
                "--evaluation-date",
                EVALUATION_DATE.isoformat(),
            ],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(json.loads(completed.stderr), {"error": "claim_gate_failed"})
        self.assertNotIn(str(claims_path), completed.stderr)


if __name__ == "__main__":
    unittest.main()
