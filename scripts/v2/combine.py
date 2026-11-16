"""Deterministic offline integration of reviewed, minimized Association snapshots.

No collection/geocoding occurs here. Identity matches require explicit reviewed
configuration; equal names or coordinates never establish physical identity.
"""
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / 'data/v2/inputs/associations.json'
OUTPUT = ROOT / 'public/data/v2/combined'
GROUPS = ('associations', 'clubs', 'venues', 'clubVenues', 'evidence', 'reviewItems', 'directoryEntries')
FIELDS = {
    'associations': 'id name sourceUrl checkedAt',
    'clubs': 'id name associationId website sourceUrl checkedAt eligibilityNote trainingInvestigationStatus',
    'venues': 'id name address suburb coordinates addressSourceUrl geocodingStatus gnafStatus',
    'clubVenues': 'id clubId venueId activityType sourceUrl sourceDate checkedAt evidenceStatus evidenceId',
    'evidence': 'id kind clubId venueId sourceUrl sourceDate checkedAt status',
    'reviewItems': 'id clubId venueId directoryEntryId sourceUrl checkedAt status reason',
    'directoryEntries': 'id name associationId website sourceUrl checkedAt entityType status eligibilityNote',
    'coordinates': 'longitude latitude source sourceUrl sourceType precision matchedAddress centreCode campus dataCurrency attribution licence licenceUrl verificationStatus checkedAt gnafPid release featureId coordinateMethod lotPlan geocodeType matchConfidence crsProvenance',
}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def url(value):
    if not isinstance(value, str) or urlsplit(value).scheme not in ('https', 'http') or not urlsplit(value).netloc:
        raise ValueError('Invalid public source URL')


def norm(value):
    return re.sub(r'[^a-z0-9]+', ' ', value.lower()).strip()


def active(relation):
    return relation['activityType'] == 'regular_team_training' and relation['evidenceStatus'] == 'confirmed_regular'


def validate(pilot, strict=True):
    """Validate current projection, references and coordinate attribution, not counts."""
    if not isinstance(pilot, dict) or not isinstance(pilot.get('summary'), dict):
        raise ValueError('Invalid snapshot schema')
    if not isinstance(pilot['summary'].get('checkedAt'), str):
        raise ValueError('Missing snapshot checked date')
    ids = {}
    for group in GROUPS:
        rows = pilot.get(group, [] if group == 'directoryEntries' else None)
        if not isinstance(rows, list):
            raise ValueError('Missing snapshot group: ' + group)
        ids[group] = set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id']:
                raise ValueError('Invalid entity identity in ' + group)
            if row['id'] in ids[group]:
                raise ValueError('Duplicate IDs in ' + group)
            ids[group].add(row['id'])
            if strict and set(row) - set(FIELDS[group].split()):
                raise ValueError('Unexpected public fields in ' + group)
            for key in ('sourceUrl', 'addressSourceUrl', 'website'):
                if row.get(key):
                    url(row[key])
            if group in ('clubs', 'associations', 'venues') and not row.get('name'):
                raise ValueError('Missing entity name')
            if group in ('clubs', 'associations', 'clubVenues'):
                if not row.get('sourceUrl') or not row.get('checkedAt'):
                    raise ValueError('Missing source/date provenance')
    for group in GROUPS:
        for row in pilot.get(group, []):
            for key, target in [('associationId', 'associations'), ('clubId', 'clubs'), ('venueId', 'venues'), ('directoryEntryId', 'directoryEntries'), ('evidenceId', 'evidence')]:
                if row.get(key) and row[key] not in ids[target]:
                    raise ValueError('Broken reference: ' + key)
    for club in pilot['clubs']:
        if club.get('associationId') not in ids['associations']:
            raise ValueError('Club missing Association')
    pairs = set()
    for relation in pilot['clubVenues']:
        if relation.get('clubId') not in ids['clubs'] or relation.get('venueId') not in ids['venues']:
            raise ValueError('Broken club/venue relationship')
        if not relation.get('activityType') or not relation.get('evidenceStatus'):
            raise ValueError('Missing relationship classification')
        pair = (relation['clubId'], relation['venueId'], relation['activityType'], relation['evidenceStatus'])
        if pair in pairs:
            raise ValueError('Duplicate relationship')
        pairs.add(pair)
    for venue in pilot['venues']:
        if not isinstance(venue.get('address'), str):
            raise ValueError('Invalid venue address')
        point = venue.get('coordinates')
        if point is None:
            continue
        if not isinstance(point, dict) or set(point) - set(FIELDS['coordinates'].split()):
            raise ValueError('Unexpected coordinate schema')
        lng, lat = point.get('longitude'), point.get('latitude')
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (lng, lat)) or not (138 <= lng <= 154 and -29.2 <= lat <= -9):
            raise ValueError('Invalid coordinates')
        for key in ('precision', 'source', 'sourceUrl', 'attribution', 'licence', 'licenceUrl', 'checkedAt'):
            if not point.get(key):
                raise ValueError('Missing coordinate provenance: ' + key)
        if point['precision'] not in ('school_campus', 'property', 'basketball_hall'):
            raise ValueError('Unsupported coordinate precision')
        url(point['sourceUrl'])
        url(point['licenceUrl'])


