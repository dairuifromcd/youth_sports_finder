"""Bounded Northside adapter: shared transport, evidence, geocoder and export model.

Only the approved three club subtrees are training research leads. Club and
venue records are parsed from captured official content, never seeded results.
"""
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from discovery import Collector, SourceError, Links, main_content, within_club, regular_training_status, venue_candidates
from geocoding import resolve
from run_pipeline import ROOT, Page, stable, normalize, validate, public_projection, private_output_path, Geocoder

DIRECTORY = 'https://northsidewizards.com/players/junior-club/junior-club-contacts/'
ASSOCIATION = 'association-northside-wizards'
# Entry points and subtree boundaries, not accepted Clubs or training results.
TRAINING_LEADS = {
    'aspley-devils': '',
    'chermside-redbacks': 'faq/',
    'petrie-pythons': 'training/',
}
FACTS = ROOT / 'data/v2/evidence/northside-geocoding-verifications.json'


def directory_entries(html, checked_at):
    body = main_content(html)
    if 'Junior Club Contact' not in Page(body).text:
        raise ValueError('Unexpected directory content; previous output retained')
    rows, seen = [], {}
    group = None
    for token in re.findall(r'<h[1-6]\b[^>]*>.*?</h[1-6]>|<p\b[^>]*>.*?</p>', body, re.I | re.S):
        text = Page(token).text
        if re.match(r'<h', token, re.I):
            if re.fullmatch(r'(Boys|Girls):?', text, re.I):
                group = text.rstrip(':').lower()
            continue
        title = re.search(r'<strong\b[^>]*>(.*?)</strong>', token, re.I | re.S)
        if not title:
            continue
        name = Page(title[1]).text.strip()
        if not name:
            continue
        links = [urljoin(DIRECTORY, link['url']) for link in Links(token).links]
        roots = sorted(set(u for u in links if within_club(u, 'https://northsidewizards.com/players/junior-club/') and urlsplit(u).path.count('/') == 4))
        if len(roots) != 1 or group not in ('boys', 'girls'):
            raise ValueError('Unaccounted directory entry: missing/ambiguous official club identity or junior context')
        root = roots[0]
        if root in seen:
            seen[root]['aliases'] = sorted(set(seen[root]['aliases'] + [name]))
            continue
        excluded = bool(re.search(r'\bleague\b|\bcompetition\b', name, re.I))
        row = {'id': stable('directory-entry' if excluded else 'club', ASSOCIATION + '|' + root),
               'name': name, 'associationId': ASSOCIATION, 'website': root, 'sourceUrl': DIRECTORY,
               'checkedAt': checked_at, 'aliases': [], 'directoryGroup': group,
               'entityType': 'competition' if excluded else 'club',
               'status': 'excluded_non_club' if excluded else 'not_investigated',
               'eligibilityNote': 'Official junior club directory: ' + group + '. Confirm eligibility with the club.'}
        rows.append(row); seen[root] = row
    if not rows:
        raise ValueError('No actual directory entries parsed; previous output retained')
    return rows


