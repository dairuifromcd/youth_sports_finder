"""Create an isolated Logan candidate and preview using the approved production loader."""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlsplit

from .pilot_evidence import gate
from .pilot_onboard import CONFIG, PILOT, REVIEW_OUTPUT, api, prepare, read, shadow, write
from combine import APPROVED_CONFIG_SHA256, LEGACY_CONFIG, combine, encoded, load_inputs, norm, validate
from output_paths import local_path, write_acquisition_files

SHADOW_SHA256 = "cd686e311b2cbf4dda7796c47dd803721c71259d4916efe31fee0084b59030c6"
SCHOOL_LICENCES = {
    4: "© State of Queensland (Department of Education) 2025",
    5: "© State of Queensland (Department of Education) 2026",
}
PIPELINE = "logan-integration-candidate-1"


def primary_entry(entries):
    for kind in ("website", "facebook_page", "facebook_group", "association_profile"):
        for entry in entries:
            if entry["type"] == kind:
                return entry["url"]
    raise ValueError("missing_club_information_entry")


def club_entries(structured, accepted):
    rows = [{"type": row["entryType"], "url": row["url"]} for row in structured
            if row["result"] == "would_accept"]
    for row in accepted:
        kind = row["entryType"]
        if row["result"] == "verified_secondary" and kind in shadow.ENTRY_TYPES:
            rows.append({"type": kind, "url": row["url"]})
        if row.get("resolvedUrl") and row["result"] == "would_accept":
            # Keep the exact Association href in source evidence. The approved
            # dataset independently records the resolved HTTPS Club website.
            for entry in rows:
                if entry == {"type": "website", "url": row["url"]}:
                    entry["url"] = row["resolvedUrl"]
    return rows


def venue_projection(venue_id, name, record):
    coordinates = None
    layer = record.get("layer")
    if record["point"] is not None and layer in SCHOOL_LICENCES:
        longitude, latitude = record["point"]
        coordinates = {
            "longitude": longitude, "latitude": latitude, "precision": "school_campus",
            "source": "Queensland Department of Education school locations",
            "sourceType": "official_school_gis", "sourceUrl": record["coordinateSource"],
            "centreCode": record["code"], "campus": name, "matchedAddress": record["address"],
            "attribution": SCHOOL_LICENCES[layer] + ". Approximate campus point adapted for map display.",
            "licence": "CC BY 4.0", "licenceUrl": "https://creativecommons.org/licenses/by/4.0/",
            "verificationStatus": "verified_campus_identity", "checkedAt": record["checkedOn"],
        }
    status = ("verified_campus" if coordinates else
              "coordinate_rights_pending" if record["point"] is not None else "unresolved")
    return {"id": "venue-logan-" + venue_id, "name": name, "address": record["address"],
            "addressSourceUrl": record["addressSource"], "coordinates": coordinates,
            "geocodingStatus": status, "gnafStatus": "not_verified"}


def candidate(data, structure, manifest, decision_result, config, training_reference):
    aid = "association-" + data["associationId"]
    date = data["asOf"]
    original_evidence = {row["id"]: row for row in manifest["evidence"]}
    current_gate = {(row["clubId"], row["venueId"]): row for row in decision_result["decisions"]}
    structure_by_id = {row["id"]: row for row in structure["cases"]}
    expected_gate = {(row["club"]["id"], relation["venueId"]) for row in data["clubs"] for relation in row["training"]}
    if set(current_gate) != expected_gate or set(structure_by_id) != {row["club"]["id"] for row in data["clubs"]}:
        raise ValueError("logans_reviewed_sets_changed")
    groups = {"associations": [{"id": aid, "name": "Logan Basketball",
                                "sourceUrl": config["directoryUrl"], "checkedAt": date}],
              "clubs": [], "venues": [], "clubVenues": [], "evidence": [], "reviewItems": [], "directoryEntries": []}
    venue_names = {row["venueId"]: row["venue"] for rows in training_reference.values() for row in rows}

    def provenance(key, club_id, venue_id=None):
        original = original_evidence[key]
        safe = {"id": "evidence-logan-" + key, "kind": original["kind"], "clubId": club_id,
                "sourceUrl": original["sourceUrl"], "checkedAt": original["checkedAt"],
                "status": original["finding"]}
        if venue_id is not None:
            safe["venueId"] = venue_id
        groups["evidence"].append(safe)
        return safe

    for row in data["clubs"]:
        slug = row["club"]["id"]
        cid = "club-logan-" + slug
        assessed = structure_by_id[slug]
        if assessed["directory"]["result"] != "would_accept" or assessed["directory"]["club"] != row["club"]:
            raise ValueError("unconfirmed_logan_club")
        entries = club_entries(assessed["entries"], row["entries"])
        scope = config.get("studentRestrictions", {}).get(slug)
        if row["juniorEligibility"] != "eligible" or bool(scope) != (row["restriction"] == "students_only"):
            raise ValueError("unconfirmed_logan_junior_restriction")
        affiliation = provenance(slug + "-aff", cid)
        provenance(slug + "-elig", cid)
        groups["clubs"].append({"id": cid, "name": row["club"]["name"], "associationId": aid,
                                "website": primary_entry(entries), "officialEntries": entries,
                                "sourceUrl": affiliation["sourceUrl"], "checkedAt": affiliation["checkedAt"],
                                "eligibilityNote": scope, "trainingInvestigationStatus": ("confirmed" if row["training"]
                                                                                          else "unresolved")})
        for relation in row["training"]:
            venue = relation["venueId"]
            vid = "venue-logan-" + venue
            decision = current_gate[(slug, venue)]
            if decision["result"] != "would_accept" or decision["decisionKey"] != relation["decisionKey"]:
                raise ValueError("unconfirmed_logan_training_evidence")
            basis = provenance(relation["evidenceId"], cid, vid)
            groups["clubVenues"].append({"id": "relation-logan-" + slug + "-" + venue, "clubId": cid,
                                        "venueId": vid, "activityType": "regular_team_training",
                                        "sourceUrl": basis["sourceUrl"], "sourceDate": None, "checkedAt": basis["checkedAt"],
                                        "evidenceStatus": "confirmed_regular", "evidenceId": basis["id"]})
        if not row["training"]:
            groups["reviewItems"].append({"id": "review-logan-" + slug, "clubId": cid, "status": "unresolved",
                                          "reason": "No source-backed ordinary team training venue established.",
                                          "sourceUrl": affiliation["sourceUrl"], "checkedAt": date})

    for key, record in sorted(data["venues"].items()):
        venue = venue_projection(key, venue_names[key], record)
        groups["venues"].append(venue)
        if venue["coordinates"] is None:
            review = ("Reuse basis for this coordinate source is pending." if record["point"] is not None
                      else "Physical address supported. Coordinate unresolved.")
            groups["reviewItems"].append({"id": "review-logan-point-" + key, "venueId": venue["id"],
                                          "status": "unresolved", "reason": review,
                                          "sourceUrl": record["addressSource"], "checkedAt": date})
    groups["summary"] = {"checkedAt": date, "pipelineVersion": PIPELINE,
                         "limitations": ["Owner review candidate. Current season has not been independently verified.",
                                         "Campus coordinates are approximate."]}
    validate(groups)
    return groups


