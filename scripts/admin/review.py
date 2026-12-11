"""Evidence-bound local decisions. A confirmation stages candidates for approval."""
from copy import deepcopy
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from scripts.v2 import claim_gate, semantic_api, semantic_shadow
from scripts.admin.store import timestamp

MAX_FRAGMENT = 8_000
MAX_CONTEXT = 12_000
MAX_CAPTURE = 2 * 1024 * 1024


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def evidence_excerpt(capture, fragment):
    body = capture.get("body", capture.get("html", capture.get("text")))
    require(isinstance(body, str) and len(body.encode()) <= MAX_CAPTURE, "Invalid captured source")
    require(semantic_api.digest(body.encode()) == capture.get("sha256"), "Captured source hash mismatch")
    require(claim_gate._valid_source_url(capture.get("url")) and
            claim_gate._parse_checked_at(capture.get("checkedAt"), date.today()), "Invalid source provenance")
    require(isinstance(fragment, str) and fragment.strip() and len(fragment.encode()) <= MAX_FRAGMENT,
            "Select a bounded evidence fragment")
    binding = semantic_shadow.citation({
        "bodyRead": True, "body": body, "id": "review-source",
        "url": capture["url"], "sha256": capture["sha256"], "checkedAt": capture["checkedAt"],
    }, fragment)
    require(binding, "Evidence fragment is absent or ambiguous in the captured source")
    raw = body.encode()
    lower, upper = binding["span"]
    margin = (MAX_CONTEXT - (upper - lower)) // 2
    start, end = max(0, lower - margin), min(len(raw), upper + margin)
    while start < lower and raw[start] & 0xC0 == 0x80:
        start += 1
    while end < len(raw) and raw[end] & 0xC0 == 0x80:
        end -= 1
    context = raw[start:end].decode("utf-8")
    evidence = {**binding, "quote": fragment, "context": context, "contextSpan": [start, end]}
    captured_hash = capture.get("captureSha256")
    if captured_hash is not None:
        require(isinstance(captured_hash, str) and claim_gate._SHA256_RE.fullmatch(captured_hash), "Invalid raw capture hash")
        evidence["captureSha256"] = captured_hash
    return evidence


def make_item(capture, case, candidate):
    """Bind the exact displayable source version and server-derived proposed row changes."""
    kind = case.get("kind")
    require(kind in {"affiliation", "official_entry"}, "Unsupported review kind")
    club = case["club"]
    require(all(claim_gate._is_identifier(club.get(key)) for key in ("id", "associationId")),
            "Invalid review subject")
    require(isinstance(club.get("name"), str) and bool(club["name"].strip()), "Invalid Club name")
    evidence = evidence_excerpt(capture, case["fragment"])
    changes = candidate if isinstance(candidate, list) else [candidate]
    require(0 < len(changes) <= 2, "Invalid review candidate count")
    club_changes = [row for row in changes if row.get("group") == "clubs"]
    require(len(club_changes) == 1, "Review requires one Club candidate")
    change = club_changes[0]
    require(change.get("action") == "upsert" and change.get("id") == club["id"], "Club candidate does not match review")
    value = change["value"]
    require(value.get("id", club["id"]) == club["id"] and
            value.get("associationId", club["associationId"]) == club["associationId"] and
            value.get("name", club["name"]) == club["name"], "Candidate identity changed")
    if kind == "affiliation":
        require(value.get("associationId") == club["associationId"] and value.get("name") == club["name"]
                and value.get("sourceUrl") == evidence["sourceUrl"] and value.get("checkedAt") == evidence["checkedAt"],
                "Affiliation candidate does not match directory evidence")
        require(semantic_shadow.label_identity(club["name"]) in semantic_shadow.label_identity(
            claim_gate._visible_text(case["fragment"].encode())), "Club name is not present in the directory fragment")
        for row in changes:
            require(row is change or (row.get("group") == "associations" and
                    row.get("id") == club["associationId"] and row.get("action") == "upsert"),
                    "Affiliation review cannot approve unrelated changes")
    else:
        require(len(changes) == 1 and set(value) <= {"id", "officialEntries"} and
                len(value.get("officialEntries", [])) == 1, "Official link review may stage only the bound link")
        entry = value["officialEntries"][0]
        url = case.get("url")
        require(entry.get("url") == url and claim_gate._valid_source_url(url) and
                semantic_shadow.official_entry_type(url, entry.get("type")) and
                url in semantic_shadow.LinkFragment(case["fragment"], evidence["sourceUrl"]).urls,
                "Official link is not bound to the reviewed source fragment")
        if entry["type"] == "association_profile":
            require(urlsplit(url).hostname == urlsplit(evidence["sourceUrl"]).hostname,
                    "Association profile link is outside the evidence host")
    facts = {"kind": kind, "club": deepcopy(club), "evidence": evidence, "changes": deepcopy(changes)}
    stamp = semantic_api.fingerprint(facts)
    reason = "Confirm that the official directory identifies this affiliated Club."
    if kind == "official_entry":
        reason = "Confirm that this official link belongs to the identified Club."
    return {
        "id": "review-" + stamp, "evidenceHash": stamp, "status": "pending_review",
        "reason": reason, "name": club["name"], "sourceUrl": evidence["sourceUrl"],
        "facts": facts,
    }