def training_facts(source, club, evaluation_date):
    if not within_club(source['url'], club['website']) or not within_club(source['finalUrl'], club['website']):
        raise ValueError('Cross-club source or redirect rejected')
    if source['type'] != 'html':
        raise ValueError('Unreviewed media cannot establish a training relationship')
    body = main_content(source['text'])
    whole = Page(body).text
    # A club-specific subtree alone is insufficient when the body belongs to
    # another Club. Require an explicit identity token in actual content.
    tokens = re.findall(r'[a-z]+', urlsplit(club['website']).path.rstrip('/').split('/')[-1])
    if not all(token in normalize(whole).split() for token in tokens if len(token) > 3):
        raise ValueError('Club identity missing from body')
    facts = []
    historical_context = ' '.join(re.findall(r'\bWinter\s+20\d{2}\b', whole, re.I))
    blocks = [Page(p).text for p in re.findall(r'<p\b[^>]*>.*?</p>', body, re.I | re.S)]
    # Training allocations can be table/list based. Process only the isolated
    # body for historical sources, which are never promoted.
    if historical_context:
        blocks = [whole]
    for block in blocks:
        if not re.search(r'\btrain(?:ing)?\b', block, re.I):
            continue
        # A correct page heading cannot override an explicitly different
        # named Club in the actual training statement.
        subjects = re.findall(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,4})(?:\s+teams?)?\s+train(?:s?\b|ing\b)', block)
        for subject in subjects:
            if normalize(subject) in ('the club', 'our club', 'all teams', 'our teams'):
                continue
            if not all(token in normalize(subject).split() for token in tokens if len(token) > 3):
                raise ValueError('Different club subject in training evidence')
        names = venue_candidates(block)
        names += re.findall(r'\b([A-Z][A-Za-z]+ College)\b|\b(UniSC [A-Z][A-Za-z]+)\b', block)
        names = [n if isinstance(n, str) else next(t for t in n if t) for n in names]
        for name in dict.fromkeys(names):
            status = regular_training_status(historical_context + ' ' + block, evaluation_date)
            facts.append({'venueName': name, 'evidenceStatus': status,
                          'bodyHash': hashlib.sha256(body.encode()).hexdigest()})
    return list({(f['venueName'], f['evidenceStatus']): f for f in facts}.values())


class Fetch:
    """Bind the existing Collector to explicit adapter inputs; no second client."""
    def __init__(self, args, records):
        self.collector = Collector(args.cache, args.offline, args.refresh)
        self.hosts = {'northsidewizards.com'} | {urlsplit(r[k]).hostname for r in records for k in ('addressUrl', 'coordinateUrl') if r.get(k)}
        self.manifest, self.errors = [], []

    def read(self, url):
        source = self.collector.read(url, self.hosts)
        self.manifest.append({k: source[k] for k in ('url', 'finalUrl', 'sha256', 'checkedAt', 'type')})
        return source

    def get(self, url):
        source = self.read(url)
        return {'url': source['url'], 'html': source['text'], 'checkedAt': source['checkedAt'], 'sha256': source['sha256']}


def venue_identity(name, record=None):
    # Exact reviewed address identifies the physical site across Associations.
    # Missing address stays provisional and must never merge on name/point alone.
    return stable('venue', name + '|' + record['address']) if record else stable('venue', ASSOCIATION + '|unresolved|' + name)


