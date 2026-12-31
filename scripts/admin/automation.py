"""Local Admin candidate generation. Source acquisition never writes approved data."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import date
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
import stat
import uuid
from urllib.parse import urlsplit

from scripts.v2 import claim_gate, discovery, geocoding, semantic_api, semantic_shadow

# The V2 combiner also serves as a standalone script with sibling imports.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2"))
from scripts.v2 import combine

CHECKED_AT = "2026-12-01"
TEST_ROOT = "https://basketball-admin.example.test"
SCOPES = {
    "full": {"associations", "clubs", "evidence", "venues", "clubVenues"},
    "clubs": {"associations", "clubs"},
    "venues": {"evidence", "venues", "clubVenues"},
}
FIXTURE_SOURCE = (
    "<main><p>Fixture Association affiliates Fixture Juniors.</p>"
    "<p>Fixture Juniors fields junior basketball teams.</p>"
    "<p>Fixture Juniors teams train at Fixture Community Hall.</p></main>"
)
# Independently bound findings for the synthetic fixture only.
FIXTURE_FINDINGS = (
    ("affiliation", "confirmed", "Fixture Association affiliates Fixture Juniors."),
    ("eligibility", "confirmed", "Fixture Juniors fields junior basketball teams."),
    ("training", "ordinary_training", "Fixture Juniors teams train at Fixture Community Hall."),
)
MOCK_MIN_NANO_USD = 1_000_000


def label(value):
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def destination(value):
    if not value.startswith(("https://", "http://")):
        return None
    result = discovery.clean_url(value)
    parsed = urlsplit(result)
    if parsed.query or parsed.username or parsed.password or "." not in parsed.hostname:
        raise ValueError("Use an official website URL without a query or credentials")
    return result


def identity_key(url):
    parsed = urlsplit(url)
    return (parsed.hostname.removeprefix("www."), parsed.path.rstrip("/"))


def targets_for(request, baseline):
    rows = request.get("targetAssociations", baseline["associations"])
    if request.get("batch"):
        return [(row["name"], row.get("sourceUrl"), row) for row in rows]
    target = request.get("target", "")
    if not isinstance(target, str) or not target.strip() or len(target) > 300:
        raise ValueError("Enter an Association name or official website")
    target = target.strip()
    url = destination(target)
    if not url and any(c in target for c in "/\\:@"):
        raise ValueError("Enter an Association name or valid official website")
    matches = [row for row in rows if (
        row.get("sourceUrl") and identity_key(row["sourceUrl"]) == identity_key(url) if url
        else label(row["name"]) == label(target) or row["id"] == target
    )]
    if url and not matches and not identity_key(url)[1]:
        homepage = identity_key(url)[0]
        matches = [row for row in rows if row.get("sourceUrl") and identity_key(row["sourceUrl"])[0] == homepage]
    if len(matches) > 1:
        raise ValueError("Association identity is ambiguous")
    if matches:
        row = matches[0]
        return [(row["name"], row.get("sourceUrl"), row)]
    name = urlsplit(url).hostname.split(".")[0].replace("-", " ").title() if url else target
    return [(name, url, None)]


@contextmanager
def fixture_directory(private_dir, private_fd, name="fixture-evidence"):
    """Anchor synthetic evidence writes to the environment's directory handle."""
    directory = Path(private_dir) / name
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as handles:
        current = private_fd
        if current is None:
            private = Path(private_dir).absolute()
            relative = private.relative_to(combine.ROOT)
            if not relative.parts or ".." in relative.parts:
                raise ValueError("Invalid fixture evidence directory")
            current = os.open(combine.ROOT, flags)
            handles.callback(os.close, current)
            for part in relative.parts:
                current = os.open(part, flags, dir_fd=current)
                handles.callback(os.close, current)
        try:
            os.mkdir(directory.name, mode=0o700, dir_fd=current)
        except FileExistsError:
            pass
        evidence_fd = os.open(directory.name, flags, dir_fd=current)
        handles.callback(os.close, evidence_fd)
        yield directory, evidence_fd


