"""Offline, shadow-only Claim Gate for regular youth basketball training.

SECURITY: A candidate author must not curate their own evidence manifest. The
evidence manifest must be independently curated by the operator from local source
context. Hashes establish byte identity only; they do not establish semantics.

The gate emits private decision records. It never promotes data, writes public
projections, accesses the network, or writes outside the private ledger selected
by the fixed CLI path.
"""

from __future__ import annotations

import argparse
import datetime as dt
import errno
import hashlib
import html
import ipaddress
import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from urllib.parse import urlsplit


if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts.v2.decision_ledger import (  # type: ignore[import-not-found]
        LEDGER_PATH,
        LedgerError,
        inspect_reuse,
        record_decisions,
    )
else:
    from .decision_ledger import LEDGER_PATH, LedgerError, inspect_reuse, record_decisions


RULE_VERSION = "claim-gate-shadow-v1"
MODE = "shadow"
SCHEMA_VERSION = 1
MAX_CONTEXT_BYTES = 16 * 1024
MAX_INPUT_BYTES = 16 * 1024 * 1024
PROJECT_ROOT = Path(__file__).resolve().parents[2]

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CLAIM_KEYS = {
    "associationId",
    "clubId",
    "venueId",
    "activityType",
    "affiliationEvidenceId",
    "eligibilityEvidenceId",
    "trainingEvidenceId",
}
_EVIDENCE_COMMON_KEYS = {
    "id",
    "kind",
    "associationId",
    "clubId",
    "sourceUrl",
    "sourceAuthority",
    "bodyPath",
    "sourceSha256",
    "checkedAt",
    "span",
    "contextSpan",
    "contextSha256",
    "extractionMethod",
    "extractionVersion",
    "finding",
}
_KINDS = {"affiliation", "eligibility", "training"}
_SOURCE_AUTHORITIES = {
    "official_association",
    "official_club",
    "official_club_social",
}
_EXTRACTION_METHODS = {"manual_review", "deterministic_rule"}
_FINDINGS = {
    "affiliation": {"confirmed", "unclear", "wrong_subject"},
    "eligibility": {"confirmed", "restricted", "unknown", "ineligible"},
    "training": {
        "ordinary_training",
        "unclear",
        "conflict",
        "wrong_subject",
        "historical",
        "discontinued",
        "negated",
        "competition",
        "camp",
        "other_non_regular",
    },
}
_PERIOD_STATUSES = {"undated", "current", "historical", "discontinued", "unclear"}
_TRAINING_HARD_NEGATIVES = {
    "conflict",
    "wrong_subject",
    "historical",
    "discontinued",
    "negated",
    "competition",
    "camp",
    "other_non_regular",
}
_CONTRADICTION_PHRASES = (
    "not held",
    "do not train at ",
    "never train at ",
    "listing is wrong",
    "no longer train",
    "used to train",
    "no longer held",
    "not currently held",
    "not currently training",
    "previously trained",
    "used to hold",
)
_TAG_RE = re.compile(r"<[^>]*>")
_ERROR_PRIORITY = (
    "duplicate_evidence_id",
    "body_path_invalid",
    "source_missing",
    "source_not_regular",
    "source_utf8_invalid",
    "source_hash_mismatch",
    "span_invalid",
    "context_hash_mismatch",
    "source_url_invalid",
    "checked_at_invalid",
    "schema_invalid",
    "activity_period_invalid",
    "activity_date_invalid",
    "activity_start_future_unsupported",
    "activity_start_unsupported",
    "finding_invalid",
    "extraction_invalid",
)


class ClaimGateError(Exception):
    """A deliberately detail-free Claim Gate input or CLI error."""


class _DuplicateKeyError(ValueError):
    pass


@dataclass
class _Evidence:
    index: int
    raw: dict[str, Any]
    record_id: str | None
    kind: str | None
    association_id: str | None
    club_id: str | None
    venue_id: str | None
    finding: str | None
    errors: set[str] = field(default_factory=set)
    source_actual_sha256: str | None = None
    context_actual_sha256: str | None = None
    contradiction: bool = False
    basis: dict[str, Any] = field(default_factory=dict)

    @property
    def clean(self) -> bool:
        return not self.errors


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError()
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError()


