"""Bind independently reviewed pilot candidates to original captures and run P1."""
from __future__ import annotations

import datetime as dt
import re

from . import claim_gate, semantic_api as api
from .pilot_onboard import (
    CONFIG, PILOT, PRIVATE, REVIEW_OUTPUT, capture, local_path, main_region, prepare, read,
    scoped_training, section, write,
)

RESTRICTION = re.compile(r"[^<>]+students only[^<>]*", re.I)


def record(source, club, key, kind, finding, context, literal, *, venue=None, authority="official_association"):
    body = source["body"]
    position = body.index(context)
    if position != body.rindex(context):
        raise ValueError("ambiguous_evidence_context")
    match = re.search(r"\s+".join(map(re.escape, literal.split())), context)
    if match is None:
        raise ValueError("reviewed_literal_missing")
    start = len(body[:position].encode())
    prefix = len(context[:match.start()].encode())
    raw = context.encode()
    entry = {"id": key, "kind": kind, "associationId": club["associationId"], "clubId": club["id"],
             "sourceUrl": source["url"], "sourceAuthority": authority,
             "bodyPath": f"captures/{source['id']}.html", "sourceSha256": source["sha256"],
             "checkedAt": source["checkedAt"], "span": [start + prefix, start + prefix + len(match[0].encode())],
             "contextSpan": [start, start + len(raw)], "contextSha256": api.digest(raw),
             "extractionMethod": "manual_review", "extractionVersion": "p3-independent-reference-v1",
             "finding": finding}
    if venue:
        entry["venueId"] = venue
    return entry


def gate(config, reference):
    batch, reviews = prepare(config)
    date = dt.date.fromisoformat(config["evaluationDate"])
    if set(reference) != {case["id"] for case in batch["cases"]}:
        raise ValueError("reference_directory_mismatch")
    claims, evidence, restrictions = [], [], {}
    for case in batch["cases"]:
        slug = case["id"]
        directory, profile = case["sources"]
        club = case["club"]
        directory_context = section(main_region(directory["body"]), [config["directoryHeading"]])
        card = reviews[slug]["directory"]["quote"]
        aff = record(directory, club, slug + "-aff", "affiliation", "confirmed", directory_context, card)
        profile_context = main_region(profile["body"])
        match = RESTRICTION.search(profile_context)
        eligibility = (record(profile, club, slug + "-elig", "eligibility", "restricted", profile_context, match[0])
                       if match else
                       record(directory, club, slug + "-elig", "eligibility", "confirmed", directory_context, card))
        restrictions[slug] = "students_only" if match else None
        evidence.extend((aff, eligibility))
        for row in reference[slug]:
            venue = row["venueId"]
            authority = "official_association"
            if "source" in row:
                supplementary = config["trainingSource"]
                source = capture(supplementary["id"], supplementary["url"])
                authority = supplementary["authority"]
                if row["source"] != source["id"]:
                    raise ValueError("unknown_training_source")
            else:
                source = profile
            context = scoped_training(source, config)
            training = record(source, club, slug + "-" + venue, "training", "ordinary_training",
                              context, row["sourceLiteral"], venue=venue, authority=authority)
            evidence.append(training)
            claims.append({"associationId": club["associationId"], "clubId": slug, "venueId": venue,
                           "activityType": "regular_team_training", "affiliationEvidenceId": aff["id"],
                           "eligibilityEvidenceId": eligibility["id"], "trainingEvidenceId": training["id"]})
    manifest = {"schemaVersion": 1, "evidence": evidence}
    result = claim_gate.assess({"schemaVersion": 1, "claims": claims}, manifest, PRIVATE, date)
    return manifest, result, restrictions


def main():
    config = read(CONFIG)
    reference = read(PILOT / "qa/training-reference.json")
    manifest, result, restrictions = gate(config, reference)
    target = local_path(api.ROOT, REVIEW_OUTPUT / "private")
    target.mkdir(parents=True, mode=0o700, exist_ok=True)
    write(target / "gate-manifest.json", manifest)
    write(target / "gate-result.json", result)
    write(target / "restrictions.json", restrictions)


if __name__ == "__main__":
    main()
