"""Source-bound Basketball V2 semantic candidates and shadow decisions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import datetime as dt
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

from . import claim_gate, decision_ledger, semantic_api as api
from .discovery import FB, facebook_entry_type

ACCESS = {"accessible", "blocked", "unavailable", "not_checked"}
ENTRY_TYPES = {"website", "facebook_page", "facebook_group", "association_profile"}
TRANSFER_BASES = {"synthetic", "organizational_facts", "approved_excerpt"}
CONFIDENTIAL = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:mailto|tel):|\bsk-[\w-]{12,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?<!\w)(?:\+61[ .-]?|0[23478][ .-]?)"
    r"(?:\d[ .-]?){8,9}(?!\w)", re.I,
)
CLAIMS = json.loads(api.SCHEMA.read_bytes())
DEFS = CLAIMS["$defs"]
TYPE_CHECK = {
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: type(value) is bool,
    "integer": lambda value: type(value) is int,
    "null": lambda value: value is None,
}


def conforms(value, schema):
    """Validate the concrete JSON Schema vocabulary used by semantic_contract.json."""
    if "$ref" in schema:
        return conforms(value, DEFS[schema["$ref"].removeprefix("#/$defs/")])
    if "oneOf" in schema:
        return sum(conforms(value, branch) for branch in schema["oneOf"]) == 1
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    types = schema.get("type")
    if types is not None and not any(TYPE_CHECK[k](value) for k in ([types] if isinstance(types, str) else types)):
        return False
    if isinstance(value, dict) and "properties" in schema:
        properties = schema["properties"]
        return (set(schema["required"]) <= value.keys()
                and (schema.get("additionalProperties", True) or value.keys() <= properties.keys())
                and all(conforms(item, properties[key]) for key, item in value.items() if key in properties))
    if isinstance(value, str):
        return schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", len(value))
    if isinstance(value, list):
        return len(value) <= schema.get("maxItems", len(value)) and (
            "items" not in schema or all(conforms(item, schema["items"]) for item in value)
        )
    if type(value) is int:
        return schema.get("minimum", value) <= value <= schema.get("maximum", value)
    return True


def require(condition, error):
    if not condition:
        raise ValueError(error)


def unique_index(rows):
    require(isinstance(rows, list), "invalid_input_list")
    index = {}
    for row in rows:
        require(isinstance(row, dict) and claim_gate._is_identifier(row.get("id")), "invalid_input_id")
        require(row["id"] not in index, "duplicate_input_id")
        index[row["id"]] = row
    return index


def access_valid(row, date):
    return (isinstance(row.get("access"), str) and row["access"] in ACCESS
            and type(row.get("bodyRead")) is bool
            and (not row["bodyRead"] or row["access"] == "accessible")
            and claim_gate._parse_checked_at(row.get("checkedAt"), date) is not None)


def citation(source, quote):
    if not source or not source["bodyRead"] or not isinstance(quote, str) or not quote.strip():
        return None
    body = source["body"]
    opening = body.find(quote)
    if opening < 0 or body.find(quote, opening + 1) >= 0:
        return None
    start = len(body[:opening].encode())
    return {"sourceId": source["id"], "sourceUrl": source["url"], "sourceSha256": source["sha256"],
            "checkedAt": source["checkedAt"], "span": [start, start + len(quote.encode())]}


def collapse_whitespace(value):
    return " ".join(value.split())


def proposal_citation(source, quote):
    """Recover one whitespace-equivalent model quote within the exact source excerpt."""
    if not source or not source["bodyRead"] or not isinstance(quote, str) or not quote.strip():
        return None
    excerpt = source.get("excerpt")
    if not isinstance(excerpt, str):
        return None
    body = source["body"]
    excerpt_start = body.find(excerpt)
    if excerpt_start < 0 or body.find(excerpt, excerpt_start + 1) >= 0:
        return None
    excerpt_end = excerpt_start + len(excerpt)
    # Lookahead detects overlapping matches. Capture offsets point into the original body.
    pattern = r"\s+".join(re.escape(part) for part in quote.split())
    matches = re.finditer(f"(?=({pattern}))", body)
    match = next(matches, None)
    if match is None or next(matches, None) is not None:
        return None
    start, end = match.span(1)
    if start < excerpt_start or end > excerpt_end:
        return None
    byte_start = len(body[:start].encode())
    return {"sourceId": source["id"], "sourceUrl": source["url"], "sourceSha256": source["sha256"],
            "checkedAt": source["checkedAt"], "span": [byte_start, byte_start + len(body[start:end].encode())]}


def proposal_source(sources, value):
    if value in sources:
        return sources[value]
    matches = [source for source in sources.values() if source.get("url") == value]
    return matches[0] if len(matches) == 1 else None


class LinkFragment(HTMLParser):
    """Read literal hrefs from a locally scoped source fragment."""
    def __init__(self, fragment, base):
        super().__init__()
        self.base = base
        self.urls = []
        self.feed(fragment)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            links = [value for name, value in attrs if name == "href"]
            if len(links) == 1 and links[0]:
                self.urls.append(urljoin(self.base, links[0]))


def load_case(case, date):
    club = case.get("club")
    require(isinstance(club, dict) and claim_gate._is_identifier(club.get("id"))
            and claim_gate._is_identifier(club.get("associationId"))
            and isinstance(club.get("name"), str) and bool(club["name"].strip()), "invalid_club")
    require(type(case.get("analyze")) is bool, "invalid_analyze_flag")
    sources = unique_index(case.get("sources"))
    links = unique_index(case.get("links"))
    for source in sources.values():
        require(access_valid(source, date) and claim_gate._valid_source_url(source.get("url"))
                and isinstance(source.get("body"), str)
                and (source["bodyRead"] or not source["body"])
                and api.digest(source["body"].encode()) == source.get("sha256"), "source_integrity")
        excerpt = source.get("excerpt")
        if excerpt is not None:
            require(citation(source, excerpt) is not None, "excerpt_integrity")
    observations = {}
    for link in links.values():
        source_id = link.get("source")
        source = sources.get(source_id) if isinstance(source_id, str) else None
        quote = link.get("quote")
        cited = citation(source, quote)
        url = link.get("url")
        method = link.get("method")
        target_checked = link.get("targetCheckedAt")
        if (not cited or not access_valid(link, date) or not claim_gate._valid_source_url(url)
                or not isinstance(link.get("label"), str) or not isinstance(link.get("scope"), str)
                or method not in ("href", "captured_page")
                or (target_checked is not None and (link["access"] == "not_checked" or
                    claim_gate._parse_checked_at(target_checked, date) is None))):
            continue
        try:
            bound = ((method == "href" and url in LinkFragment(quote, source["url"]).urls)
                     or (method == "captured_page" and url == source["url"] and link["bodyRead"]))
        except ValueError:
            bound = False
        if bound:
            obs = {"link": link["id"], "url": url, "label": link["label"], "scope": link["scope"],
                   "access": link["access"], "bodyRead": link["bodyRead"], "checkedAt": link["checkedAt"],
                   "targetCheckedAt": target_checked,
                   "method": method, "evidence": cited}
            observations[link["id"]] = {**obs, "observationHash": api.fingerprint({"club": club, "link": obs})}
    return club, sources, observations


def context_for(club, sources, observations, date):
    return {
        "target": club["name"], "evaluationDate": date.isoformat(),
        "sources": [{"id": source["id"], "url": source["url"], "text": source["excerpt"]}
                    for source in sources.values() if source.get("excerpt") is not None],
        "links": [{k: row[k] for k in ("link", "url", "label", "scope", "access", "bodyRead")}
                  for row in observations.values()],
    }


def transfer_permitted(context, approval):
    if not isinstance(approval, dict) or approval.get("basis") not in TRANSFER_BASES:
        return False
    if (approval.get("contextHash") != api.fingerprint(context) or not isinstance(approval.get("review"), str)
            or not approval["review"].strip() or CONFIDENTIAL.search(api.encode(context).decode())):
        return False
    urls = [record["url"] for key in ("sources", "links") for record in context[key]]
    return all(urlsplit(url).scheme == "https" and not urlsplit(url).query for url in urls)


def valid_claims(answer):
    if (not isinstance(answer, dict) or set(answer) != set(CLAIMS["required"])
            or not conforms(answer["status"], CLAIMS["properties"]["status"])
            or not isinstance(answer["claims"], list) or len(answer["claims"]) > 32
            or (answer["status"] in ("abstain", "no_facts") and answer["claims"])):
        return "invalid_envelope", [], [{"result": "reject", "reason": "schema_envelope"}]
    candidates = []
    bad = []
    for index, row in enumerate(answer["claims"]):
        if conforms(row, DEFS["claim"]):
            candidates.append(row)
        else:
            kind = row.get("kind") if isinstance(row, dict) else None
            kind = kind if isinstance(kind, str) and kind in {"identity", "entry", "eligibility", "training", "conflict"} else None
            bad.append({"index": index, "kind": kind, "result": "reject", "reason": "schema_claim"})
    status = "partial" if bad else answer["status"]
    return status, candidates, bad


def decision(kind, result, reason, **fields):
    return {"kind": kind, "result": result, "reason": reason, **fields}


def official_entry_type(url, kind):
    if not isinstance(kind, str) or kind not in ENTRY_TYPES:
        return False
    if kind.startswith("facebook_"):
        return facebook_entry_type(url) == kind
    return urlsplit(url).hostname not in FB


def url_identity(url):
    parsed = urlsplit(url)
    return parsed.netloc.lower().removeprefix("www."), parsed.path.rstrip("/"), parsed.query


def label_identity(label):
    return " ".join(label.casefold().split())


def evaluate(case, review, date, evidence, evidence_dir, settings=api.Settings(), *, live=False, approval=None):
    club, sources, observations = load_case(case, date)
    context = context_for(club, sources, observations, date)
    source_hashes = {source["id"]: source["sha256"] for source in sources.values()}
    binding_hash = api.fingerprint({"club": club, "sources": [
        {key: value for key, value in source.items() if key not in {"body", "excerpt"}}
        for source in sources.values()
    ], "links": observations})
    meta = {"status": "structured_only", "contextHash": api.fingerprint(context)}
    envelope, rows, invalid = "not_run", [], []
    if case["analyze"]:
        meta, answer = api.analyze(context, source_hashes, settings, live=live, binding_hash=binding_hash,
                                   transfer_ok=transfer_permitted(context, approval))
        if meta["status"] in {"cache_hit", "live_ok"}:
            envelope, rows, invalid = valid_claims(answer)

    facts = defaultdict(list)
    conflicts = {item.get("kind") for item in invalid if envelope != "invalid_envelope"}
    if None in conflicts or "conflict" in conflicts:
        conflicts.update(("identity", "entry", "eligibility", "training"))
    for row in rows:
        kind = row["kind"]
        if kind == "entry":
            if row["link"] in observations:
                facts[kind].append(row)
            else:
                invalid.append(decision(kind, "reject", "unbound_url"))
            continue
        source = proposal_source(sources, row["source"])
        excerpt = source.get("excerpt") if source else None
        cited = proposal_citation(source, row["quote"]) if source and excerpt and row["quote"] else None
        if cited is None and not (kind == "eligibility" and row["status"] == "unknown"
                                  and row["quote"] is None and source):
            invalid.append(decision(kind, "reject", "unbound_quote"))
            if kind in ("conflict", "identity", "eligibility", "training"):
                conflicts.update((kind,) if kind != "conflict" else ("identity", "entry", "eligibility", "training"))
            continue
        if kind == "conflict":
            conflicts.add(row["affects"])
            continue
        facts[kind].append({**row, "source": source["id"], "evidence": cited})

    directory = review.get("directory", {})
    indexed_source = sources.get(directory.get("source"))
    directory_citation = citation(indexed_source, directory.get("quote"))
    directory_bound = (directory.get("associationId") == club["associationId"]
                       and directory.get("clubId") == club["id"]
                       and directory.get("clubName") == club["name"] and directory_citation
                       and directory.get("sourceSha256") == directory_citation["sourceSha256"])
    names = {club["name"].casefold(), *(alias.casefold() for alias in directory.get("aliases", []) if isinstance(alias, str))}
    identity_conflict = "identity" in conflicts or any(
        row["affiliation"] == "conflict" or row["name"].casefold() not in names
        for row in facts["identity"]
    )
    # Model attribution uncertainty cannot erase an independently established directory record.
    directory_ok = bool(directory_bound)
    directory_result = decision("identity", "would_accept" if directory_ok else "review",
                                "independent_directory" if directory_ok else "directory_unconfirmed",
                                club=club, evidence=directory_citation, identityReview=identity_conflict,
                                candidates=[{k: v for k, v in row.items() if k != "quote"}
                                            for row in facts["identity"]])
    entry_results = entries(observations, links=case["links"], review=review.get("entries", {}),
                            proposals=facts["entry"], blocked=not directory_ok or identity_conflict or "entry" in conflicts)
    junior = eligibility(facts["eligibility"], review.get("confirmedEligibility", []),
                         directory_ok and not identity_conflict and "eligibility" not in conflicts)
    training_results, gate_records = training(
        facts["training"], review.get("training", []), club, junior,
        directory_ok and not identity_conflict and not {"training", "eligibility"} & conflicts,
        evidence, evidence_dir, date,
    )
    return {"id": case["id"], "analysis": meta, "envelope": envelope,
            "directory": directory_result, "junior": junior, "entries": entry_results,
            "training": training_results, "invalid": invalid, "gateRecords": gate_records,
            "conflicts": sorted(conflicts)}


def entries(observations, *, links, review, proposals, blocked):
    proposals_by_link = defaultdict(list)
    for row in proposals:
        proposals_by_link[row["link"]].append(row)
    conflicted = {url_identity(observations[row["link"]]["url"]) for row in proposals
                  if row["attribution"] in ("wrong_subject", "conflict")}
    supported_types = defaultdict(set)
    for key, observation in observations.items():
        independent = review.get(key, {})
        if independent.get("observationHash") != observation["observationHash"]:
            continue
        identity = url_identity(observation["url"])
        if independent.get("finding") == "reject":
            conflicted.add(identity)
        if independent.get("finding") == "supported" and isinstance(independent.get("entryType"), str):
            supported_types[identity].add(independent["entryType"])
    conflicted.update(key for key, types in supported_types.items() if len(types) > 1)
    outcomes = []
    for link in links:
        key = link["id"]
        observation = observations.get(key)
        if not observation:
            outcomes.append(decision("entry", "reject", "unbound_url", link=key))
            continue
        proposal = proposals_by_link[key]
        independent = review.get(key, {})
        match = independent.get("observationHash") == observation["observationHash"]
        finding = independent.get("finding") if match else None
        kind = independent.get("entryType") if match else None
        if kind is None and len({row["entryType"] for row in proposal}) == 1:
            kind = proposal[0]["entryType"]
        contradictory = url_identity(observation["url"]) in conflicted or any(
                            row["attribution"] == "supported" and row["entryType"] != kind
                            for row in proposal)
        if finding == "reject":
            result, reason = "reject", "independent_wrong_entry"
        elif (blocked or contradictory or finding != "supported"
              or not official_entry_type(observation["url"], kind)
              or (kind == "association_profile" and
                  urlsplit(observation["url"]).hostname != urlsplit(observation["evidence"]["sourceUrl"]).hostname)
              or independent.get("basis") not in ("official_structure", "independent_review")
              or not isinstance(independent.get("note"), str) or not independent["note"].strip()):
            result, reason = "review", "entry_attribution_unconfirmed"
        else:
            result, reason = "would_accept", "independent_entry_attribution"
        outcomes.append(decision("entry", result, reason, **observation, entryType=kind,
                                 attribution="confirmed" if result == "would_accept" else "unconfirmed",
                                 modelProposals=proposal, attributionBasis=independent.get("basis") if match else None,
                                 shared=match and independent.get("shared") is True))
    return outcomes


def typed_eligibility(row):
    age_min, age_max = row["minimumAge"], row["maximumAge"]
    if age_min is not None and age_max is not None and age_min > age_max:
        return False
    if age_min is not None and age_min >= 18 and row["status"] == "eligible":
        return False
    return True


def eligibility(rows, confirmed, identity_clear):
    support = []
    invalid = False
    for row in rows:
        candidate = {k: v for k, v in row.items() if k != "quote"}
        stamp = api.fingerprint(candidate)
        valid = typed_eligibility(row)
        support.append({**candidate, "candidateHash": stamp, "consistent": valid})
        invalid |= not valid
    stated = [row for row in support if row["status"] != "unknown"]
    conditions = {(row["status"], row["minimumAge"], row["maximumAge"], row["studentsOnly"], row["restriction"])
                  for row in stated}
    if (identity_clear and not invalid and len(conditions) == 1 and stated
            and all(row["scope"] == "club" for row in stated)
            and any(row["candidateHash"] in confirmed for row in stated)):
        row = next(row for row in stated if row["candidateHash"] in confirmed)
        return decision("eligibility", "would_accept", "independent_junior_evidence",
                        juniorEligibility=row["status"], candidates=support)
    return decision("eligibility", "review", "junior_eligibility_unconfirmed",
                    juniorEligibility="unknown", candidates=support)


def training(rows, reviews, club, junior, identity_clear, evidence, evidence_dir, date):
    outcomes, gate_rows = [], []
    evidence_index = defaultdict(list)
    for item in evidence.get("evidence", []):
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            evidence_index[item["id"]].append(item)
    conflicts = {label_identity(row["venue"]) for row in rows
                 if row["relationship"] != "active" and row["subject"] == "target"}
    seen = set()
    gate_keys = set()
    for row in rows:
        fields = {k: v for k, v in row.items() if k not in {"kind", "quote"}}
        stamp = api.fingerprint(fields)
        if stamp in seen:
            continue
        seen.add(stamp)
        fields["candidateHash"] = stamp
        end = claim_gate._parse_date(row["endsOn"])
        refs = [ref for ref in reviews if ref.get("candidateHash") == stamp]
        normalized_quote = collapse_whitespace(row["quote"])
        venue = collapse_whitespace(row["venue"])
        address = collapse_whitespace(row["address"]) if row["address"] is not None else None
        if row["subject"] == "other":
            result, reason = "reject", "training_wrong_subject"
        elif row["activity"] in {"representative", "game", "camp", "skills"}:
            result, reason = "reject", "training_out_of_scope"
        elif row["relationship"] in {"historical", "discontinued"} or end is not None and end < date:
            result, reason = "reject", "training_inactive"
        elif (not venue or venue not in normalized_quote
              or (address is not None and (not address or address not in normalized_quote))
              or (row["endsOn"] is not None
                  and (end is None or collapse_whitespace(row["endsOn"]) not in normalized_quote))):
            result, reason = "reject", "training_unbound_field"
        elif (not identity_clear or row["subject"] != "target" or row["activity"] != "regular"
              or row["relationship"] != "active" or label_identity(row["venue"]) in conflicts):
            result, reason = "review", "training_attribution_or_conflict"
        elif junior["juniorEligibility"] != "eligible":
            result, reason = "review", "training_junior_unconfirmed"
        elif len(refs) != 1 or not evidence_matches(refs[0], evidence_index, row["evidence"]):
            result, reason = "review", "training_independent_manifest_required"
        else:
            ref = refs[0]
            claim = {"associationId": club["associationId"], "clubId": club["id"],
                     "venueId": ref.get("venueId"), "activityType": "regular_team_training",
                     **{key: ref.get(key) for key in ("affiliationEvidenceId", "eligibilityEvidenceId", "trainingEvidenceId")}}
            assessed = claim_gate.assess({"schemaVersion": 1, "claims": [claim]}, evidence, evidence_dir, date)
            record = assessed["decisions"][0]
            if record["decisionKey"] in gate_keys:
                continue
            gate_keys.add(record["decisionKey"])
            gate_rows.append(record)
            fields["decisionKey"] = record["decisionKey"]
            result, reason = record["result"], record["reason"]
        outcomes.append(decision("training", result, reason, **fields))
    return outcomes, gate_rows


def evidence_matches(review, evidence, cited):
    records = evidence.get(review.get("trainingEvidenceId"), []) if isinstance(review.get("trainingEvidenceId"), str) else []
    if len(records) != 1:
        return False
    record = records[0]
    span = record.get("span")
    return (record.get("sourceSha256") == cited["sourceSha256"] and record.get("sourceUrl") == cited["sourceUrl"]
            and isinstance(span, list) and len(span) == 2 and all(type(n) is int for n in span)
            and span[0] <= cited["span"][0] <= cited["span"][1] <= span[1])


def run(batch, trusted, date, *, evidence=None, evidence_dir=None, settings=api.Settings(), live=False, transfer=None):
    require(isinstance(batch, dict) and type(batch.get("schemaVersion")) is int
            and batch["schemaVersion"] == 1, "batch_schema")
    cases = unique_index(batch.get("cases"))
    results = []
    if not isinstance(trusted, dict) or not isinstance(transfer or {}, dict):
        raise ValueError("review_document_invalid")
    if evidence is None:
        evidence = {"schemaVersion": 1, "evidence": []}
    require(isinstance(evidence, dict) and isinstance(evidence.get("evidence"), list), "manifest_schema")
    club_ids = set()
    live_enabled = live
    for key, case in sorted(cases.items()):
        try:
            club_id = case.get("club", {}).get("id")
            require(isinstance(club_id, str) and club_id not in club_ids, "duplicate_or_invalid_club")
            club_ids.add(club_id)
            result = evaluate(case, trusted.get(key, {}), date, evidence, evidence_dir, settings,
                              live=live_enabled, approval=(transfer or {}).get(key))
            results.append(result)
            analysis = result["analysis"]
            if analysis["status"] in {"credential_unavailable", "budget_limit"} or any(
                event.get("httpStatus") in (401, 402, 403, 429) for event in analysis.get("attempts", [])
            ):
                live_enabled = False
        except (ValueError, TypeError, KeyError, AttributeError, OSError, claim_gate.ClaimGateError) as exc:
            # Error text from filesystem or untrusted data can expose private inputs.
            codes = {"invalid_input_list", "invalid_input_id", "duplicate_input_id", "invalid_club", "invalid_analyze_flag",
                     "source_integrity", "excerpt_integrity", "duplicate_or_invalid_club", "state_path_invalid",
                     "state_file_invalid", "budget_lock_invalid", "budget_state_invalid"}
            reason = str(exc) if str(exc) in codes else "case_invalid_or_state_unavailable"
            results.append({"id": key, "error": reason})

    accepted_by_url = defaultdict(list)
    for row in results:
        for entry in row.get("entries", []):
            if entry["result"] == "would_accept":
                accepted_by_url[url_identity(entry["url"])].append((row["id"], entry))
    for group in accepted_by_url.values():
        if len({case_id for case_id, _ in group}) > 1 and not all(entry["shared"] for _, entry in group):
            for _, entry in group:
                entry.update(result="review", reason="cross_club_url_conflict", attribution="unconfirmed")
        else:
            primary = set()
            for case_id, entry in group:
                if case_id in primary:
                    entry.update(result="review", reason="duplicate_entry_observation")
                primary.add(case_id)

    counts = Counter(item["result"] for row in results for item in
                     ([row["directory"], row["junior"], *row["entries"], *row["training"], *row["invalid"]]
                      if "directory" in row else []))
    return {"mode": "shadow", "evaluationDate": date.isoformat(), "cases": results,
            "counts": {key: counts[key] for key in ("would_accept", "review", "reject")}}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyze approved Basketball sources in Shadow Mode.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--transfer", type=Path)
    parser.add_argument("--evaluation-date", required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--non-thinking", action="store_true")
    parser.add_argument("--model", choices=api.MODELS, default="deepseek-flash")
    parser.add_argument("--provider-revision")
    parser.add_argument("--effort", choices=("low", "high", "max"), default="high")
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--timeout", type=float, default=35)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--write-ledger", action="store_true")
    args = parser.parse_args(argv)

    def read(path):
        local = claim_gate._normalise_project_input(path)
        require(local.is_relative_to(api.ROOT / "output") or local.is_relative_to(api.ROOT / "data/v2/private"),
                "private_input_required")
        return claim_gate._load_project_input(local)

    try:
        require(not args.live or args.transfer is not None, "transfer_manifest_required")
        files = [read(path) for path in (args.input, args.reviews, args.evidence, args.transfer) if path is not None]
        require(len({identity for _, identity in files}) == len(files), "inputs_must_be_distinct")
        batch = files[0][0]
        reviews = read(args.reviews)[0] if args.reviews else {}
        evidence = read(args.evidence)[0] if args.evidence else None
        transfer = read(args.transfer)[0] if args.transfer else None
        date = claim_gate._parse_date(args.evaluation_date)
        require(date is not None, "evaluation_date_invalid")
        settings = api.Settings(args.model, not args.non_thinking, args.effort, args.max_tokens,
                                args.timeout, args.retries, args.provider_revision)
        result = run(batch, reviews, date, evidence=evidence, settings=settings, live=args.live, transfer=transfer,
                     evidence_dir=claim_gate._normalise_project_input(args.evidence).parent if args.evidence else None)
        records = [record for row in result["cases"] for record in row.get("gateRecords", [])]
        ledger = api.PRIVATE / "ledger" / "decisions.json"
        if args.write_ledger and records:
            api._safe_dir(ledger.parent, create=True)
            result["ledger"] = {"written": True, **decision_ledger.record_decisions(ledger, records)}
        else:
            result["ledger"] = {"written": False}
        print(api.encode(result).decode())
    except (ValueError, OSError, claim_gate.ClaimGateError, decision_ledger.LedgerError):
        print('{"error":"semantic_shadow_failed"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