def run(args):
    if args.output.resolve() == (ROOT / 'public/data/v2').resolve():
        raise ValueError('Northside requires an isolated --output; SWM exports are protected')
    records = json.loads((args.geocoding_verifications or FACTS).read_text())['venues']
    if len({normalize(r['venueName']) for r in records}) != len(records):
        raise ValueError('Ambiguous reviewed physical venue identity')
    fetch = Fetch(args, records)
    directory = fetch.read(DIRECTORY)
    if directory['finalUrl'] != DIRECTORY:
        raise ValueError('Unexpected directory redirect; previous output retained')
    entries = directory_entries(directory['text'], directory['checkedAt'])
    clubs = [entry for entry in entries if entry['entityType'] == 'club']
    venues, relations, evidence, review, registry = {}, {}, {}, {}, []
    evaluation = date.fromisoformat(args.evaluation_date)

    def item(entity, reason, source, status='unresolved', venue=None):
        key = stable('review', entity['id'] + '|' + reason + '|' + (venue or ''))
        identity = {'directoryEntryId': entity['id']} if entity.get('entityType') != 'club' else {'clubId': entity['id']}
        review[key] = {'id': key, **identity, 'venueId': venue, 'sourceUrl': source,
                       'checkedAt': directory['checkedAt'], 'status': status, 'reason': reason}

    for entry in entries:
        if entry['entityType'] != 'club':
            item(entry, 'Directory league/competition entry excluded from ordinary clubs', entry['website'], 'excluded_non_club')
            continue
        for kind in ('affiliation', 'junior_eligibility'):
            eid = stable('evidence', entry['id'] + '|' + kind)
            evidence[eid] = {'id': eid, 'kind': kind, 'clubId': entry['id'], 'sourceUrl': DIRECTORY,
                             'checkedAt': directory['checkedAt'], 'contentHash': directory['sha256'], 'status': 'confirmed'}
        slug = urlsplit(entry['website']).path.rstrip('/').split('/')[-1]
        if slug not in TRAINING_LEADS:
            item(entry, 'Not investigated in the approved three-club pilot', entry['website'], 'not_investigated')
            continue
        url = urljoin(entry['website'], TRAINING_LEADS[slug])
        entry['status'] = 'investigated'
        try:
            source = fetch.read(url)
            facts = training_facts(source, entry, evaluation)
            registry.append({'clubId': entry['id'], 'sourceUrl': url, 'status': source['status'], 'sha256': source['sha256'], 'checkedAt': source['checkedAt']})
            if not facts:
                item(entry, 'No attributable regular-training venue extracted', url, 'candidate')
            for fact in facts:
                name = fact['venueName']
                matches = [r for r in records if normalize(r['venueName']) == normalize(name)]
                record = matches[0] if len(matches) == 1 else None
                vid = venue_identity(name, record)
                venues.setdefault(vid, {'id': vid, 'name': name, 'address': '', 'suburb': '', 'coordinates': None,
                                        'geocodingStatus': 'address_unresolved'})
                rid = stable('club-venue', entry['id'] + '|' + vid + '|regular_team_training')
                eid = stable('evidence', rid + '|' + url)
                evidence[eid] = {'id': eid, 'kind': 'training', 'clubId': entry['id'], 'venueId': vid,
                                 'sourceUrl': url, 'checkedAt': source['checkedAt'], 'contentHash': source['sha256'],
                                 'bodyHash': fact['bodyHash'], 'status': fact['evidenceStatus']}
                relations[rid] = {'id': rid, 'clubId': entry['id'], 'venueId': vid, 'activityType': 'regular_team_training',
                                  'evidenceStatus': fact['evidenceStatus'], 'sourceUrl': url, 'sourceDate': None,
                                  'checkedAt': source['checkedAt'], 'evidenceId': eid}
                if fact['evidenceStatus'] != 'confirmed_regular':
                    item(entry, 'Historical training information' if fact['evidenceStatus'] == 'historical' else 'Training relationship requires review', url, fact['evidenceStatus'], vid)
        except (SourceError, ValueError) as exc:
            entry['status'] = 'unresolved'
            fetch.errors.append({'sourceUrl': url, 'reason': str(exc)})
            registry.append({'clubId': entry['id'], 'sourceUrl': url, 'status': str(exc)})
            item(entry, 'Source unavailable: ' + str(exc), url)
    if not any(r.get('status') == 'read' for r in registry):
        raise ValueError('Systemic training source failure; previous output retained')
    geocoder = Geocoder(args.gnaf_csv, args.gnaf_index)
    for venue in venues.values():
        accepted = [r for r in relations.values() if r['venueId'] == venue['id'] and r['evidenceStatus'] == 'confirmed_regular']
        if not accepted:
            continue
        try:
            resolution = resolve(venue, [venue['name']], fetch, geocoder, records)
            eid = stable('evidence', venue['id'] + '|address')
            evidence[eid] = {'id': eid, 'kind': 'address_resolution', 'venueId': venue['id'], **resolution}
        except (SourceError, ValueError) as exc:
            venue['geocodingNote'] = str(exc)
        if not venue['coordinates']:
            for relation in accepted:
                item(next(c for c in clubs if c['id'] == relation['clubId']), 'Coordinates unresolved: ' + venue.get('geocodingNote', 'No supported point'), relation['sourceUrl'], venue=venue['id'])
    features = []
    for venue in venues.values():
        point = venue['coordinates']
        if point:
            accepted = [r for r in relations.values() if r['venueId'] == venue['id'] and r['evidenceStatus'] == 'confirmed_regular']
            features.append({'type': 'Feature', 'id': venue['id'], 'geometry': {'type': 'Point', 'coordinates': [point['longitude'], point['latitude']]},
                             'properties': {'venueId': venue['id'], 'name': venue['name'], 'address': venue['address'],
                                            'clubIds': sorted({r['clubId'] for r in accepted}), **{k: point[k] for k in ('source', 'sourceUrl', 'sourceType', 'precision', 'attribution', 'licence', 'licenceUrl')}}})
    summary = {'checkedAt': max(m['checkedAt'] for m in fetch.manifest), 'evaluationDate': args.evaluation_date,
               'pipelineVersion': 'northside-portability-1', 'associationCount': 1, 'directoryEntryCount': len(entries),
               'pipelineSha256': hashlib.sha256(b''.join(Path(__file__).with_name(name).read_bytes() for name in ('northside.py', 'discovery.py', 'run_pipeline.py', 'geocoding.py')) + (args.geocoding_verifications or FACTS).read_bytes()).hexdigest(),
               'inputVersion': hashlib.sha256(json.dumps(fetch.manifest, sort_keys=True).encode()).hexdigest(),
               'clubCount': len(clubs), 'excludedEntries': sum(e['entityType'] != 'club' for e in entries),
               'clubsAttempted': sum(c['status'] != 'not_investigated' for c in clubs),
               'clubsWithConfirmedTraining': len({r['clubId'] for r in relations.values() if r['evidenceStatus'] == 'confirmed_regular'}),
               'confirmedRelationships': sum(r['evidenceStatus'] == 'confirmed_regular' for r in relations.values()),
               'historicalRelationships': sum(r['evidenceStatus'] == 'historical' for r in relations.values()),
               'candidateRelationships': sum(r['evidenceStatus'] == 'candidate' for r in relations.values()),
               'uniqueTrainingVenues': len({r['venueId'] for r in relations.values() if r['evidenceStatus'] == 'confirmed_regular'}),
               'mappedVenues': len(features), 'reviewQueueItems': len(review),
               'gnafStatus': 'Not Verified — no usable real G-NAF match' if not any(v.get('gnafStatus') == 'matched' for v in venues.values()) else 'Verified',
               'inputManifest': fetch.manifest, 'sourceFailures': fetch.errors,
               'limitations': ['Source-backed regular training; undated sources do not independently confirm the current season.',
                               'Campus points do not identify hall entrances.', 'Actual arrangements may vary by team or age group; enquire using official Club links.']}
    pilot = {'associations': [{'id': ASSOCIATION, 'name': 'Northside Basketball Inc. (Northside Wizards)', 'sourceUrl': DIRECTORY, 'checkedAt': directory['checkedAt']}],
             'clubs': clubs, 'venues': sorted(venues.values(), key=lambda v: v['id']), 'clubVenues': sorted(relations.values(), key=lambda r: r['id']),
             'directoryEntries': entries, 'sourceRegistry': registry, 'evidence': sorted(evidence.values(), key=lambda e: e['id']),
             'reviewItems': sorted(review.values(), key=lambda r: r['id']), 'summary': summary}
    validate(pilot)
    private = private_output_path(args.output)
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text(json.dumps(pilot, indent=2) + '\n')
    public = public_projection(pilot)
    public['directoryEntries'] = [{k: entry[k] for k in ('id', 'name', 'associationId', 'website', 'sourceUrl', 'checkedAt', 'entityType', 'status', 'eligibilityNote')}
                                  for entry in entries]
    # Status is necessary product information, not an operational research detail.
    for source, target in zip(clubs, public['clubs']):
        target['trainingInvestigationStatus'] = source['status']
    for source, target in zip(pilot['reviewItems'], public['reviewItems']):
        if 'directoryEntryId' in source:
            target['directoryEntryId'] = source['directoryEntryId']
        if source['status'] in ('not_investigated', 'excluded_non_club'):
            target['reason'] = source['reason']
    args.output.mkdir(parents=True, exist_ok=True)
    for name, obj in [('pilot.json', public), ('summary.json', public['summary']), ('review.json', public['reviewItems']), ('venues.geojson', {'type': 'FeatureCollection', 'features': features})]:
        temporary = args.output / (name + '.tmp')
        temporary.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
        temporary.replace(args.output / name)
    return public['summary']