def make_training_item(captures, case):
    """Prepare a pending regular training review with three independent bindings."""
    club, venue_id, venue_name = case["club"], case["venueId"], case["venueName"]
    require(all(claim_gate._is_identifier(value) for value in (club["id"], club["associationId"], venue_id)),
            "Invalid training review identity")
    require(isinstance(venue_name, str) and bool(venue_name.strip()), "Invalid training venue name")
    club_keys = {"associationId": club["associationId"], "clubId": club["id"]}
    refs = {}
    visible = []
    manifest = []
    for kind, finding in (("affiliation", "confirmed"), ("eligibility", "confirmed"), ("training", "ordinary_training")):
        source = captures[kind]
        authority = source["authority"]
        require(authority in {"official_association", "official_club", "official_club_social"} and
                (kind != "affiliation" or authority == "official_association"), "Invalid training source authority")
        require(claim_gate._body_parts(source["bodyPath"]), "Invalid training capture path")
        captured = evidence_excerpt(source["capture"], source["fragment"])
        raw = source["capture"].get("body", source["capture"].get("html", source["capture"].get("text"))).encode()
        lower, upper = captured["span"]
        # The exact surrounding source context is bound and independently visible in Admin.
        start, end = captured.pop("contextSpan")
        context = raw[start:end]
        identity = "proof-" + semantic_api.fingerprint([kind, club_keys, captured["sourceSha256"], [lower, upper]])[:24]
        record = {
            **club_keys, "id": identity, "kind": kind,
            "sourceUrl": captured["sourceUrl"], "sourceAuthority": authority,
            "bodyPath": source["bodyPath"], "sourceSha256": captured["sourceSha256"],
            "checkedAt": captured["checkedAt"], "span": [lower, upper],
            "contextSpan": [start, end], "contextSha256": semantic_api.digest(context),
            "extractionMethod": "deterministic_rule" if case.get("verifiedRule") else "manual_review",
            "extractionVersion": case.get("verifiedRule", "admin-review-1"), "finding": finding,
        }
        if kind == "affiliation":
            require(club["name"].casefold() in claim_gate._visible_text(source["fragment"].encode()).casefold(),
                    "Club name is absent in the affiliation evidence")
        if kind == "training":
            quote = claim_gate._visible_text(source["fragment"].encode())
            require(venue_name.casefold() in quote.casefold(), "Venue name is absent in the evidence")
            record["venueId"] = venue_id
            ends_on = case.get("endsOn")
            if ends_on:
                require(ends_on in quote, "Training end date is absent in the evidence")
                record["activityPeriod"] = {"status": "current", "endsOn": ends_on}
            else:
                record["activityPeriod"] = {"status": "undated"}
        manifest.append(record)
        visible.append({**captured, "kind": kind})
        refs[kind + "EvidenceId"] = identity

    claim = {**club_keys, **refs, "venueId": venue_id, "activityType": "regular_team_training"}
    basis = {"clubId": club["id"], "venueId": venue_id, "sourceUrl": visible[-1]["sourceUrl"],
             "checkedAt": visible[-1]["checkedAt"]}
    identity = semantic_api.fingerprint([club_keys, venue_id])[:24]
    evidence = {**basis, "id": "training-evidence-" + identity,
                "kind": "training_relationship", "status": "confirmed_regular"}
    relation = {**basis, "id": case.get("relationId", "training-live-" + identity), "evidenceId": evidence["id"],
                "activityType": claim["activityType"], "evidenceStatus": "confirmed_regular"}
    # Verified location can be added separately. A reviewed training relationship grants no map coordinates.
    venue = {"id": venue_id, "name": venue_name, "address": "", "geocodingStatus": "unmatched"}
    rows = [("evidence", evidence), ("clubVenues", relation)]
    if not case.get("knownVenue"):
        rows.insert(0, ("venues", venue))
    changes = [{"group": group, "id": row["id"], "action": "upsert", "value": row} for group, row in rows]
    facts = {"kind": "training", "club": deepcopy(club), "evidence": visible, "changes": changes,
             "gate": {"claim": claim, "evidence": manifest}}
    if case.get("modelTrace"):
        facts["modelTrace"] = case["modelTrace"]
    if case.get("locationReuse"):
        facts["locationReuse"] = case["locationReuse"]
    stamp = semantic_api.fingerprint(facts)
    return {
        "id": "review-" + stamp, "evidenceHash": stamp, "status": "pending_review", "name": club["name"],
        "sourceUrl": basis["sourceUrl"], "facts": facts,
        "reason": "Confirm Club affiliation, youth eligibility, and ordinary team training at this venue using all three captured evidence excerpts.",
    }