def possible_club_matches(approved, new):
    matches = []
    for older in approved:
        for recent in new:
            a = set(norm(older["name"]).split()) - {"basketball", "club"}
            b = set(norm(recent["name"]).split()) - {"basketball", "club"}
            legacy_host = urlsplit(older.get("website") or "").hostname
            shared_url = (legacy_host and legacy_host not in {"facebook.com", "www.facebook.com", "m.facebook.com"}
                          and any(urlsplit(entry["url"]).hostname == legacy_host for entry in recent["officialEntries"]))
            if (a & b and (a <= b or b <= a)) or shared_url:
                matches.append({"existingClub": older["id"], "loganClub": recent["id"],
                                "basis": "shared_website_host" if shared_url else "overlapping_name",
                                "resolution": "review_only_keep_separate"})
    return matches


def entry_sources(data, logan):
    known = {club["id"]: {item["url"] for item in club["officialEntries"]} for club in logan["clubs"]}
    sources = {}
    for row in data["clubs"]:
        cid = "club-logan-" + row["club"]["id"]
        evidence = []
        for entry in row["entries"]:
            target = entry.get("resolvedUrl", entry["url"])
            if target not in known[cid] or entry["result"] not in {"would_accept", "verified_secondary"}:
                continue
            basis = entry.get("evidence") or {}
            evidence.append({"url": target, "observedUrl": entry["url"], "scope": entry["scope"],
                             "sourceUrl": basis.get("sourceUrl") or entry["sourceUrl"],
                             "targetAccess": entry.get("resolvedAccess", entry["access"]),
                             "targetBodyRead": entry.get("resolvedBodyRead", entry["bodyRead"]),
                             "priorBinding": entry["result"]})
        sources[cid] = evidence
    return sources


def main():
    config = read(CONFIG)
    source = local_path(api.ROOT, PILOT / "shadow-dataset.json").read_bytes()
    if api.digest(source) != SHADOW_SHA256:
        raise ValueError("logan_shadow_does_not_match_accepted_version")
    data = api.loads_json_no_duplicates(source)
    batch, reviews = prepare(config)
    structure = shadow.run(batch, reviews, dt.date.fromisoformat(config["evaluationDate"]))
    training_reference = read(PILOT / "qa/training-reference.json")
    manifest, decisions, _ = gate(config, training_reference)
    logan = candidate(data, structure, manifest, decisions, config, training_reference)
    legacy_config, approved = load_inputs(LEGACY_CONFIG)
    baseline = combine(approved, legacy_config.get("venueMatches", []))
    projected = combine([*approved, logan], legacy_config.get("venueMatches", []))
    target = local_path(api.ROOT, REVIEW_OUTPUT / "candidate")
    preview = local_path(api.ROOT, target / "combined-preview")
    write_acquisition_files(preview, {name: encoded(value) for name, value in projected.items()})
    write(target / "logan-snapshot.json", logan)
    write(target / "integration-review.json", {
        "status": "owner_review_only", "approvedConfigSha256": APPROVED_CONFIG_SHA256,
        "approvedConfigPath": str(LEGACY_CONFIG.relative_to(api.ROOT)),
        "candidateSha256": api.digest((target / "logan-snapshot.json").read_bytes()),
        "previous": baseline["summary.json"], "projection": projected["summary.json"],
        "possibleDuplicateClubHints": possible_club_matches(baseline["pilot.json"]["clubs"], logan["clubs"]),
        "officialEntryEvidence": entry_sources(data, logan),
        "coordinateCandidates": data["venues"],
        "openEntryAndTrainingReviews": [row for row in data["reviewQueue"] if "clubId" in row],
    })


if __name__ == "__main__":
    main()