def fixture_gate(private_dir, private_fd, association_id, club_id, venue_id, source_url):
    from output_paths import local_path

    body = FIXTURE_SOURCE.encode()
    key = sha256(body).hexdigest()
    source = key + ".html"
    with fixture_directory(private_dir, private_fd) as (directory, evidence_fd):
        try:
            handle = os.open(source, os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL,
                             0o600, dir_fd=evidence_fd)
        except FileExistsError:
            try:
                handle = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                 dir_fd=evidence_fd)
            except OSError as error:
                raise ValueError("Unsafe fixture evidence") from error
            with os.fdopen(handle, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != len(body):
                    raise ValueError("Unsafe fixture evidence")
        else:
            with os.fdopen(handle, "wb") as stream:
                stream.write(body)
        # Claim Gate supports a read-only pathname. Verify it still identifies
        # the anchored cache before asking the gate to verify exact source bytes.
        current = local_path(combine.ROOT, directory).stat()
        anchored = os.fstat(evidence_fd)
        if (current.st_dev, current.st_ino) != (anchored.st_dev, anchored.st_ino):
            raise ValueError("Fixture evidence directory changed")
    evidence = []
    for kind, finding, fragment in FIXTURE_FINDINGS:
        raw = fragment.encode()
        start = body.index(raw)
        record = {
            "id": kind, "kind": kind, "associationId": association_id, "clubId": club_id,
            "sourceUrl": source_url, "sourceAuthority": "official_association",
            "bodyPath": source, "sourceSha256": key, "checkedAt": CHECKED_AT + "T10:00:00+10:00",
            "span": [start, start + len(raw)], "contextSpan": [0, len(body)],
            "contextSha256": key, "extractionMethod": "deterministic_rule",
            "extractionVersion": "admin-fixture-1", "finding": finding,
        }
        if kind == "training":
            record["venueId"] = venue_id
            record["activityPeriod"] = {"status": "undated"}
        evidence.append(record)
    claim = {
        "associationId": association_id, "clubId": club_id, "venueId": venue_id,
        "activityType": "regular_team_training", "affiliationEvidenceId": "affiliation",
        "eligibilityEvidenceId": "eligibility", "trainingEvidenceId": "training",
    }
    result = claim_gate.assess({"schemaVersion": 1, "claims": [claim]}, {
        "schemaVersion": 1, "evidence": evidence
    }, directory, date.fromisoformat(CHECKED_AT))
    return result["decisions"][0]


def fixture_point(source, alternate):
    coords = {"features": [{
        "attributes": {"name": "Fixture Community Hall"},
        "geometry": {"x": 153.021 if alternate else 153.02, "y": -27.47},
    }], "spatialReference": {"wkid": 4326}}
    x, y, _ = geocoding.official_point({"html": json.dumps(coords)}, {
        "sourceType": "verified_open_geospatial_fallback",
        "identityFields": {"name": ["Fixture Community Hall"]},
    })
    return {
        "longitude": x, "latitude": y, "source": "Synthetic test geocoding fixture",
        "sourceUrl": source + "/coordinates", "sourceType": "verified_open_geospatial_fallback",
        "precision": "property", "attribution": "Synthetic fixture", "licence": "Test fixture",
        "licenceUrl": TEST_ROOT + "/licence", "checkedAt": CHECKED_AT,
        "verificationStatus": "verified", "matchedAddress": "10 Fixture Street, Brisbane QLD 4000",
    }


def fixture_rows(name, url, existing, private_dir, private_fd, alternate):
    key = sha256((existing["id"] if existing else label(name)).encode()).hexdigest()[:12]
    aid = existing["id"] if existing else "association-fixture-" + key
    if existing:
        # The same input, selected by name, ID or URL, keeps all dependent IDs.
        key = aid.removeprefix("association-fixture-") if aid.startswith("association-fixture-") else key
    cid, vid, rid, eid = (f"{prefix}-fixture-{key}" for prefix in ("club", "venue", "training", "evidence"))
    url = url or TEST_ROOT + "/associations/" + key
    source = TEST_ROOT + "/" + key + "/directory"
    gate = fixture_gate(private_dir, private_fd, aid, cid, vid, source)
    if gate["result"] != "would_accept":
        raise ValueError("Synthetic Claim Gate failed: " + gate["reason"])
    point = fixture_point(TEST_ROOT + "/" + key, alternate)
    return {
        "associations": [{"id": aid, "name": name, "sourceUrl": url, "checkedAt": CHECKED_AT}],
        "clubs": [{
            "id": cid, "name": "Fixture Juniors Revised" if alternate else "Fixture Juniors",
            "associationId": aid, "website": TEST_ROOT + "/" + key + ("/updated-club" if alternate else "/club"),
            "sourceUrl": source, "checkedAt": CHECKED_AT, "eligibilityNote": None,
            "trainingInvestigationStatus": "confirmed_regular", "officialEntries": [{
                "type": "website", "url": TEST_ROOT + "/" + key + ("/updated-club" if alternate else "/club"),
            }],
        }],
        "venues": [{
            "id": vid, "name": "Fixture Community Hall", "address": point["matchedAddress"],
            "suburb": "Brisbane", "addressSourceUrl": TEST_ROOT + "/" + key + "/address",
            "geocodingStatus": "verified", "coordinates": point,
        }],
        "clubVenues": [{
            "id": rid, "clubId": cid, "venueId": vid, "activityType": "regular_team_training",
            "sourceUrl": source, "checkedAt": CHECKED_AT, "evidenceStatus": "confirmed_regular",
            "evidenceId": eid,
        }],
        "evidence": [{
            "id": eid, "kind": "training_relationship", "clubId": cid, "venueId": vid,
            "sourceUrl": source, "checkedAt": CHECKED_AT, "status": "confirmed_regular",
        }],
    }


def operations(rows, baseline, scope, unchanged=None):
    result = []
    for group, values in rows.items():
        if group not in SCOPES[scope]:
            continue
        old = {row["id"]: row for row in baseline.get(group, [])}
        for row in values:
            if row != old.get(row["id"]):
                result.append({"group": group, "id": row["id"], "action": "upsert",
                               "before": old.get(row["id"]), "value": row})
            elif unchanged is not None:
                unchanged.append({"group": group, "id": row["id"], "name": row.get("name", row["id"])})
    return result


def read_local(path, limit):
    """Open a bounded, single-link regular intake file."""
    from output_paths import local_path

    path = local_path(combine.ROOT, path)
    handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(handle, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError("Unsafe automation input")
        body = stream.read(limit + 1)
    if len(body) > limit:
        raise ValueError("Automation input exceeded its size limit")
    return body


class ReviewedLocationCache:
    """Read only bounded, checksum-verified captures from the reviewed intake."""

    def __init__(self, directory):
        self.directory = directory

    def get(self, url):
        key = sha256(url.encode()).hexdigest()
        packet = claim_gate.loads_json_no_duplicates(
            read_local(self.directory / (key + ".json"), 2 * 1024 * 1024)
        )
        if packet["url"] != url or sha256(packet["html"].encode()).hexdigest() != packet["sha256"]:
            raise ValueError("Location capture hash does not match")
        combine.checked_date(packet["checkedAt"])
        return packet


class NoAddressIndex:
    @staticmethod
    def match(_address):
        return None, "unmatched"


def training_rows(case, training, association, records, capture_cache):
    """Project only gate-admitted training with separately verified location evidence."""
    if training["result"] != "would_accept":
        raise ValueError(training["reason"])
    gate = next((row for row in case.get("gateRecords", [])
                 if row["decisionKey"] == training.get("decisionKey")
                 and row["result"] == "would_accept"), None)
    if gate is None or gate["associationId"] != association["id"]:
        raise ValueError("Training evidence is incomplete")
    club_id, venue_id = gate["clubId"], gate["venueId"]
    row_id = sha256((club_id + "|" + venue_id).encode()).hexdigest()[:24]
    venue = {"id": venue_id, "name": training["venue"], "address": "",
             "coordinates": None, "geocodingStatus": "pending_location"}
    matches = [item for item in records if item.get("venueId") == venue_id]
    address = training.get("address")
    if address and len(matches) == 1:
        located = {**venue}
        record = dict(matches[0])
        if not record.get("coordinateSha256"):
            record.pop("coordinateUrl", None)
        try:
            geocoding.resolve(located, [address], capture_cache, NoAddressIndex(), [record])
        except (ValueError, KeyError, TypeError, OSError, claim_gate.ClaimGateError):
            pass
        if located.get("address"):
            venue = {key: value for key, value in located.items() if key in combine.FIELDS["venues"].split()}
            if venue.get("coordinates"):
                venue["coordinates"] = {key: value for key, value in venue["coordinates"].items()
                                        if key in combine.FIELDS["coordinates"].split()}
    source = training["evidence"]
    basis = {"clubId": club_id, "venueId": venue_id, "sourceUrl": source["sourceUrl"],
             "checkedAt": source["checkedAt"]}
    evidence = {**basis, "id": "evidence-admin-" + row_id, "kind": "training_relationship",
                "status": "confirmed_regular"}
    relation = {**basis, "id": "training-admin-" + row_id, "activityType": "regular_team_training",
                "evidenceStatus": "confirmed_regular", "evidenceId": evidence["id"]}
    for group, row in (("venues", venue), ("evidence", evidence), ("clubVenues", relation)):
        combine.check_public_row(group, row)
    return venue, evidence, relation


class AdminSemanticSettings(semantic_api.Settings):
    def __init__(self, ledger, estimate, should_cancel, *, thinking=True):
        super().__init__(profile="p3", max_tokens=8192, timeout=90, thinking=thinking, retry_truncated=True)
        object.__setattr__(self, "ledger", ledger)
        object.__setattr__(self, "estimate", estimate)
        object.__setattr__(self, "should_cancel", should_cancel)

    def budget(self):
        return self.ledger, 100, self.estimate

    def cache_root(self, ledger):
        return ledger.parent

    def cancelled(self):
        return self.should_cancel()


def reviewed_intake(private_dir, name, url, existing, scope, amount, live, cancelled, run_state, job_key, baseline):
    """Process only an independently reviewed, project-private Semantic Shadow bundle.

    No browser-supplied URL is fetched. Reviewed context transfers retain Semantic
    Shadow's hash-bound approval checks and use the existing ledger reservations.
    """
    from output_paths import local_path

    key_source = existing["id"] if existing else url or label(name)
    key = sha256(key_source.encode()).hexdigest()
    intake = Path(private_dir) / "automation-intake" / key
    try:
        packet = claim_gate.loads_json_no_duplicates(read_local(intake / "packet.json", 8 * 1024 * 1024))
    except FileNotFoundError:
        return {}, [{"reason": "No current reviewed source bundle for this Association"}]
    if packet.get("schemaVersion") != 1:
        raise ValueError("Unrecognized automation intake")
    association = packet["association"]
    combine.check_public_row("associations", association)
    if (not association.get("id") or not association.get("checkedAt") or not association.get("sourceUrl")
            or (existing and association["id"] != existing["id"])
            or (not existing and url and identity_key(url) != identity_key(association["sourceUrl"]))
            or (not existing and not url and label(name) != label(association["name"]))):
        raise ValueError("Intake Association binding does not match the request")
    if existing and association["checkedAt"][:10] < existing["checkedAt"][:10]:
        return {}, [{"reason": "Reviewed source bundle predates approved Association data"}]
    evidence_dir = local_path(combine.ROOT, intake / "evidence")
    ledger = local_path(combine.ROOT, Path(private_dir) / "semantic-api" / key / job_key)
    settings = AdminSemanticSettings(ledger, amount, cancelled)
    batch = packet["batch"]
    evaluation_date = date.today()
    if not isinstance(batch.get("cases"), list) or len(batch["cases"]) > 100:
        raise ValueError("Invalid reviewed source case count")
    # Reject an invalid subject before considering any external context transfer.
    if any(case.get("club", {}).get("associationId") != association["id"] for case in batch["cases"]):
        raise ValueError("Intake contains Clubs from another Association")
    # Evaluate as a batch so Semantic Shadow can detect cross-Club entry conflicts.
    outcome = semantic_shadow.run(
        batch, packet["reviews"], evaluation_date, evidence=packet.get("evidence"),
        evidence_dir=evidence_dir, settings=settings,
        live=live and amount > 0 and not cancelled(), transfer=packet.get("transfer"),
    )
    rows = {key: [] for key in combine.GROUPS if key in SCOPES["full"]}
    reviews = []
    locations = packet.get("locations", [])
    cache = ReviewedLocationCache(intake / "location-cache")
    old_relations = {(row["clubId"], row["venueId"]): row for row in baseline.get("clubVenues", [])
                     if combine.active(row)}
    old_venues = {row["id"]: row for row in baseline.get("venues", [])}
    already_known = {row["id"] for row in baseline.get("clubs", []) if row["associationId"] == association["id"]}
    for case in outcome["cases"]:
        analysis = case.get("analysis", {})
        attempts = analysis.get("attempts", [])
        run_state["semanticRequests"] += len(attempts)
        for attempt in attempts:
            observed = attempt.get("usage", {}).get("estimatedUSD")
            if observed is not None:
                run_state["estimatedCostUsd"] += observed
            run_state.setdefault("usage", []).append({
                "status": attempt.get("status"), "estimatedUsd": observed,
                "reservationUsd": attempt["reserveNanoUSD"] / 1e9,
            })
        if (analysis.get("status") not in (None, "structured_only", "cache_hit", "live_ok")
                or case.get("invalid") or case.get("error")):
            reviews.append({"reason": "Semantic review required: " + (
                analysis.get("status") if analysis.get("status") not in (None, "structured_only", "cache_hit", "live_ok")
                else "invalid or unbound claim"
            )})
        directory = case.get("directory", {})
        directory_evidence = directory.get("evidence") or {}
        if (
            directory.get("result") != "would_accept" or directory.get("identityReview")
            or identity_key(directory_evidence.get("sourceUrl", association["sourceUrl"]))[0]
            != identity_key(association["sourceUrl"])[0]
        ):
            reviews.append({"reason": "Club affiliation or identity requires review"})
            continue
        junior = case["junior"].get("juniorEligibility")
        if junior == "ineligible":
            reviews.append({"reason": "Club is outside confirmed junior eligibility"})
            continue
        official = [{"type": row["entryType"], "url": row["url"]} for row in case["entries"]
                    if row["result"] == "would_accept"]
        if any(row["result"] != "would_accept" for row in case["entries"]):
            reviews.append({"reason": "One or more official entries require independent attribution"})
        if junior != "eligible":
            reviews.append({"reason": "Club junior eligibility requires verification"})
        if scope != "venues":
            club = directory["club"]
            source_url = directory_evidence["sourceUrl"]
            rows["clubs"].append({
                "id": club["id"], "name": club["name"], "associationId": association["id"],
                "checkedAt": directory_evidence["checkedAt"], "sourceUrl": source_url,
                "officialEntries": official,
                "website": next((row["url"] for row in official if row["type"] == "website"), None),
                "eligibilityNote": None if junior == "eligible" else "Junior eligibility has not been verified",
            })
        if scope != "clubs":
            for training in case.get("training", []):
                if scope == "venues" and directory["club"]["id"] not in already_known:
                    reviews.append({"reason": "Establish the Club identity before updating training venues"})
                    continue
                if training["result"] != "would_accept":
                    reviews.append({"reason": training["reason"]})
                    continue
                try:
                    venue, evidence, relation = training_rows(
                        case, training, association, locations, cache
                    )
                except (ValueError, KeyError, TypeError, OSError, claim_gate.ClaimGateError):
                    reviews.append({"reason": "Training evidence could not be projected safely"})
                    continue
                old_venue = old_venues.get(venue["id"])
                if old_venue and (label(old_venue["name"]) != label(venue["name"])
                                  or (old_venue["address"] and venue["address"] and label(old_venue["address"]) != label(venue["address"]))):
                    reviews.append({"reason": "Verified physical identity differs from the current venue"})
                    continue
                old_point = (old_venue or {}).get("coordinates") or {}
                point = venue.get("coordinates")
                if not point:
                    reviews.append({"reason": "Verified training retained; physical location pending",
                                    "venueId": venue["id"]})
                    if old_venue:
                        venue = old_venue
                elif old_point.get("checkedAt", "")[:10] > point["checkedAt"][:10]:
                    reviews.append({"reason": "Coordinate evidence predates approved data"})
                    venue = old_venue
                old = old_relations.get((relation["clubId"], relation["venueId"]))
                if old:
                    if relation["checkedAt"][:10] < old["checkedAt"][:10]:
                        reviews.append({"reason": "Training evidence predates approved data"})
                        continue
                    relation["id"] = old["id"]
                matching = next((item for item in rows["venues"] if item["id"] == venue["id"]), None)
                if matching is not None and matching != venue:
                    reviews.append({"reason": "Shared physical venue has conflicting location evidence"})
                    continue
                if matching is None:
                    rows["venues"].append(venue)
                rows["evidence"].append(evidence)
                rows["clubVenues"].append(relation)
    if rows["clubs"]:
        rows["associations"].append(association)
    return rows, reviews

def merge_reviewed_clubs(rows, baseline, review):
    from scripts.admin.overrides import effective_official_entries, normalized_url

    existing = {row["id"]: row for row in baseline.get("clubs", [])}
    accepted = []
    for new in rows.get("clubs", []):
        old = existing.get(new["id"])
        if old and (new["associationId"] != old["associationId"] or new["checkedAt"][:10] < old["checkedAt"][:10]):
            review.append({"reason": "Reviewed Club conflicts with its current identity or newer evidence"})
            continue
        # Absence in a bounded capture never deletes an existing official entry
        # or replaces independently verified junior eligibility.
        if old:
            changes = dict(new)
            new_entries = changes.pop("officialEntries")
            if new_entries:
                links = {normalized_url(row["url"]): row for row in effective_official_entries(old)}
                links.update({normalized_url(row["url"]): row for row in new_entries})
                changes["officialEntries"] = list(links.values())
            if new["eligibilityNote"] is not None:
                changes.pop("eligibilityNote")
            if new["website"] is None:
                changes.pop("website")
            new = {**old, **changes}
        accepted.append(new)
    if "clubs" in rows:
        rows["clubs"] = accepted
    return rows


def bind_capture(capture, fragment, private_dir, private_fd):
    key = capture["sha256"] + ".txt"
    data = capture["text"].encode()
    with fixture_directory(private_dir, private_fd, "review-evidence") as (_, fd):
        try:
            handle = os.open(key, os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL,
                             0o600, dir_fd=fd)
        except FileExistsError:
            pass  # The review and Claim Gate verify the existing bytes.
        else:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
    return {key: capture[key] for key in ("url", "sha256", "checkedAt", "authority")} | {
        "bodyPath": key, "fragment": fragment,
        "captureSha256": capture.get("captureSha256", capture["sha256"]),
    }


def bound_source(binding, private_dir):
    body = read_local(Path(private_dir) / "review-evidence" / binding["bodyPath"], 2 * 1024 * 1024)
    if sha256(body).hexdigest() != binding["sha256"]:
        raise ValueError("Captured source changed")
    return {**binding, "capture": {**binding, "text": body.decode()}}


YOUTH = re.compile(r"\b(?:junior (?:basketball|teams?|players?|club)|under (?:1[0268]|[68])|u1[0268])\b", re.I)


def training_venue_name(value, source):
    """Separate an explicitly labelled physical address from a venue name.

    Keep ambiguous text unchanged for review; never infer the address itself.
    """
    from scripts.admin.location import bound_address

    value = value.strip(" ,")
    name, separator, suffix = value.partition(":")
    if separator and name.strip():
        address = bound_address(name.strip(), {"sourceUrl": source, "quote": value})
        if address and address["address"].casefold() == suffix.strip().casefold():
            return name.strip()
    return value


def venue_case(club, venue_name, baseline):
    matches = [row for row in baseline["venues"] if label(row["name"]) == label(venue_name)]
    ids = {row["id"] for row in matches}
    related = [row for row in baseline["clubVenues"] if row["clubId"] == club["id"]
               and row["venueId"] in ids and combine.active(row)]
    if matches and len(related) != 1:
        raise ValueError("Possible existing venue requires physical identity review")
    existing = related[0] if related else None
    venue_id = existing["venueId"] if existing else "venue-live-" + sha256(
        (club["associationId"] + "|" + label(venue_name)).encode()).hexdigest()[:24]
    facts = {"club": club, "venueId": venue_id, "venueName": venue_name, "knownVenue": bool(existing)}
    if existing:
        facts["relationId"] = existing["id"]
        facts["locationReuse"] = next(venue for venue in matches if venue["id"] == venue_id)
    return facts


def semantic_training_reviews(transfer, outcome, baseline, private_dir):
    from scripts.admin.review import make_training_item

    facts = transfer["facts"]
    if (not facts.get("bindings") or outcome.get("invalid")
        or outcome.get("directory", {}).get("identityReview")
        or {"training", "identity", "eligibility"}.intersection(outcome.get("conflicts", ()))
        or outcome["analysis"]["status"] not in {"live_ok", "cache_hit"}):
        return []
    refs = facts["bindings"]
    approved = facts["case"]["sources"][0]
    original = bound_source(refs["training"], private_dir)

    def from_model(proof):
        if proof["sourceId"] != approved["id"] or proof["sourceSha256"] != approved["sha256"]:
            raise ValueError("Model quotation is outside the approved input")
        raw = approved["body"].encode()
        lower, upper = proof["span"]
        if not (0 <= lower < upper <= len(raw)):
            raise ValueError("Invalid excerpt span")
        return {**original, "fragment": raw[lower:upper].decode()}

    affiliation = bound_source(refs["affiliation"], private_dir)
    eligibility = bound_source(refs["eligibility"], private_dir) if refs.get("eligibility") else None
    offers = outcome.get("junior", {}).get("candidates", [])
    if any(row.get("status") == "ineligible" or not row.get("consistent") for row in offers):
        return []
    if eligibility is None:
        for row in offers:
            if row.get("status") == "eligible" and row.get("scope") == "club" and row.get("evidence"):
                eligibility = from_model(row["evidence"])
                break
    if eligibility is None:
        return []
    pending = []
    for row in outcome["training"]:
        if (row.get("reason") not in {"training_attribution_or_conflict", "training_junior_unconfirmed",
                                     "training_independent_manifest_required"}
            or row.get("activity") != "regular" or row.get("subject") != "target"
            or row.get("relationship") != "active" or not row.get("evidence")):
            continue
        if any(other.get("reason") == "training_inactive" and label(other["venue"]) == label(row["venue"])
               for other in outcome["training"]):
            continue
        try:
            case = venue_case(facts["club"], row["venue"], baseline)
            case.update(endsOn=row.get("endsOn"), modelTrace={"transferId": transfer["id"],
                        "candidateHash": row["candidateHash"], "contextHash": facts["contextHash"], "analysisStatus": outcome["analysis"]["status"]})
            pending.append(make_training_item({"affiliation": affiliation, "eligibility": eligibility,
                                               "training": from_model(row["evidence"])}, case))
        except (ValueError, KeyError, TypeError):
            continue
    return pending


def training_reviews(subjects, captures, baseline, private_dir, private_fd, cancelled):
    from scripts.admin.review import make_inactive_item, make_training_item

    activities = re.compile(
        r"\b(?:regular(?: team)? (?:training|practice) (?:is |takes place )?at|"
        r"teams? train(?:s)? at|train(?:s)? (?:weekly |every \w+ )at) ([^.!?;]{4,100})",
        re.I,
    )
    known_venues = {row["id"]: row for row in baseline["venues"]}
    pending = []
    visited = set()

    for club_id, (club, affiliation, directory_fragment) in subjects.items():
        if cancelled():
            break
        lines = [(source, line) for source in captures for line in source["text"].splitlines()
                 if 15 < len(line) <= 500 and (
                     club["name"].casefold() in line.casefold() or
                     label(source.get("clubName", "")) == label(club["name"]))
                 and "[redacted]" not in line]
        eligible = next(((source, line) for source, line in lines if YOUTH.search(line)), None)
        for source, line in lines:
            for relation in baseline["clubVenues"]:
                if relation["clubId"] != club_id or not combine.active(relation):
                    continue
                venue = known_venues[relation["venueId"]]
                try:
                    item = make_inactive_item(source, club, relation, venue, line)
                except ValueError:
                    continue
                if item["id"] not in visited:
                    pending.append(item)
                    visited.add(item["id"])
            match = activities.search(line)
            if not match or not eligible:
                continue
            venue_name = training_venue_name(match[1], source["url"])
            if not re.search(r"\b(?:court|hall|stadium|centre|center|school|college|arena)s?\b", venue_name, re.I):
                continue
            try:
                facts = venue_case(club, venue_name, baseline)
                proofs = {"affiliation": (affiliation, directory_fragment), "eligibility": eligible,
                          "training": (source, line)}
                item = make_training_item({kind: bound_source(bind_capture(capture, fragment, private_dir, private_fd),
                                                               private_dir)
                                           for kind, (capture, fragment) in proofs.items()}, facts)
            except (ValueError, OSError):
                continue
            if item["id"] not in visited:
                pending.append(item)
                visited.add(item["id"])
    return pending


PROFILE_PATH = re.compile(r"^/(?:club|clubs|our-clubs)/[^/]+/?$", re.I)
JUNIOR_DIRECTORY = re.compile(r"^affiliated junior clubs(?:\s*-\s*[^<]+)?$", re.I)
JUNIOR_TRAINING_VENUE = re.compile(
    r"^U(?:8|9|10|11|12|13|14|15|16|17)s?(?:\s*[-–]\s*U(?:8|9|10|11|12|13|14|15|16|17)s?)?\s*:\s*(.+)$",
    re.I,
)


def verified_profile(link, club, directory, captures, association):
    """Check a named same-host directory href against the exact profile capture."""
    endpoint = link.get("url")
    if not endpoint:
        return None
    if (directory.get("authority") != "official_association"
            or identity_key(directory["url"])[0] != identity_key(association["sourceUrl"])[0]
            or identity_key(endpoint)[0] != identity_key(directory["url"])[0]
            or not PROFILE_PATH.fullmatch(urlsplit(endpoint).path)
            or not any(JUNIOR_DIRECTORY.fullmatch(line.strip()) for line in directory["text"].splitlines())):
        return None
    return next((source for source in captures if source.get("authority") == "official_club"
                 and source.get("type") == "html" and identity_key(source["url"]) == identity_key(endpoint)
                 and label(source.get("clubName", "")) == label(club["name"])
                 and source["text"].splitlines()
                 and label(re.split(r"\s+[-–|]\s+", source["text"].splitlines()[0], maxsplit=1)[0])
                 == label(club["name"])), None)


def verified_weekly_training(subjects, baseline, private_dir, private_fd, exclusions):
    """Narrow rule for a named junior group in a profile's weekly training block."""
    from scripts.admin.review import make_training_item, verified_training_candidates

    candidates = []
    facts = []
    pending = []
    seen_relations = set()
    for club, directory, fragment, profile in subjects:
        lines = profile["text"].splitlines()
        named = re.escape(club["name"])
        heading = re.compile(r"^" + named + r"\s+hosts? weekly training sessions? (?:at|in)\b", re.I)
        for index, line in enumerate(lines[:-2]):
            if line.casefold() != "weekly training days" or not heading.match(lines[index + 1]):
                continue
            # The named organisation and junior age/venue row must be in one
            # adjacent source block. Other footer, navigation and game venues do
            # not supply training evidence.
            match = JUNIOR_TRAINING_VENUE.fullmatch(lines[index + 2])
            if not match:
                continue
            venue_name = training_venue_name(match[1], profile["url"])
            try:
                case = venue_case(club, venue_name, baseline)
                if case.get("knownVenue"):
                    relation_id = case["relationId"]
                    if relation_id in exclusions or relation_id in seen_relations:
                        continue
                    approved = next(row for row in baseline["clubVenues"] if row["id"] == relation_id)
                    if approved["checkedAt"][:10] > profile["checkedAt"][:10]:
                        continue
                    case["verifiedRule"] = "admin-named-weekly-junior-profile-1"
                quote = "\n".join(lines[index:index + 3])
                # The directory supplies affiliation. The separate profile
                # supplies the junior age group and training activity.
                bindings = {"affiliation": (directory, fragment), "eligibility": (profile, lines[index + 2]),
                            "training": (profile, quote)}
                item = make_training_item({kind: bound_source(bind_capture(source, evidence, private_dir, private_fd),
                                                               private_dir)
                                           for kind, (source, evidence) in bindings.items()}, case)
                if not case.get("knownVenue"):
                    pending.append(item)
                    continue
                changes = verified_training_candidates(item, Path(private_dir) / "review-evidence")
            except (ValueError, OSError):
                pending.append({"reason": "Weekly junior training needs venue identity or evidence review",
                                "sourceUrl": profile["url"], "name": club["name"]})
                continue
            seen_relations.add(relation_id)
            candidates.extend(changes)
            facts.append((club, profile, venue_name, item["evidenceHash"]))
    return candidates, facts, pending


def verified_inactive_training(pending, profiles, baseline):
    """Only a scoped, explicit stop notice can automatically end known training."""
    changes = []
    accepted = set()
    for subject, _, _, profile in profiles:
        lines = profile["text"].splitlines()
        for item in pending:
            facts = item.get("facts", {})
            if (facts.get("kind") != "inactive_training" or facts["club"] != subject
                or facts["evidence"]["sourceSha256"] != profile["sha256"]):
                continue
            relation = facts["changes"][-1]["value"]
            venue = next((v for v in baseline["venues"] if v["id"] == relation["venueId"]), None)
            if venue is None:
                continue
            notice = f'{subject["name"]} no longer trains at {venue["name"]}.'.casefold()
            normalized = [line.casefold().strip() for line in lines]
            if (facts["evidence"]["quote"].casefold().strip() != notice
                or sum(venue["name"].casefold() in line for line in normalized) != 1
                or not any(heading in {"training update", "training notice"} and line == notice
                           for heading, line in zip(normalized, normalized[1:]))):
                continue
            accepted.add(item["id"])
            changes.extend({**change, "proof": {"verification": "deterministic_stop_notice",
                                               "evidenceHash": item["evidenceHash"],
                                               "sourceSha256": profile["sha256"]}}
                           for change in facts["changes"])
    return changes, accepted


FACT_NAME = re.compile(r"^[\w][\w .&’'()/-]{1,98}[\w.)]$", re.UNICODE)


def organizational_fact_packets(association, subjects, training):
    """Allowlist public organization facts. Original page text stays local."""
    training_by_club = {(club["id"], profile["sha256"]): (venue, proof)
                        for club, profile, venue, proof in training}
    for club, directory, _, profile in subjects:
        if not all(FACT_NAME.fullmatch(name) for name in (association["name"], club["name"])):
            continue
        parsed_sources = [urlsplit(source["url"]) for source in (directory, profile)]
        if any(url.scheme != "https" or url.query or url.fragment or url.username or url.password
               for url in parsed_sources):
            continue
        facts = [{"kind": "affiliation", "status": "listed_affiliated_junior_club"},
                 {"kind": "official_entry", "type": "association_profile"}]
        found = training_by_club.get((club["id"], profile["sha256"]))
        if found and FACT_NAME.fullmatch(found[0]):
            facts.append({"kind": "training", "venue": found[0], "activity": "ordinary_team_training",
                          "frequency": "weekly", "participantGroup": "junior",
                          "localProofHash": found[1]})
        packet = {
            "associationId": association["id"], "associationName": association["name"],
            "club": {"id": club["id"], "name": club["name"]},
            "source": {key: profile[key] for key in ("url", "sha256", "checkedAt")},
            "directory": {key: directory[key] for key in ("url", "sha256", "checkedAt")},
            "facts": facts,
        }
        if not semantic_shadow.CONFIDENTIAL.search(semantic_api.encode(packet).decode()):
            yield {"caseId": semantic_api.fingerprint(packet), **packet}


def public_investigation(name, url, existing, scope, baseline, cancelled, progress, private_dir, private_fd, paid, focus_club="", examination=None, semantic_facts=None, verified_changes=None):
    from scripts.admin.live_collect import collect
    from scripts.admin.review import make_item

    examination = examination if examination is not None else {}
    progress_key = existing["id"] if existing else url or label(name)
    investigation = collect(url or name, existing, scope=scope, cancelled=cancelled, progress=progress,
                            focus_club=focus_club, examined_clubs=examination.get(progress_key, []))
    if investigation.get("examinedClubs"):
        examination[progress_key] = sorted(set(examination.get(progress_key, [])) | set(investigation["examinedClubs"]))
        if investigation.get("association"):
            examination[investigation["association"]["id"]] = examination[progress_key]
    association = investigation.get("association")
    pending = list(investigation.get("reviews", []))
    rows = {group: [] for group in ("associations", "clubs")}
    if not association:
        return rows, pending, []
    combine.check_public_row("associations", association)
    if scope != "venues":
        rows["associations"].append(association)
    known = {label(row["name"]): row for row in baseline["clubs"]
             if row["associationId"] == association["id"]}
    captures = {
        (source.get("finalUrl", source["url"]), source["sha256"]):
        {**source, "url": source.get("finalUrl", source["url"])}
        for source in investigation.get("sources", []) if source.get("url") and source.get("sha256")
    }
    subject_sources = {}
    profiles = []
    automatic = []
    for link in investigation.get("clubLinks", []):
        if cancelled():
            break
        source_url = link["sourceUrl"]
        capture = captures.get((source_url, link["sourceSha256"]))
        if not capture:
            continue
        name = link["name"]
        prior = known.get(label(name))
        club_id = prior["id"] if prior else "club-admin-" + sha256(
            (association["id"] + "|" + label(name)).encode()
        ).hexdigest()[:24]
        club = {"id": club_id, "name": prior["name"] if prior else name,
                "associationId": association["id"], "sourceUrl": source_url,
                "checkedAt": capture["checkedAt"], "website": None,
                "officialEntries": [], "eligibilityNote": "Junior eligibility has not been verified"}
        subject = {key: club[key] for key in ("id", "name", "associationId")}
        change = {"group": "clubs", "id": club_id, "action": "upsert", "value": club}
        try:
            combine.check_public_row("clubs", club)
            item = make_item(capture, {"kind": "affiliation", "club": subject,
                                       "fragment": link["fragment"]}, change)
        except (ValueError, TypeError, KeyError):
            pending.append({"reason": "Directory entry requires source binding", "sourceUrl": source_url})
            continue
        subject_sources[club_id] = (subject, capture, link["fragment"])
        profile = verified_profile(link, subject, capture, list(captures.values()), association)
        if profile is not None:
            profiles.append((subject, capture, link["fragment"], profile))
            club["officialEntries"] = [{"type": "association_profile", "url": profile["url"]}]
        if scope == "venues":
            continue
        if prior or profile is not None or link.get("affiliationVerified") is True:
            if not any(row["id"] == club_id for row in rows["clubs"]):
                rows["clubs"].append(club)
        elif not prior:
            pending.append(item)
        endpoint = link.get("url")
        if endpoint and endpoint != source_url:
            destination_type = discovery.facebook_entry_type(endpoint)
            if destination_type is None and urlsplit(endpoint).hostname not in discovery.FB:
                destination_type = ("association_profile" if identity_key(endpoint)[0] == identity_key(source_url)[0]
                                    else "website")
            if destination_type and profile is None:
                offer = {"group": "clubs", "id": club_id, "action": "upsert",
                         "value": {"id": club_id, "officialEntries": [{"type": destination_type, "url": endpoint}]}}
                try:
                    pending.append(make_item(capture, {"kind": "official_entry", "club": subject,
                                                       "fragment": link["fragment"], "url": endpoint}, offer))
                except (ValueError, KeyError, TypeError):
                    pending.append({"reason": "Official link requires attribution", "sourceUrl": source_url})
    if scope != "clubs":
        pending.extend(training_reviews(subject_sources, list(captures.values()), baseline, private_dir, private_fd,
                                        cancelled))
    if scope != "clubs" and profiles:
        blocked = {change["id"] for item in pending if item.get("facts", {}).get("kind") == "inactive_training"
                   for change in item["facts"]["changes"] if change["group"] == "clubVenues"}
        automatic, training, training_pending = verified_weekly_training(profiles, baseline, private_dir, private_fd, blocked)
        pending.extend(training_pending)
        if verified_changes is not None:
            inactive, removed = verified_inactive_training(pending, profiles, baseline)
            verified_changes.extend(automatic + inactive)
            pending = [item for item in pending if item.get("id") not in removed]
    else:
        training = []
    if paid and semantic_facts is not None:
        semantic_facts.extend(organizational_fact_packets(association, profiles, training))
    registry = investigation.get("registry")
    source_reports = [{"url": source["url"], "sha256": source["sha256"], "checkedAt": source["checkedAt"]}
                      for source in captures.values()]
    if registry:
        source_reports.insert(0, {"url": registry["url"], "sha256": registry["sha256"],
                                  "checkedAt": registry["checkedAt"], "identityExcerpt": registry["text"]})
    return rows, pending, source_reports


def run(request, baseline, cancelled, progress, *, private_dir=None, private_fd=None):
    """Generate candidates against an immutable baseline; return review and run status."""
    mode = request.get("mode")
    if mode not in {"test", "real", "live"}:
        raise ValueError("Invalid automation environment")
    scope = request.get("scope", "full")
    if scope not in SCOPES:
        raise ValueError("Invalid investigation scope")
    amount = request.get("budget", 1.0)
    if type(amount) not in (int, float) or not math.isfinite(amount) or amount < 0 or amount > 100:
        raise ValueError("Budget must be between USD 0 and 100 per Association")
    targets = targets_for(request, baseline)
    result = {"status": "completed", "candidates": [], "review": [], "requestedBudgetUsd": round(amount * len(targets), 4),
              "semanticRequests": 0, "estimatedCostUsd": 0, "simulatedRequests": 0,
              "semanticSettings": {"model": "deepseek-flash", "thinking": True, "effort": "high",
                                   "maxTokens": 8192, "timeoutSeconds": 90, "requestsPerAssociation": 100}}
    scenario = request.get("scenario", "success") if mode == "test" else None
    if mode == "test" and scenario not in {"success", "failed", "partial", "budget", "alternate"}:
        raise ValueError("Unknown synthetic automation scenario")
    if not targets:
        result["status"] = "review_required"
        result["review"].append({"reason": "No Associations are available for this batch"})
    result["examination"] = dict(request.get("examination", {}))
    result["semanticFacts"] = []
    result["unchanged"] = []
    job_key = uuid.uuid4().hex
    for name, url, existing in targets:
        if cancelled():
            result.update(status="cancelled", candidates=[])
            break
        progress("Investigating " + name)
        review = {"target": name, "sourceUrl": url}
        if mode != "test":
            if not private_dir:
                raise ValueError("Production automation requires isolated private storage")
            try:
                if request.get("collectPublic") is True:
                    verified_changes = []
                    rows, pending, sources = public_investigation(name, url, existing, scope, baseline, cancelled, progress,
                                                                 private_dir, private_fd, request.get("authorizeNetwork") is True and amount > 0,
                                                                 request.get("focusClub", ""), result["examination"],
                                                                 result["semanticFacts"], verified_changes)
                    result.setdefault("sources", []).extend(sources)

                elif mode == "live":
                    rows, pending = {}, [{"reason": "Select public collection in Live Validation"}]
                else:
                    rows, pending = reviewed_intake(private_dir, name, url, existing, scope, amount,
                                                    request.get("authorizeNetwork") is True,
                                                    cancelled, result, job_key, baseline)
                rows = merge_reviewed_clubs(rows, baseline, pending)
                changes = operations(rows, baseline, scope, result["unchanged"])
                result["candidates"].extend(changes)
                if request.get("collectPublic"):
                    result["candidates"].extend(verified_changes)
            except (ValueError, OSError, KeyError, TypeError, AttributeError, claim_gate.ClaimGateError):
                pending = [{"reason": "Public sources or local source bundle could not be verified"}]
            result["review"].extend({**review, **item} for item in pending)
            result["status"] = (
                "partial" if result["candidates"] else "review_required"
            ) if result["review"] else "completed"
            continue
        if scenario == "failed":
            result["status"] = "failed"
            result["review"].append({**review, "reason": "Synthetic source unavailable"})
            continue
        if scenario == "budget" or amount * 1e9 < MOCK_MIN_NANO_USD:
            result["status"] = "budget_exhausted"
            result["review"].append({**review, "reason": "Synthetic request exceeded the Association reservation estimate"})
            continue
        if not private_dir:
            raise ValueError("Fixture runs require isolated environment storage")
        candidates = fixture_rows(name, url, existing, private_dir, private_fd, scenario == "alternate")
        result["simulatedRequests"] += 1
        if scope == "venues" and not any(
            item["associationId"] == candidates["associations"][0]["id"]
            for item in baseline.get("clubs", [])
        ):
            result["status"] = "review_required"
            result["review"].append({**review, "reason": "Establish the Association and Clubs before venue updates"})
            continue
        result["candidates"].extend(operations(candidates, baseline, scope, result["unchanged"]))
        if scenario == "partial":
            result["status"] = "partial"
            result["review"].append({**review, "reason": "Synthetic secondary training source has unclear junior eligibility"})
        progress("Validated synthetic evidence for " + name)
        if cancelled():
            result.update(status="cancelled", candidates=[])
            break
    if result["status"] != "cancelled" and cancelled():
        result.update(status="cancelled", candidates=[])
    result["estimatedCostUsd"] = round(result["estimatedCostUsd"], 10)
    return result
