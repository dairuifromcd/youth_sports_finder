"""Prepare and replay bounded Association directory and semantic pilot cases."""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import html
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit

from . import semantic_api as api, semantic_shadow as shadow

# The existing Recovery CLI uses sibling imports from scripts/v2.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from recovery import channel
from recovery_extract import Document
from output_paths import local_path, write_acquisition_files

PILOT = api.ROOT / "output/p3"
PRIVATE = PILOT / "private"
REVIEW_OUTPUT = api.ROOT / "output/p3b"
CONFIG = Path(__file__).with_name("pilot_configs") / "logan.json"
HEADING = re.compile(r"<h([1-4])\b[^>]*>(.*?)</h\1>", re.I | re.S)
TABLE_CELL = re.compile(r"<td\b[^>]*>.*?</td>", re.I | re.S)


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path = local_path(api.ROOT, path)
    write_acquisition_files(path.parent, {path.name: api.encode(value) + b"\n"})


def plain(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def main_region(body):
    match = re.search(r"<main\b[^>]*>(.*?)</main>", body, re.I | re.S)
    if not match:
        raise ValueError("capture_missing_main")
    return match[1]


def section(region, headings):
    matches = list(HEADING.finditer(region))
    for index, match in enumerate(matches):
        if plain(match[2]) in headings:
            end = matches[index + 1].start() if index + 1 < len(matches) else len(region)
            return region[match.start():end]
    return ""


def capture(slug, url):
    file = PRIVATE / "captures" / (slug + ".html")
    body = file.read_bytes()
    checked = dt.datetime.fromtimestamp(file.stat().st_mtime, dt.timezone.utc)
    return {"id": slug, "url": url, "body": body.decode(), "sha256": api.digest(body),
            "checkedAt": checked.isoformat(timespec="seconds"), "access": "accessible", "bodyRead": True}


def anchors(fragment, base):
    document = Document(fragment)
    for node in document.nodes:
        if node["tag"] != "a":
            continue
        quote = document.fragment(node)
        urls = shadow.LinkFragment(quote, base).urls
        label = plain(quote)
        if len(urls) == 1 and label and urlsplit(urls[0]).scheme in ("http", "https"):
            yield quote, urls[0], label


def directory_cards(source, config):
    cards = {}
    region = section(main_region(source["body"]), [config["directoryHeading"]])
    base = urlsplit(source["url"])
    for quote, url, label in anchors(region, source["url"]):
        target = urlsplit(url)
        if target.netloc != base.netloc or not target.path.startswith(config["profilePrefix"]):
            continue
        slug = target.path.removeprefix(config["profilePrefix"]).strip("/")
        if not re.fullmatch(r"[a-z0-9-]+", slug) or label == "Info & Registration":
            continue
        if slug in cards:
            raise ValueError("duplicate_directory_card")
        cards[slug] = (quote, url, label)
    if not cards:
        raise ValueError("empty_directory")
    return cards


def profile_entries(source, config):
    region = main_region(source["body"])
    stop = next((row.start() for row in HEADING.finditer(region)
                 if plain(row[2]).startswith("Other ")), len(region))
    region = region[:stop]
    contacts = section(region, config["contactHeadings"])
    for quote, url, label in anchors(contacts, source["url"]):
        host, path = urlsplit(url).hostname, urlsplit(url).path
        if host in config.get("researchOnlyHosts", []):
            continue
        source_channel = channel(url)
        if source_channel == "facebook":
            kind = "facebook_group" if path.startswith("/groups/") else "facebook_page"
        elif source_channel != "website" or host == urlsplit(source["url"]).hostname:
            continue
        else:
            kind = "website"
        yield quote, url, label, kind


def scoped_training(source, config):
    if source["id"] == config.get("trainingSource", {}).get("id"):
        terms = config["trainingSource"]["contextTerms"]
        return next((cell[0] for cell in TABLE_CELL.finditer(source["body"])
                     if all(term in plain(cell[0]) for term in terms)), "")
    return section(main_region(source["body"]), config.get("trainingHeadings", []))


def prepare(config):
    date = dt.date.fromisoformat(config["evaluationDate"])
    directory = capture("directory", config["directoryUrl"])
    cases, reviews = [], {}
    for slug, (quote, url, name) in directory_cards(directory, config).items():
        profile = capture(slug, url)
        headings = list(HEADING.finditer(main_region(profile["body"])))
        if not headings or plain(headings[0][2]) != name:
            raise ValueError("directory_profile_mismatch")
        club = {"id": slug, "name": name, "associationId": config["associationId"]}
        case = {"id": slug, "club": club, "analyze": False, "sources": [directory, profile], "links": []}
        directory_review = {"source": directory["id"], "sourceSha256": directory["sha256"],
                            "quote": quote, "clubId": slug, "clubName": name,
                            "associationId": config["associationId"]}
        index = {}

        def add(source, anchor, target, label, kind, verified, read_body=False):
            identity = (kind, shadow.url_identity(target))
            if identity in index:
                return
            key = "entry-" + str(len(index) + 1)
            index[identity] = (key, kind, verified)
            link = {"id": key, "source": source["id"], "quote": anchor, "url": target,
                    "label": label, "scope": name, "method": "href", "checkedAt": source["checkedAt"],
                    "access": "accessible" if read_body else "not_checked", "bodyRead": read_body,
                    "candidateEntryType": kind}
            if read_body:
                link["targetCheckedAt"] = profile["checkedAt"]
            case["links"].append(link)

        add(directory, quote, url, name, "association_profile", True, True)
        verified_entries = {(item["type"], item["url"]) for item in config.get("reviewedProfileEntries", {}).get(slug, [])
                            if item["sourceSha256"] == profile["sha256"]}
        for anchor, target, label, kind in profile_entries(profile, config):
            add(profile, anchor, target, label, kind, (kind, target) in verified_entries)
        _, _, observations = shadow.load_case(case, date)
        if len(observations) != len(index):
            raise ValueError("ambiguous_structure_evidence")
        entries = {key: {"observationHash": observations[key]["observationHash"], "finding": "supported",
                         "entryType": kind,
                         "basis": "official_structure" if kind == "association_profile" else "independent_review",
                         "note": ("Named card on official Association directory." if kind == "association_profile"
                                  else "Independently checked Club, destination and captured profile version.")}
                   for key, kind, verified in index.values() if verified}
        reviews[slug] = {"directory": directory_review, "entries": entries}
        cases.append(case)
    return {"schemaVersion": 1, "cases": cases}, reviews


def source_reference(source, fragment, context=None):
    cited = shadow.citation(source, fragment)
    scoped = shadow.citation(source, fragment if context is None else context)
    if not cited or not scoped or not (scoped["span"][0] <= cited["span"][0] < cited["span"][1] <= scoped["span"][1]):
        raise ValueError("review_span_unbound")
    start, end = scoped["span"]
    return {**cited, "contextSpan": scoped["span"], "contextSha256": api.digest(source["body"].encode()[start:end])}


def review_packet(batch, reviews, config):
    """Prepare source references for review without creating trusted findings."""
    date = dt.date.fromisoformat(config["evaluationDate"])
    cases = []
    for case in batch["cases"]:
        club, sources, observations = shadow.load_case(case, date)
        directory, profile = case["sources"]
        directory_block = section(main_region(directory["body"]), [config["directoryHeading"]])
        review = reviews[case["id"]]
        links = []
        for link in case["links"]:
            observed = observations[link["id"]]
            key = link["id"]
            source = sources[link["source"]]
            context = (directory_block if source is directory
                       else section(main_region(profile["body"]), config["contactHeadings"]))
            links.append({"url": observed["url"], "type": link["candidateEntryType"],
                          "access": observed["access"], "bodyRead": observed["bodyRead"],
                          "observationHash": observed["observationHash"],
                          "reference": source_reference(source, link["quote"], context),
                          "question": "Does this exact destination represent this Club and this entry type?",
                          "hasPriorIndependentBinding": key in review["entries"]})
        training_sources = [profile]
        extra = config.get("trainingSource")
        if extra and extra.get("clubId") == club["id"]:
            training_sources.append(capture(extra["id"], extra["url"]))
        blocks = []
        for source in training_sources:
            fragment = scoped_training(source, config)
            if fragment:
                blocks.append({"reference": source_reference(source, fragment),
                               "questions": ["Which named venues are for this Club's ordinary teams?",
                                             "Which venues are fixtures, programs, historic or explicitly inactive?",
                                             "Do aliases need independent resolution and is there a physical address?"]})
        cases.append({
            "clubCandidate": club, "status": "review_only",
            "directoryReference": source_reference(directory, review["directory"]["quote"], directory_block),
            "profileReference": source_reference(profile, main_region(profile["body"])),
            "questions": ["Is affiliation confirmed by the named directory card?",
                          "Does junior eligibility apply to the Club, and is enrollment school-restricted?"],
            "linkCandidates": links, "trainingCandidates": blocks,
            "trainingStatus": "review_scoped_source" if blocks else "no_scoped_section_found",
        })
    return {"schemaVersion": 1, "status": "review_only", "cases": cases}


def transfer_cases(batch, notes, date, mode):
    batch = copy.deepcopy(batch)
    contexts = {}
    for case in batch["cases"]:
        slug = case["id"]
        original = case["sources"][1]
        case["analyze"] = True
        # Query strings, HTTP and redirected partner links remain local.
        case["links"] = [link for link in case["links"]
                         if urlsplit(link["url"]).scheme == "https"
                         and not urlsplit(link["url"]).query
                         and not urlsplit(link["url"]).path.startswith("/share/")]
        if mode == "facts":
            body = notes[slug]
            case["sources"].append({"id": "operator-facts", "url": original["url"],
                                    "body": body, "excerpt": body, "sha256": api.digest(body.encode()),
                                    "checkedAt": original["checkedAt"], "access": "accessible", "bodyRead": True})
        club, sources, observations = shadow.load_case(case, date)
        contexts[slug] = shadow.context_for(club, sources, observations, date)
    return batch, contexts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("structure", "links", "facts", "prepare-review"))
    run_mode = parser.add_mutually_exclusive_group()
    run_mode.add_argument("--live", action="store_true")
    run_mode.add_argument("--preview", action="store_true")
    run_mode.add_argument("--replay", action="store_true")
    parser.add_argument("--transfer", type=Path)
    args = parser.parse_args()
    if args.live != (args.transfer is not None):
        parser.error("--live requires a separately reviewed --transfer manifest")
    config = read(CONFIG)
    date = dt.date.fromisoformat(config["evaluationDate"])
    batch, reviews = prepare(config)
    if args.mode == "prepare-review":
        if args.live or args.preview:
            parser.error("review preparation is offline")
        write(REVIEW_OUTPUT / "review-packet.json", review_packet(batch, reviews, config))
        return
    settings = api.Settings(max_tokens=8192, timeout=90, profile="p3")
    transfer = None
    if args.mode != "structure":
        notes = read(PILOT / "operator-facts.json") if args.mode == "facts" else {}
        batch, contexts = transfer_cases(batch, notes, date, args.mode)
        if args.preview:
            write(REVIEW_OUTPUT / (args.mode + "-contexts.json"), contexts)
            return
        if args.live:
            transfer = read(local_path(api.ROOT, args.transfer))
            if set(transfer) != set(contexts) or not all(
                shadow.transfer_permitted(context, transfer.get(key)) for key, context in contexts.items()
            ):
                raise ValueError("pilot_transfer_context_mismatch")
    elif args.live or args.preview:
        parser.error("structure is offline")
    result = shadow.run(batch, reviews, date, settings=settings, live=args.live, transfer=transfer)
    suffix = "-replay" if args.replay else ""
    write(REVIEW_OUTPUT / (args.mode + suffix + "-result.json"), result)


if __name__ == "__main__":
    main()