def loads_json_no_duplicates(raw: bytes | str) -> Any:
    """Load strict JSON, rejecting duplicate keys and non-finite constants."""

    try:
        text = raw if isinstance(raw, str) else raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_strict_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, _DuplicateKeyError, ValueError):
        raise ClaimGateError("invalid_json") from None


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _fingerprint(value: Any) -> str:
    try:
        return _sha256(_canonical_bytes(value))
    except (TypeError, ValueError):
        return _sha256(repr(value).encode("utf-8", "backslashreplace"))


def _is_identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(_IDENTIFIER_RE.fullmatch(value))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_date(value: Any) -> dt.date | None:
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _parse_checked_at(value: Any, evaluation_date: dt.date) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        checked = dt.datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if checked.tzinfo is None or checked.utcoffset() is None:
        return None
    if checked.date() > evaluation_date:
        return None
    return checked.isoformat()


def _valid_source_url(value: Any) -> bool:
    if not isinstance(value, str) or not value or any(ord(char) < 32 for char in value):
        return False
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in {"http", "https"}:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        host = parsed.hostname
        if not host:
            return False
        parsed.port
    except (TypeError, ValueError):
        return False
    host = host.rstrip(".")
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return False
    if len(ascii_host) > 253:
        return False
    labels = ascii_host.split(".")
    return all(
        0 < len(label) <= 63
        and label[0] != "-"
        and label[-1] != "-"
        and all(char.isalnum() or char == "-" for char in label)
        for label in labels
    )


def _body_parts(value: Any) -> tuple[str, ...] | None:
    if not isinstance(value, str) or not value or "\x00" in value:
        return None
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        return None
    return path.parts


def _read_body_no_symlink(root: Path, parts: tuple[str, ...]) -> tuple[bytes | None, str | None]:
    directory_flags = os.O_RDONLY
    if hasattr(os, "O_CLOEXEC"):
        directory_flags |= os.O_CLOEXEC
    if hasattr(os, "O_DIRECTORY"):
        directory_flags |= os.O_DIRECTORY
    if hasattr(os, "O_NOFOLLOW"):
        directory_flags |= os.O_NOFOLLOW
    descriptor = -1
    try:
        descriptor = os.open(root, directory_flags)
        root_info = os.fstat(descriptor)
        if not stat.S_ISDIR(root_info.st_mode):
            return None, "body_path_invalid"
        for part in parts[:-1]:
            next_descriptor = os.open(part, directory_flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
            if not stat.S_ISDIR(os.fstat(descriptor).st_mode):
                return None, "body_path_invalid"
        file_flags = os.O_RDONLY | os.O_NONBLOCK
        if hasattr(os, "O_CLOEXEC"):
            file_flags |= os.O_CLOEXEC
        if hasattr(os, "O_NOFOLLOW"):
            file_flags |= os.O_NOFOLLOW
        file_descriptor = os.open(parts[-1], file_flags, dir_fd=descriptor)
        try:
            if not stat.S_ISREG(os.fstat(file_descriptor).st_mode):
                return None, "source_not_regular"
            with open(file_descriptor, "rb", closefd=False) as source:
                body = source.read(MAX_INPUT_BYTES + 1)
            if len(body) > MAX_INPUT_BYTES:
                return None, "source_too_large"
            return body, None
        finally:
            os.close(file_descriptor)
    except FileNotFoundError:
        return None, "source_missing"
    except NotADirectoryError:
        return None, "body_path_invalid"
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            return None, "body_path_invalid"
        return None, "source_missing"
    finally:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass


def _span(value: Any, source_length: int) -> tuple[int, int] | None:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(_is_int(item) for item in value)
    ):
        return None
    start, end = value
    if start < 0 or end <= start or end > source_length:
        return None
    return start, end


def _visible_text(fragment: bytes) -> str:
    decoded = html.unescape(fragment.decode("utf-8"))
    return " ".join(_TAG_RE.sub(" ", decoded).split())


