"""Deterministic offline integration of reviewed, minimized Association snapshots.

No collection/geocoding occurs here. Identity matches require explicit reviewed
configuration; equal names or coordinates never establish physical identity.
"""
import argparse
import copy
from datetime import date, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit
from discovery import FB, facebook_entry_type
from output_paths import CLAIM_GATE, COMBINED, INPUTS, PRIVATE_RUNS, PUBLIC, isolated_path, local_path, overlaps

ROOT = Path(__file__).resolve().parents[2]
LEGACY_CONFIG = ROOT / 'data/v2/inputs/associations.json'
DEFAULT_CONFIG = ROOT / 'data/v2/inputs/associations-v2.json'
OUTPUT = ROOT / COMBINED
# Retain the earlier manifest approvals for isolated historical rebuilds.
APPROVED_CONFIG_SHA256 = '36f2ab0541c6ef440f62c46651f0008c6b2652b5d02fc28de7421718092d9e72'
APPROVED_CONFIG_V2_SHA256 = '2216d4fc5c31fca0ef475a5f6ba87b71fe39a36e3bb3c88fe67a2c1e46cdd3b2'
APPROVED_CONFIG_V3_SHA256 = 'ca01643bdc605bfddff31ba35e436cfba63ee800ebab58064e43cfde4fd98580'
APPROVED_CONFIG_V4_SHA256 = 'c5ea18472096b4797d02fecfe67fbf519f6e4134dad12c87332945ece54a991c'
APPROVED_CONFIG_V5_SHA256 = '4f490b1bcb453de7aca607380dbc73366f37655546fc45fc6fb1a0fdd488b9be'
GROUPS = ('associations', 'clubs', 'venues', 'clubVenues', 'evidence', 'reviewItems', 'directoryEntries')
FIELDS = {
    'associations': 'id name sourceUrl checkedAt',
    'clubs': 'id name associationId website sourceUrl checkedAt eligibilityNote trainingInvestigationStatus officialEntries',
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
    if not isinstance(value, str) or any(c.isspace() for c in value):
        raise ValueError('Invalid public source URL')
    parsed = urlsplit(value)
    if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username is not None:
        raise ValueError('Invalid public source URL')
    # Reading an explicitly supplied port also verifies its syntax and range.
    if ':' in parsed.netloc and parsed.port is not None and parsed.port == 0:
        raise ValueError('Invalid public source URL')


def checked_date(value):
    if isinstance(value, str):
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            date.fromisoformat(value)
            return
        if 'T' in value and datetime.fromisoformat(value).utcoffset() is not None:
            return
    raise ValueError('Invalid public checked date')


def number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def integers(value, keys):
    if (not isinstance(value, dict) or value.keys() - keys
            or any(type(count) is not int or count < 0 for count in value.values())):
        raise ValueError('Invalid public counter fields')


def strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


CRS_FIELDS = {'plsDeclaredCrs', 'verifiedRawCrs', 'outputCrs', 'method', 'originalCoordinates',
              'qscfAddressId', 'verificationSources'}
SOURCE_KINDS = {'html', 'facebook', 'pdf', 'image'}
SUMMARY_COUNTS = set(('associationCount clubCount clubsAttempted clubsWithConfirmedTraining uniqueTrainingVenues '
                      'gnafMatchedVenues verifiedFallbackCoordinates officialCampusCoordinates plsCoordinates '
                      'officialSportsCoordinates openGeospatialCoordinates confirmedRelationships mappedVenues '
                      'reviewQueueItems directoryEntryCount excludedEntries historicalRelationships '
                      'candidateRelationships venueRecords venueEntities relationshipCount mapMarkerCount').split())
SUMMARY_DATES = {'checkedAt', 'runAt', 'evaluationDate'}
SUMMARY_TEXT = {'pipelineVersion', 'coordinateAttribution', 'gnafStatus', 'inputVersion'}
SUMMARY_LISTS = {'baselineMissing', 'baselineAdditional', 'limitations'}
SUMMARY_FIELDS = SUMMARY_COUNTS | SUMMARY_TEXT | SUMMARY_DATES | SUMMARY_LISTS | {
    'offline', 'sourceCoverage', 'visualReviewedSources', 'processedSources',
    'identityConflicts', 'venueMatches', 'perAssociation',
}
MATCH_FIELDS = {'canonicalVenueId', 'aliasVenueId', 'sourceUrl', 'checkedAt'}
NULLABLE_ROW_FIELDS = {'website', 'eligibilityNote', 'sourceDate', 'venueId'}
OFFICIAL_ENTRY_TYPES = {'website', 'facebook_page', 'facebook_group', 'association_profile'}


def check_owner_verification(value):
    if not isinstance(value, dict) or value.keys() != {'type', 'checkedAt'} or value['type'] != 'owner_verified':
        raise ValueError('Invalid Owner Verified provenance')
    checked_date(value['checkedAt'])


def check_coordinates(point, *, allow_owner_verified=False):
    if point is None:
        return
    fields = set(FIELDS['coordinates'].split())
    if allow_owner_verified:
        fields.add('ownerVerified')
    if not isinstance(point, dict) or point.keys() - fields:
        raise ValueError('Unexpected coordinate schema')
    for key, value in point.items():
        if key == 'ownerVerified':
            check_owner_verification(value)
            continue
        if key in ('longitude', 'latitude', 'matchConfidence'):
            valid = number(value)
        elif key == 'crsProvenance':
            if not isinstance(value, dict) or value.keys() != CRS_FIELDS:
                raise ValueError('Unexpected CRS provenance schema')
            if value['plsDeclaredCrs'] is not None and not isinstance(value['plsDeclaredCrs'], str):
                raise ValueError('Invalid declared CRS')
            for label in ('verifiedRawCrs', 'outputCrs', 'method'):
                if not isinstance(value[label], str):
                    raise ValueError('Invalid CRS provenance value')
            original = value['originalCoordinates']
            if not isinstance(original, list) or len(original) != 2 or not all(map(number, original)):
                raise ValueError('Invalid CRS original coordinates')
            if type(value['qscfAddressId']) is not int or not strings(value['verificationSources']):
                raise ValueError('Invalid CRS address or source references')
            for source in value['verificationSources']:
                url(source)
            continue
        else:
            valid = isinstance(value, str) or key == 'dataCurrency' and value is None
        if not valid:
            raise ValueError('Invalid coordinate field: ' + key)
        if key == 'checkedAt':
            checked_date(value)
        if key in ('sourceUrl', 'licenceUrl'):
            url(value)


def check_public_row(group, row, *, allow_owner_verified=False):
    fields = set(FIELDS[group].split())
    if allow_owner_verified and group in ('associations', 'clubs', 'venues', 'clubVenues'):
        fields.add('ownerVerified')
    if allow_owner_verified and group == 'clubs':
        fields.add('youthVerified')
    if not isinstance(row, dict) or row.keys() - fields:
        raise ValueError('Unexpected public fields in ' + group)
    for key, value in row.items():
        if key == 'ownerVerified':
            check_owner_verification(value)
        elif key == 'youthVerified':
            if type(value) is not bool or 'ownerVerified' not in row:
                raise ValueError('Invalid Owner Verified youth eligibility')
        elif key == 'coordinates':
            check_coordinates(value, allow_owner_verified=allow_owner_verified)
        elif key == 'officialEntries':
            check_official_entries(value)
        elif value is None and key in NULLABLE_ROW_FIELDS:
            continue
        elif not isinstance(value, str):
            raise ValueError('Invalid public value in ' + group)
        elif key == 'checkedAt':
            checked_date(value)
        elif key in ('sourceUrl', 'addressSourceUrl', 'website') and value:
            url(value)


def check_official_entries(entries):
    if not isinstance(entries, list):
        raise ValueError('Unexpected Club entry list')
    seen = set()
    for entry in entries:
        if (not isinstance(entry, dict) or entry.keys() != {'type', 'url'}
                or not isinstance(entry['type'], str) or entry['type'] not in OFFICIAL_ENTRY_TYPES):
            raise ValueError('Unexpected Club entry')
        url(entry['url'])
        kind = entry['type']
        target = entry['url']
        valid = (facebook_entry_type(target) == kind if kind.startswith('facebook_')
                 else urlsplit(target).hostname not in FB)
        if not valid or target in seen:
            raise ValueError('Invalid or duplicated Club entry destination')
        seen.add(target)


def check_summary(summary, club_ids):
    if not isinstance(summary, dict) or summary.keys() - SUMMARY_FIELDS:
        raise ValueError('Unexpected public summary fields')
    integers({k: summary[k] for k in summary.keys() & SUMMARY_COUNTS}, SUMMARY_COUNTS)
    for key in summary.keys() & SUMMARY_DATES:
        checked_date(summary[key])
    for key in summary.keys() & SUMMARY_TEXT:
        if not isinstance(summary[key], str):
            raise ValueError('Invalid public summary text')
    for key in summary.keys() & SUMMARY_LISTS:
        if not strings(summary[key]):
            raise ValueError('Invalid public summary list')
    if 'offline' in summary and type(summary['offline']) is not bool:
        raise ValueError('Invalid public offline flag')
    for key in summary.keys() & {'visualReviewedSources', 'processedSources'}:
        integers(summary[key], SOURCE_KINDS)
    if 'sourceCoverage' in summary:
        coverage = summary['sourceCoverage']
        if not isinstance(coverage, dict) or coverage.keys() - club_ids:
            raise ValueError('Unexpected Club in public source coverage')
        for counts in coverage.values():
            integers(counts, SOURCE_KINDS)
    for key in summary.keys() & {'identityConflicts', 'venueMatches', 'perAssociation'}:
        if not isinstance(summary[key], list):
            raise ValueError('Invalid public integration summary list')
        for record in summary[key]:
            if not isinstance(record, dict):
                raise ValueError('Invalid public integration summary record')
            if key == 'identityConflicts':
                if (record.keys() != {'venueIds', 'status', 'reason'} or not strings(record['venueIds'])
                        or any(not isinstance(record[name], str) for name in ('status', 'reason'))):
                    raise ValueError('Invalid public identity conflict')
            elif key == 'venueMatches':
                entities = {'canonicalVenue', 'aliasVenue'}
                if record.keys() != MATCH_FIELDS | entities:
                    raise ValueError('Invalid public venue match')
                check_match({field: record[field] for field in MATCH_FIELDS})
                for entity in entities:
                    check_public_row('venues', record[entity])
            else:
                counts = {'clubCount', 'confirmedRelationships', 'mappedVenues'}
                if record.keys() != counts | {'associationId'} or not isinstance(record['associationId'], str):
                    raise ValueError('Invalid public Association summary')
                integers({field: record[field] for field in counts}, counts)


def check_match(match):
    if (not isinstance(match, dict) or match.keys() != MATCH_FIELDS
            or any(not isinstance(value, str) or not value for value in match.values())):
        raise ValueError('Unexpected reviewed match metadata')
    url(match['sourceUrl'])
    checked_date(match['checkedAt'])


def check_public_projection(pilot, *, allow_owner_verified=False):
    """Check the recursive published shape separately from relationship admission."""
    if not isinstance(pilot, dict) or pilot.keys() - (set(GROUPS) | {'summary'}):
        raise ValueError('Unexpected public snapshot fields')
    for group in GROUPS:
        rows = pilot.get(group, [] if group == 'directoryEntries' else None)
        if not isinstance(rows, list):
            raise ValueError('Missing snapshot group: ' + group)
        for row in rows:
            check_public_row(group, row, allow_owner_verified=allow_owner_verified)
    check_summary(pilot.get('summary'), {row['id'] for row in pilot['clubs'] if 'id' in row})


def norm(value):
    return re.sub(r'[^a-z0-9]+', ' ', value.lower()).strip()


def active(relation):
    return relation['activityType'] == 'regular_team_training' and relation['evidenceStatus'] == 'confirmed_regular'


def validate(pilot, *, allow_owner_verified=False):
    """Validate current projection, references and coordinate attribution, not counts."""
    check_public_projection(pilot, allow_owner_verified=allow_owner_verified)
    checked_date(pilot['summary'].get('checkedAt'))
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
            if group in ('clubs', 'associations', 'venues') and not row.get('name'):
                raise ValueError('Missing entity name')
            if group in ('clubs', 'associations', 'clubVenues'):
                if (not row.get('sourceUrl') and not row.get('ownerVerified')) or not row.get('checkedAt'):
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
        lng, lat = point.get('longitude'), point.get('latitude')
        if not all(map(number, (lng, lat))) or not (138 <= lng <= 154 and -29.2 <= lat <= -9):
            raise ValueError('Invalid coordinates')
        required = ['precision', 'source', 'attribution', 'licence', 'checkedAt']
        if not point.get('ownerVerified'):
            required.extend(('sourceUrl', 'licenceUrl'))
        for key in required:
            if not point.get(key):
                raise ValueError('Missing coordinate provenance: ' + key)
        if point['precision'] not in ('school_campus', 'property', 'basketball_hall'):
            raise ValueError('Unsupported coordinate precision')


def load_inputs(config_path=DEFAULT_CONFIG):
    config_body = local_path(ROOT, config_path).read_bytes()
    if hashlib.sha256(config_body).hexdigest() not in (
        APPROVED_CONFIG_SHA256, APPROVED_CONFIG_V2_SHA256, APPROVED_CONFIG_V3_SHA256,
        APPROVED_CONFIG_V4_SHA256, APPROVED_CONFIG_V5_SHA256,
    ):
        raise ValueError('Unapproved combined configuration')
    config = json.loads(config_body)
    if config.get('schemaVersion') != 1 or not config.get('inputs'):
        raise ValueError('Unsupported or empty input configuration')
    pilots = []
    for item in config['inputs']:
        path = local_path(ROOT, ROOT / item['path'])
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != item['sha256']:
            raise ValueError('Input checksum mismatch: ' + item['path'])
        if item.get('provenancePath'):
            provenance_path = local_path(ROOT, ROOT / item['provenancePath'])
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
        check_match(match)
        canonical, alias = match['canonicalVenueId'], match['aliasVenueId']
        if canonical == alias or canonical not in venues or alias not in venues or alias in aliases or canonical in aliases or alias in aliases.values():
            raise ValueError('Invalid or ambiguous reviewed venue match')
        a, b = venues[canonical], venues[alias]
        # A reviewed match cannot override conflicting physical addresses/names.
        if not a['address'] or norm(a['address']) != norm(b['address']) or norm(a['name']) != norm(b['name']):
            raise ValueError('Reviewed match conflicts with physical identity/address')
        if not a.get('addressSourceUrl') or not b.get('addressSourceUrl') or not match.get('checkedAt'):
            raise ValueError('Missing reviewed identity evidence')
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
    output = local_path(ROOT, output)
    if output != ROOT / COMBINED:
        isolated_path(ROOT, output, (INPUTS, PUBLIC, PRIVATE_RUNS, CLAIM_GATE, '.git'))
    if overlaps(output, local_path(ROOT, config_path)):
        raise ValueError('Output must be isolated from source configuration')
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