def load_inputs(config_path=DEFAULT_CONFIG):
    config = json.loads(Path(config_path).read_text())
    if config.get('schemaVersion') != 1 or not config.get('inputs'):
        raise ValueError('Unsupported or empty input configuration')
    pilots = []
    for item in config['inputs']:
        path = (ROOT / item['path']).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError('Inputs must remain project-local')
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != item['sha256']:
            raise ValueError('Input checksum mismatch: ' + item['path'])
        if item.get('provenancePath'):
            provenance_path = (ROOT / item['provenancePath']).resolve()
            if not provenance_path.is_relative_to(ROOT):
                raise ValueError('Provenance must remain project-local')
            provenance_body = provenance_path.read_bytes()
            provenance = json.loads(provenance_body)
            if hashlib.sha256(provenance_body).hexdigest() != item.get('provenanceSha256') or provenance.get('snapshotSha256') != item['sha256'] or provenance.get('baselineCommit') != item['baselineCommit'] or provenance.get('pipelineVersion') != item['pipelineVersion'] or provenance.get('checkedAt') != item['checkedAt']:
                raise ValueError('Snapshot provenance mismatch')
        pilot = json.loads(body)
        validate(pilot)
        if len(pilot['associations']) != 1 or pilot['associations'][0]['id'] != item['associationId']:
            raise ValueError('Input Association identity mismatch')
        if pilot['summary'].get('pipelineVersion') != item['pipelineVersion'] or pilot['summary']['checkedAt'] != item['checkedAt']:
            raise ValueError('Input provenance mismatch')
        if not re.fullmatch(r'[a-f0-9]{40}', item.get('baselineCommit', '')):
            raise ValueError('Missing input baseline provenance')
        pilots.append(pilot)
    return config, pilots