def _normalise_period(
    raw: Any, evaluation_date: dt.date, errors: set[str]
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        errors.add("activity_period_invalid")
        return {}
    required = {"status"}
    allowed = {"status", "endsOn"}
    if not required.issubset(raw):
        errors.add("activity_period_invalid")
    if not set(raw).issubset(allowed):
        if "startsOn" in raw:
            start = _parse_date(raw.get("startsOn"))
            if start is None:
                errors.add("activity_date_invalid")
            elif start > evaluation_date:
                errors.add("activity_start_future_unsupported")
            else:
                errors.add("activity_start_unsupported")
        else:
            errors.add("activity_period_invalid")
    status = raw.get("status")
    if not isinstance(status, str) or status not in _PERIOD_STATUSES:
        errors.add("activity_period_invalid")
        status = None
    ends_on_supplied = "endsOn" in raw
    ends_on = raw.get("endsOn")
    parsed_end: str | None = None
    if ends_on_supplied:
        end_date = _parse_date(ends_on)
        if end_date is None:
            errors.add("activity_date_invalid")
        else:
            parsed_end = end_date.isoformat()
    return {
        "status": status,
        "endsOn": parsed_end,
    }


def _normalise_evidence(
    raw: Any,
    index: int,
    evidence_dir: Path,
    evaluation_date: dt.date,
    duplicate_ids: set[str],
) -> _Evidence:
    if not isinstance(raw, dict):
        return _Evidence(
            index=index,
            raw={},
            record_id=None,
            kind=None,
            association_id=None,
            club_id=None,
            venue_id=None,
            finding=None,
            errors={"schema_invalid"},
            basis={"schema": "invalid"},
        )

    record_id = raw.get("id") if _is_identifier(raw.get("id")) else None
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in _KINDS:
        kind = None
    association_id = (
        raw.get("associationId") if _is_identifier(raw.get("associationId")) else None
    )
    club_id = raw.get("clubId") if _is_identifier(raw.get("clubId")) else None
    venue_id = raw.get("venueId") if _is_identifier(raw.get("venueId")) else None
    finding = raw.get("finding") if isinstance(raw.get("finding"), str) else None
    record = _Evidence(
        index=index,
        raw=raw,
        record_id=record_id,
        kind=kind,
        association_id=association_id,
        club_id=club_id,
        venue_id=venue_id,
        finding=finding,
    )
    errors = record.errors

    allowed = set(_EVIDENCE_COMMON_KEYS)
    if kind == "training":
        allowed.add("venueId")
        allowed.add("activityPeriod")
    required = set(_EVIDENCE_COMMON_KEYS)
    if kind == "training":
        required.add("venueId")
    elif kind in {"affiliation", "eligibility"}:
        required.discard("venueId")

    if kind is None or record_id is None or association_id is None or club_id is None:
        errors.add("schema_invalid")
    if kind == "training" and venue_id is None:
        errors.add("schema_invalid")
    if kind in {"affiliation", "eligibility"} and "venueId" in raw:
        errors.add("schema_invalid")
    if not set(raw).issubset(allowed) or not required.issubset(raw):
        errors.add("schema_invalid")
    if record_id in duplicate_ids:
        errors.add("duplicate_evidence_id")

    finding_allowed = _FINDINGS.get(kind or "", set())
    if finding not in finding_allowed:
        errors.add("finding_invalid")

    authority = raw.get("sourceAuthority")
    if not isinstance(authority, str) or authority not in _SOURCE_AUTHORITIES:
        errors.add("schema_invalid")
        authority = None
    method = raw.get("extractionMethod")
    if not isinstance(method, str) or method not in _EXTRACTION_METHODS:
        errors.add("extraction_invalid")
        method = None
    extraction_version = raw.get("extractionVersion")
    if not _is_identifier(extraction_version):
        errors.add("extraction_invalid")

    source_url_valid = _valid_source_url(raw.get("sourceUrl"))
    if not source_url_valid:
        errors.add("source_url_invalid")

    checked_at = _parse_checked_at(raw.get("checkedAt"), evaluation_date)
    if checked_at is None:
        errors.add("checked_at_invalid")

    period: dict[str, Any] | None = None
    if kind == "training" and "activityPeriod" in raw:
        period = _normalise_period(raw.get("activityPeriod"), evaluation_date, errors)
    elif kind != "training" and "activityPeriod" in raw:
        errors.add("schema_invalid")

    body_parts = _body_parts(raw.get("bodyPath"))
    body: bytes | None = None
    if body_parts is None:
        errors.add("body_path_invalid")
    else:
        body, body_error = _read_body_no_symlink(evidence_dir, body_parts)
        if body_error is not None:
            errors.add(body_error)

    span: tuple[int, int] | None = None
    context_span: tuple[int, int] | None = None
    source_expected = raw.get("sourceSha256")
    context_expected = raw.get("contextSha256")
    if (
        not isinstance(source_expected, str)
        or not _SHA256_RE.fullmatch(source_expected.lower())
    ):
        errors.add("schema_invalid")
        source_expected = None
    else:
        source_expected = source_expected.lower()
    if (
        not isinstance(context_expected, str)
        or not _SHA256_RE.fullmatch(context_expected.lower())
    ):
        errors.add("schema_invalid")
        context_expected = None
    else:
        context_expected = context_expected.lower()

    if body is not None:
        record.source_actual_sha256 = _sha256(body)
        if source_expected is not None and record.source_actual_sha256 != source_expected:
            errors.add("source_hash_mismatch")
        try:
            body.decode("utf-8")
        except UnicodeDecodeError:
            errors.add("source_utf8_invalid")
        span = _span(raw.get("span"), len(body))
        context_span = _span(raw.get("contextSpan"), len(body))
        if span is None or context_span is None:
            errors.add("span_invalid")
        else:
            span_start, span_end = span
            context_start, context_end = context_span
            if (span_start < context_start or span_end > context_end
                    or context_end - context_start > MAX_CONTEXT_BYTES):
                errors.add("span_invalid")
            context = body[context_start:context_end]
            record.context_actual_sha256 = _sha256(context)
            if (
                context_expected is not None
                and record.context_actual_sha256 != context_expected
            ):
                errors.add("context_hash_mismatch")
            if "span_invalid" not in errors:
                try:
                    context_text = _visible_text(context)
                    quote = _visible_text(body[span_start:span_end])
                except UnicodeDecodeError:
                    errors.add("span_invalid")
                else:
                    if not context_text or not quote:
                        errors.add("span_invalid")
                    if kind == "training":
                        record.contradiction = any(
                            phrase in context_text.casefold() for phrase in _CONTRADICTION_PHRASES
                        )

    record.basis = {
        "id": record_id,
        "kind": kind,
        "associationId": association_id,
        "clubId": club_id,
        "venueId": venue_id if kind == "training" else None,
        "finding": finding if isinstance(finding, str) else None,
        "sourceAuthority": authority,
        "sourceUrlFingerprint": _fingerprint(raw.get("sourceUrl"))
        if isinstance(raw.get("sourceUrl"), str)
        else None,
        "bodyPathFingerprint": _fingerprint(raw.get("bodyPath"))
        if isinstance(raw.get("bodyPath"), str)
        else None,
        "sourceSha256Expected": source_expected,
        "sourceSha256Actual": record.source_actual_sha256,
        "contextSha256Expected": context_expected,
        "contextSha256Actual": record.context_actual_sha256,
        "span": list(span) if span is not None else None,
        "contextSpan": list(context_span) if context_span is not None else None,
        "checkedAt": checked_at,
        "extractionMethod": method,
        "extractionVersion": extraction_version
        if _is_identifier(extraction_version)
        else None,
        "activityPeriod": period,
        "contradiction": record.contradiction,
        "errors": sorted(errors),
    }
    return record


def _normalise_claim(raw: Any) -> tuple[dict[str, str] | None, str]:
    if not isinstance(raw, dict) or set(raw) != _CLAIM_KEYS:
        return None, _fingerprint(raw)
    if raw.get("activityType") != "regular_team_training":
        return None, _fingerprint(raw)
    identifiers = (
        raw.get("associationId"),
        raw.get("clubId"),
        raw.get("venueId"),
        raw.get("affiliationEvidenceId"),
        raw.get("eligibilityEvidenceId"),
        raw.get("trainingEvidenceId"),
    )
    if not all(_is_identifier(value) for value in identifiers):
        return None, _fingerprint(raw)
    return {key: raw[key] for key in _CLAIM_KEYS}, _fingerprint(raw)


def _matches_subject(record: _Evidence, claim: dict[str, str], kind: str) -> bool:
    if (
        record.kind != kind
        or record.association_id != claim["associationId"]
        or record.club_id != claim["clubId"]
    ):
        return False
    return kind != "training" or record.venue_id == claim["venueId"]


def _evidence_error_reason(errors: set[str]) -> str:
    for code in _ERROR_PRIORITY:
        if code in errors:
            return f"evidence_{code}"
    return "evidence_invalid"


def _training_period_block(
    record: _Evidence, evaluation_date: dt.date
) -> tuple[str, str] | None:
    period = record.raw.get("activityPeriod")
    if not isinstance(period, dict):
        return None
    status = period.get("status")
    if status in {"historical", "discontinued"}:
        return "reject", f"training_period_{status}"
    if status == "unclear":
        return "review", "training_period_unclear"
    ends_on = _parse_date(period.get("endsOn"))
    if ends_on is not None and ends_on < evaluation_date:
        return "reject", "training_period_expired"
    return None


def _component_status(
    claim: dict[str, str],
    records: list[_Evidence],
    records_by_id: dict[str, list[_Evidence]],
    kind: str,
    id_field: str,
    evaluation_date: dt.date,
) -> tuple[str, str, list[dict[str, Any]]]:
    selected_id = claim[id_field]
    selected = records_by_id.get(selected_id, [])
    relevant = [record for record in records if _matches_subject(record, claim, kind)]
    selected_basis: list[dict[str, Any]] = []

    if not selected:
        relevant_basis = [record.basis for record in relevant]
        relevant_basis.append(
            {"reference": {"kind": kind, "id": selected_id}, "resolution": "missing"}
        )
        return "review", f"missing_{kind}_evidence", relevant_basis
    if len(selected) > 1:
        selected_basis = [record.basis for record in relevant + selected]
        return "review", "duplicate_evidence_id", selected_basis
    record = selected[0]
    if record.kind != kind:
        selected_basis = [item.basis for item in relevant]
        selected_basis.append(record.basis)
        selected_basis.append(
            {"reference": {"kind": kind, "id": selected_id}, "resolution": "kind_mismatch"}
        )
        return "reject", "evidence_kind_mismatch", selected_basis
    if not _matches_subject(record, claim, kind):
        selected_basis = [item.basis for item in relevant]
        selected_basis.append(record.basis)
        selected_basis.append(
            {"reference": {"kind": kind, "id": selected_id}, "resolution": "endpoint_mismatch"}
        )
        return "reject", "evidence_endpoint_mismatch", selected_basis

    blockers = [
        status for item in relevant
        if (status := _evidence_blocker(item, evaluation_date)) is not None
    ]
    basis = [item.basis for item in relevant]
    if blockers:
        severity = {"reject": 0, "review": 1}
        status, reason = min(blockers, key=lambda issue: (severity[issue[0]], issue[1]))
        return status, reason, basis
    if kind == "eligibility" and record.finding == "restricted":
        return "would_accept", "junior_eligibility_restricted", basis
    return "would_accept", "all_required_evidence_confirmed", basis


def _evidence_blocker(record: _Evidence, evaluation_date: dt.date) -> tuple[str, str] | None:
    if not record.clean:
        return "review", _evidence_error_reason(record.errors)
    kind = record.kind
    finding = record.finding
    if kind == "affiliation":
        if finding == "wrong_subject":
            return "reject", "affiliation_wrong_subject"
        if finding == "unclear":
            return "review", "affiliation_unclear"
    elif kind == "eligibility":
        if finding == "ineligible":
            return "reject", "eligibility_ineligible"
        if finding == "unknown":
            return "review", "eligibility_unknown"
    elif kind == "training":
        if finding in _TRAINING_HARD_NEGATIVES:
            return "reject", f"training_{finding}"
        if finding == "unclear":
            return "review", "training_unclear"
        if record.contradiction:
            return "review", "training_context_contradiction"
        period = record.basis.get("activityPeriod") or {}
        status = period.get("status")
        if status in {"historical", "discontinued"}:
            return "reject", f"training_period_{status}"
        if status == "unclear":
            return "review", "training_period_unclear"
        end = _parse_date(period.get("endsOn"))
        if end is not None and end < evaluation_date:
            return "reject", "training_period_expired"
    return None


def _decision(
    claim: dict[str, str] | None,
    claim_fingerprint: str,
    result: str,
    reason: str,
    basis: list[dict[str, Any]],
    evaluation_date: dt.date,
) -> dict[str, Any]:
    normalised_basis = sorted(
        basis,
        key=lambda item: hashlib.sha256(_canonical_bytes(item)).hexdigest(),
    )
    evidence_basis = {"relevantEvidenceAndVerification": normalised_basis}
    evidence_version = _sha256(_canonical_bytes(evidence_basis))
    decision_basis = {
        "ruleVersion": RULE_VERSION,
        "evaluationDate": evaluation_date.isoformat(),
        "claim": claim if claim is not None else {"malformedFingerprint": claim_fingerprint},
        "evidenceVersion": evidence_version,
        "outcome": {"result": result, "reason": reason},
    }
    decision_key = _sha256(_canonical_bytes(decision_basis))
    reopen_on = {
        "on": "decision_relevant_evidence_verification",
        "ruleVersion": RULE_VERSION,
        "evaluationDate": evaluation_date.isoformat(),
    }
    decision: dict[str, Any] = {
        "decisionKey": decision_key,
        "result": result,
        "reason": reason,
        "mode": MODE,
        "ruleVersion": RULE_VERSION,
        "evidenceVersion": evidence_version,
        "associationId": None,
        "clubId": None,
        "venueId": None,
        "reopenOn": reopen_on,
    }
    if claim is not None:
        decision.update(
            associationId=claim["associationId"],
            clubId=claim["clubId"],
            venueId=claim["venueId"],
        )
    return decision


def assess(
    claims: Any,
    evidence: Any,
    evidence_dir: Path,
    evaluation_date: dt.date,
) -> dict[str, Any]:
    """Assess claims in shadow mode without network or public-output writes."""

    if not isinstance(evaluation_date, dt.date) or isinstance(evaluation_date, dt.datetime):
        raise ClaimGateError("invalid_evaluation_date")
    evidence_directory = Path(evidence_dir)

    raw_claims: list[Any] = []
    claims_document_valid = (
        isinstance(claims, dict)
        and set(claims) == {"schemaVersion", "claims"}
        and claims.get("schemaVersion") == SCHEMA_VERSION
        and type(claims.get("schemaVersion")) is int
        and isinstance(claims.get("claims"), list)
    )
    if claims_document_valid:
        raw_claims = claims["claims"]

    evidence_document_valid = (
        isinstance(evidence, dict)
        and set(evidence) == {"schemaVersion", "evidence"}
        and evidence.get("schemaVersion") == SCHEMA_VERSION
        and type(evidence.get("schemaVersion")) is int
        and isinstance(evidence.get("evidence"), list)
    )

    records: list[_Evidence] = []
    duplicate_ids: set[str] = set()
    if evidence_document_valid:
        seen_ids: set[str] = set()
        for raw in evidence["evidence"]:
            candidate_id = raw.get("id") if isinstance(raw, dict) else None
            if _is_identifier(candidate_id):
                if candidate_id in seen_ids:
                    duplicate_ids.add(candidate_id)
                seen_ids.add(candidate_id)
        records = [
            _normalise_evidence(raw, index, evidence_directory, evaluation_date, duplicate_ids)
            for index, raw in enumerate(evidence["evidence"])
        ]

    records_by_id: dict[str, list[_Evidence]] = {}
    for record in records:
        if record.record_id is not None:
            records_by_id.setdefault(record.record_id, []).append(record)

    decisions: list[dict[str, Any]] = []
    if not claims_document_valid:
        decisions.append(
            _decision(
                None,
                _fingerprint({"document": "invalid"}),
                "reject",
                "invalid_claims_document",
                [{"document": "claims_invalid"}],
                evaluation_date,
            )
        )
    else:
        for raw_claim in raw_claims:
            claim, claim_fingerprint = _normalise_claim(raw_claim)
            if claim is None:
                decisions.append(
                    _decision(
                        None,
                        claim_fingerprint,
                        "reject",
                        "invalid_claim",
                        [{"document": "claim_invalid"}],
                        evaluation_date,
                    )
                )
                continue
            if not evidence_document_valid:
                decisions.append(
                    _decision(
                        claim,
                        claim_fingerprint,
                        "review",
                        "invalid_evidence_document",
                        [{"document": "evidence_invalid"}],
                        evaluation_date,
                    )
                )
                continue

            components = [
                _component_status(
                    claim,
                    records,
                    records_by_id,
                    "affiliation",
                    "affiliationEvidenceId",
                    evaluation_date,
                ),
                _component_status(
                    claim,
                    records,
                    records_by_id,
                    "eligibility",
                    "eligibilityEvidenceId",
                    evaluation_date,
                ),
                _component_status(
                    claim,
                    records,
                    records_by_id,
                    "training",
                    "trainingEvidenceId",
                    evaluation_date,
                ),
            ]
            if any(component[0] == "reject" for component in components):
                result = "reject"
            elif any(component[0] == "review" for component in components):
                result = "review"
            else:
                result = "would_accept"
            reason = next(component[1] for component in components if component[0] == result)
            if result == "would_accept" and components[1][1] == "junior_eligibility_restricted":
                reason = components[1][1]
            basis = [item for component in components for item in component[2]]
            decisions.append(
                _decision(
                    claim,
                    claim_fingerprint,
                    result,
                    reason,
                    basis,
                    evaluation_date,
                )
            )

    outcomes = {
        "would_accept": sum(item["result"] == "would_accept" for item in decisions),
        "review": sum(item["result"] == "review" for item in decisions),
        "reject": sum(item["result"] == "reject" for item in decisions),
    }
    return {
        "mode": MODE,
        "decisions": decisions,
        "counts": {"candidates": len(raw_claims), **outcomes},
    }


def _normalise_project_input(path: Path) -> Path:
    candidate = Path(os.path.normpath(os.fspath(path)))
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
        candidate = Path(os.path.normpath(os.fspath(candidate)))
    try:
        candidate.relative_to(PROJECT_ROOT)
    except ValueError:
        raise ClaimGateError("input_path_invalid") from None
    current = PROJECT_ROOT
    for part in candidate.relative_to(PROJECT_ROOT).parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            raise ClaimGateError("input_path_invalid") from None
        except OSError:
            raise ClaimGateError("input_path_invalid") from None
        if stat.S_ISLNK(info.st_mode):
            raise ClaimGateError("input_path_invalid")
    return candidate


def _load_project_input(path: Path) -> tuple[Any, tuple[int, int]]:
    candidate = _normalise_project_input(path)
    flags = os.O_RDONLY | os.O_NONBLOCK
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(candidate, flags)
    except OSError:
        raise ClaimGateError("input_file_invalid") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ClaimGateError("input_file_invalid")
        with open(descriptor, "rb", closefd=False) as source:
            raw = source.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ClaimGateError("input_file_invalid")
        return loads_json_no_duplicates(raw), (info.st_dev, info.st_ino)
    except OSError:
        raise ClaimGateError("input_file_invalid") from None
    finally:
        os.close(descriptor)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ClaimGateError("invalid_arguments")


def _parse_cli_date(value: str) -> dt.date:
    parsed = _parse_date(value)
    if parsed is None:
        raise ClaimGateError("invalid_evaluation_date")
    return parsed


def _build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(description="Assess private Basketball V2 claims in shadow mode.")
    parser.add_argument("--claims", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--evaluation-date", required=True)
    parser.add_argument("--write-ledger", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(argv)
        evaluation_date = _parse_cli_date(args.evaluation_date)
        claims_path = Path(args.claims)
        evidence_path = Path(args.evidence)
        claims, claims_identity = _load_project_input(claims_path)
        evidence, evidence_identity = _load_project_input(evidence_path)
        if claims_identity == evidence_identity:
            raise ClaimGateError("input_files_not_distinct")
        result = assess(claims, evidence, evidence_path.parent, evaluation_date)
        if args.write_ledger:
            ledger_result = record_decisions(LEDGER_PATH, result["decisions"])
            result["ledger"] = {"written": True, **ledger_result}
        else:
            reuse = inspect_reuse(LEDGER_PATH, result["decisions"])
            result["ledger"] = {
                "written": False,
                "reused": reuse["reused"],
                "pending": reuse["pending"],
            }
        sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
        return 0
    except (ClaimGateError, LedgerError):
        sys.stderr.write('{"error":"claim_gate_failed"}\n')
        return 2
    except Exception:
        sys.stderr.write('{"error":"claim_gate_failed"}\n')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