def assess_training(item, evidence_dir):
    require(evidence_dir is not None, "The training capture store is unavailable")
    gate = item["facts"]["gate"]
    outcome = claim_gate.assess({"schemaVersion": 1, "claims": [gate["claim"]]},
                                {"schemaVersion": 1, "evidence": gate["evidence"]},
                                Path(evidence_dir), date.today())["decisions"][0]
    require(outcome["result"] == "would_accept", "Claim Gate: " + outcome["reason"])
    return outcome


def verified_training_candidates(item, evidence_dir):
    """Stage independently rule-verified training without recording a human action."""
    require(all(row["extractionMethod"] == "deterministic_rule" for row in item["facts"]["gate"]["evidence"]),
            "Training has not been verified by a deterministic rule")
    outcome = assess_training(item, evidence_dir)
    return [{**change, "proof": {"claimGateDecisionKey": outcome["decisionKey"],
                                "evidenceHash": item["evidenceHash"],
                                "verification": "deterministic_rule"}}
            for change in deepcopy(item["facts"]["changes"])]


def decide(item, request, *, evidence_dir=None):
    """Record a local review gesture for this immutable candidate and source snapshot."""
    facts = item["facts"]
    stamp = semantic_api.fingerprint(facts)
    require(request.get("id") == item["id"] == "review-" + stamp and
            request.get("evidenceHash") == item.get("evidenceHash") == stamp, "Review binding changed")
    require(item.get("status") == "pending_review", "This evidence has already been reviewed")
    decision = request.get("decision")
    require(decision in ("confirmed", "rejected"), "Choose confirm or reject")
    note = request.get("note")
    require(isinstance(note, str) and 0 < len(note.strip()) <= 500, "Enter a short review basis")
    gate_result = {}
    if decision == "confirmed" and facts["kind"] == "training":
        outcome = assess_training(item, evidence_dir)
        gate_result["claimGateDecisionKey"] = outcome["decisionKey"]
    return {
        **gate_result, "id": item["id"], "status": decision, "decision": decision, "note": note.strip(),
        "decidedAt": timestamp(), "evidenceHash": stamp, "method": "manual_review",
        "candidates": deepcopy(facts["changes"]) if decision == "confirmed" else [],
    }