def combine(pilots, venue_matches=()):
    if not pilots:
        raise ValueError('No Association inputs')
    result = {group: [] for group in GROUPS}
    owners = {}
    seen = {group: set() for group in GROUPS}
    for pilot in pilots:
        validate(pilot)
        aid = pilot['associations'][0]['id']
        for group in GROUPS:
            for row in pilot.get(group, []):
                if row['id'] in seen[group]:
                    raise ValueError('Unexpected duplicate entity ID in ' + group)
                seen[group].add(row['id'])
                result[group].append(copy.deepcopy(row))
                if group == 'venues':
                    owners[row['id']] = aid
    venues = {v['id']: v for v in result['venues']}
    aliases = {}
    decisions = []
    for match in venue_matches:
        if not isinstance(match, dict) or set(match) != {'canonicalVenueId', 'aliasVenueId', 'sourceUrl', 'checkedAt'}:
            raise ValueError('Unexpected reviewed match metadata')
        canonical, alias = match['canonicalVenueId'], match['aliasVenueId']
        if canonical == alias or canonical not in venues or alias not in venues or alias in aliases or canonical in aliases or alias in aliases.values():
            raise ValueError('Invalid or ambiguous reviewed venue match')
        a, b = venues[canonical], venues[alias]
        # A reviewed match cannot override conflicting physical addresses/names.
        if not a['address'] or norm(a['address']) != norm(b['address']) or norm(a['name']) != norm(b['name']):
            raise ValueError('Reviewed match conflicts with physical identity/address')
        if not a.get('addressSourceUrl') or not b.get('addressSourceUrl') or not match.get('checkedAt'):
            raise ValueError('Missing reviewed identity evidence')
        url(match.get('sourceUrl'))
        if a.get('coordinates') != b.get('coordinates'):
            raise ValueError('Reviewed match has conflicting coordinate provenance')
        aliases[alias] = canonical
        decisions.append({**copy.deepcopy(match), 'canonicalVenue': copy.deepcopy(a), 'aliasVenue': copy.deepcopy(b)})
    for group in ('clubVenues', 'evidence', 'reviewItems'):
        for row in result[group]:
            if row.get('venueId') in aliases:
                row['venueId'] = aliases[row['venueId']]
    result['venues'] = [v for v in result['venues'] if v['id'] not in aliases]
    # Same address/name is merely a review lead, never an automatic merge.
    remaining = result['venues']
    conflicts = []
    for index, a in enumerate(remaining):
        for b in remaining[index + 1:]:
            if owners[a['id']] == owners[b['id']]:
                continue
            if norm(a['name']) == norm(b['name']) or (a['address'] and norm(a['address']) == norm(b['address'])):
                pair = sorted([a['id'], b['id']])
                conflicts.append({'venueIds': pair, 'status': 'identity_review', 'reason': 'Possible cross-Association physical identity; retained separately pending reviewed evidence'})
                result['reviewItems'].append({'id': 'review-integration-' + hashlib.sha256('|'.join(pair).encode()).hexdigest()[:16], 'venueId': pair[0], 'status': 'identity_review', 'reason': 'Possible cross-Association physical identity; separate records retained'})
    accepted = [r for r in result['clubVenues'] if active(r)]
    accepted_ids = {r['venueId'] for r in accepted}
    mapped = [v for v in remaining if v['id'] in accepted_ids and v.get('coordinates')]
    summary = {
        'checkedAt': max(p['summary']['checkedAt'] for p in pilots), 'pipelineVersion': 'combined-v1',
        'associationCount': len(result['associations']), 'clubCount': len(result['clubs']),
        'venueRecords': sum(len(p['venues']) for p in pilots), 'venueEntities': len(remaining),
        'relationshipCount': len(result['clubVenues']), 'confirmedRelationships': len(accepted),
        'historicalRelationships': sum(r['evidenceStatus'] == 'historical' for r in result['clubVenues']),
        'uniqueTrainingVenues': len(accepted_ids), 'mappedVenues': len(mapped),
        'mapMarkerCount': len({(v['coordinates']['longitude'], v['coordinates']['latitude']) for v in mapped}),
        'clubsWithConfirmedTraining': len({r['clubId'] for r in accepted}),
        'reviewQueueItems': len(result['reviewItems']), 'identityConflicts': conflicts, 'venueMatches': decisions,
        'gnafStatus': 'Not Verified — no usable real G-NAF match' if not any(v.get('gnafStatus') == 'matched' for v in remaining) else 'Verified matches available',
        'coordinateAttribution': ' | '.join(sorted({v['coordinates']['attribution'] for v in mapped})),
        'limitations': ['Only source-backed regular team training is mapped; undated sources do not independently confirm the current season.', 'Campus/property coordinates are approximate, not hall entrances.', 'Training locations may vary by team and age group. Contact the club for current arrangements.'],
        'perAssociation': [{ 'associationId': p['associations'][0]['id'], 'clubCount': len(p['clubs']), 'confirmedRelationships': sum(active(r) for r in p['clubVenues']), 'mappedVenues': sum(v.get('coordinates') is not None and any(active(r) and r['venueId'] == v['id'] for r in p['clubVenues']) for v in p['venues'])} for p in pilots],
    }
    result['summary'] = summary
    for group in GROUPS:
        result[group].sort(key=lambda row: row['id'])
    validate(result)
    features = []
    for venue in sorted(mapped, key=lambda v: v['id']):
        point = venue['coordinates']
        features.append({'type': 'Feature', 'id': venue['id'], 'geometry': {'type': 'Point', 'coordinates': [point['longitude'], point['latitude']]}, 'properties': {'venueId': venue['id'], 'name': venue['name'], 'address': venue['address'], 'clubIds': sorted({r['clubId'] for r in accepted if r['venueId'] == venue['id']}), **{k: point[k] for k in ('source', 'sourceUrl', 'sourceType', 'precision', 'attribution', 'licence', 'licenceUrl')}}})
    return {'pilot.json': result, 'summary.json': summary, 'review.json': result['reviewItems'], 'venues.geojson': {'type': 'FeatureCollection', 'features': features}}


def generate(config_path=DEFAULT_CONFIG, output=OUTPUT):
    config, pilots = load_inputs(config_path)
    outputs = combine(pilots, config.get('venueMatches', []))
    requested_output = Path(output)
    if requested_output.is_symlink() or any(parent.is_symlink() for parent in requested_output.absolute().parents):
        raise ValueError('Output symlinks are not supported')
    output = requested_output.resolve()
    if not output.is_relative_to(ROOT) or output == ROOT or any((ROOT / item['path']).resolve().is_relative_to(output) for item in config['inputs']):
        raise ValueError('Output must be isolated from source inputs')
    if output.exists() and (not output.is_dir() or any(p.is_symlink() or not p.is_file() or p.name not in outputs for p in output.iterdir())):
        raise ValueError('Output contains unrelated files; refusing replacement')
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.combined-stage-', dir=output.parent))
    backup = output.with_name(output.name + '.previous')
    try:
        # Entire snapshot is encoded and re-read successfully before any replacement.
        for name, data in outputs.items():
            (stage / name).write_bytes(encoded(data))
        validate(json.loads((stage / 'pilot.json').read_text()))
        if backup.exists():
            raise ValueError('Previous interrupted output replacement needs review: ' + str(backup))
        if output.exists():
            os.replace(output, backup)
        try:
            os.replace(stage, output)
        except BaseException:
            if backup.exists():
                os.replace(backup, output)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return outputs['summary.json']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    try:
        print(json.dumps(generate(args.config, args.output), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, 'Combined generation failed; previous usable output retained: ' + str(error) + '\n')