def make_transfer_item(capture, club, fragment, *, bindings=None):
    """Queue the exact context bytes for the Owner to authorize before transfer."""
    evidence = evidence_excerpt(capture, fragment)
    source = {"id": "excerpt", "url": capture["url"], "checkedAt": capture["checkedAt"],
              "access": "accessible", "bodyRead": True, "body": fragment,
              "sha256": semantic_api.digest(fragment.encode()), "excerpt": fragment}
    case = {"id": "live-excerpt", "analyze": True, "club": club, "sources": [source], "links": []}
    as_of = date.fromisoformat(evidence["checkedAt"][:10])
    subject, sources, links = semantic_shadow.load_case(case, as_of)
    context = semantic_shadow.context_for(subject, sources, links, as_of)
    approval = {"basis": "approved_excerpt", "review": "Requires Owner confirmation",
                "contextHash": semantic_api.fingerprint(context)}
    require(semantic_shadow.transfer_permitted(context, approval), "Source excerpt cannot be transferred")
    facts = {"kind": "semantic_transfer", "club": deepcopy(club), "evidence": evidence, "changes": [],
             "case": case, "evaluationDate": as_of.isoformat(), "contextHash": approval["contextHash"]}
    if bindings is not None:
        facts["bindings"] = deepcopy(bindings)
    stamp = semantic_api.fingerprint(facts)
    return {"id": "review-" + stamp, "evidenceHash": stamp, "status": "pending_review",
            "reason": "Authorize transfer of this exact public excerpt to DeepSeek. Claims require separate review.",
            "name": club["name"], "sourceUrl": evidence["sourceUrl"], "facts": facts}


def make_inactive_item(capture, club, relation, venue, fragment):
    """Require exact subject, venue and a plain explicit end-of-training statement."""
    import re
    visible = claim_gate._visible_text(fragment.encode()).casefold()
    end = r"\b(?:no longer train(?:s|ing)?|ceased training|stopped training|training (?:has been |is )?discontinued)\b"
    require(club["name"].casefold() in visible and venue["name"].casefold() in visible
            and re.search(end, visible), "No explicit bound end of regular training")
    evidence = evidence_excerpt(capture, fragment)
    require(evidence["checkedAt"][:10] >= relation["checkedAt"][:10], "End evidence predates approved training")
    change = {"group": "clubVenues", "id": relation["id"], "action": "upsert", "before": relation,
              "value": {"id": relation["id"], "clubId": club["id"], "venueId": venue["id"],
                        "evidenceStatus": "historical", "sourceUrl": evidence["sourceUrl"],
                        "checkedAt": evidence["checkedAt"]}}
    evidence_id = "inactive-" + semantic_api.fingerprint([relation["id"], evidence])[:24]
    change["value"]["evidenceId"] = evidence_id
    proof = {"group": "evidence", "id": evidence_id, "action": "upsert",
             "value": {"id": evidence_id, "clubId": club["id"], "venueId": venue["id"],
                       "kind": "training_relationship", "status": "historical",
                       "sourceUrl": evidence["sourceUrl"], "checkedAt": evidence["checkedAt"]}}
    facts = {"kind": "inactive_training", "club": deepcopy(club), "evidence": evidence, "changes": [proof, change]}
    stamp = semantic_api.fingerprint(facts)
    return {"id": "review-" + stamp, "evidenceHash": stamp, "status": "pending_review",
            "reason": "Confirm this explicit end of regular training before staging a historical status change.",
            "name": club["name"], "sourceUrl": evidence["sourceUrl"], "facts": facts}
