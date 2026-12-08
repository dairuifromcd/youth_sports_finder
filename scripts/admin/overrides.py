"""Manual overrides for the private Local Admin working dataset."""
from copy import deepcopy
from datetime import date, datetime, timezone
import re
from urllib.parse import parse_qsl, unquote, urlsplit
from uuid import uuid4

import combine

MANUAL_GROUPS = ('associations', 'clubs', 'venues', 'clubVenues')
REFERENCE_GROUPS = dict(associationId='associations', clubId='clubs', venueId='venues',
                        directoryEntryId='directoryEntries', evidenceId='evidence')
LINK_FIELDS = {'officialEntries', 'website'}
FACEBOOK_HOSTS = {'facebook.com', 'www.facebook.com', 'm.facebook.com'}
TRACKING_QUERY = {'fbclid', 'gclid'}
UNKNOWN_YOUTH = 'Youth eligibility has not yet been verified.'
CONTACT = re.compile(r'\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|\b(?:\+61\s?|0)[23478](?:[ ()-]*\d){8}\b', re.I)


def indexed(pilot):
    return {group: {row['id']: deepcopy(row) for row in pilot.get(group, [])} for group in combine.GROUPS}


def normalized_url(value):
    if not value:
        return None
    parsed = urlsplit(value)
    hostname = (parsed.hostname or '').lower()
    host = 'facebook.com' if hostname in FACEBOOK_HOSTS else hostname.removeprefix('www.')
    port = parsed.port
    if (parsed.scheme, port) in {('http', 80), ('https', 443)}:
        port = None
    significant = [(key, item) for key, item in parse_qsl(parsed.query, keep_blank_values=True)
                   if not key.lower().startswith('utm_') and key.lower() not in TRACKING_QUERY]
    query = tuple(sorted(significant, key=lambda pair: pair[0]))
    return (host, port, parsed.path.rstrip('/'), query)


def legacy_entry(club):
    value = club.get('website')
    if not value:
        return None
    combine.url(value)
    if normalized_url(value) == normalized_url(club.get('sourceUrl')):
        return None
    url = urlsplit(value)
    path = url.path.lower()
    if url.hostname in FACEBOOK_HOSTS:
        kind = 'facebook_group' if path.startswith('/groups/') else 'facebook_page'
    elif (re.search(r'/(?:contact(?:-us)?|register|registration|signup|userregistration)(?:/|$)', path)
          or url.hostname.startswith('registration.')):
        return None
    elif url.hostname == urlsplit(club.get('sourceUrl') or '').hostname:
        kind = 'association_profile'
    else:
        kind = 'website'
    return {'type': kind, 'url': value}


def effective_official_entries(club):
    if club.get('officialEntries'):
        return club['officialEntries']
    legacy = legacy_entry(club)
    return [legacy] if legacy else []


def with_website_edit(before, after):
    old = legacy_entry(before)
    new = legacy_entry(after)
    entries = {normalized_url(entry['url']): entry for entry in effective_official_entries(before)}
    if old:
        entries.pop(normalized_url(old['url']), None)
    if new:
        entries[normalized_url(new['url'])] = new
    return list(entries.values())


def assign_official_entries(club, entries):
    club['officialEntries'] = deepcopy(entries)
    # Keep the legacy fallback coherent, including when all entries are removed.
    club['website'] = next((entry['url'] for entry in entries if entry['type'] == 'website'), None)


def identity_keys(group, row):
    name = combine.norm(row.get('name', ''))
    if group == 'associations':
        target = normalized_url(row.get('sourceUrl'))
        return {key for key in (('name', name) if name else None, ('url', target) if target else None) if key}
    if group == 'clubs':
        affiliation = row.get('associationId')
        keys = {('name', affiliation, name)} if affiliation and name else set()
        links = [entry['url'] for entry in effective_official_entries(row) if entry['type'] != 'association_profile']
        keys.update(('official', affiliation, normalized_url(link)) for link in links if link)
        return keys
    if group == 'venues':
        address = combine.norm(row.get('address', ''))
        return {('physical', name, address)} if name and address else set()
    if group == 'clubVenues' and row.get('clubId') and row.get('venueId'):
        return {('relationship', row['clubId'], row['venueId'], row.get('activityType'), row.get('evidenceStatus'))}
    return set()


def conflicts_with(rows, group, row):
    keys = identity_keys(group, row)
    return [item['id'] for item in rows.values()
            if item['id'] != row['id'] and keys.intersection(identity_keys(group, item))]


def possible_venue_matches(rows, venue):
    name = combine.norm(venue.get('name', ''))
    address = combine.norm(venue.get('address', ''))
    for other in rows.values():
        if other['id'] == venue['id']:
            continue
        other_address = combine.norm(other.get('address', ''))
        if (address and address == other_address
                or name and name == combine.norm(other.get('name', '')) and not (address and other_address)):
            yield other['id']


def remap(row, aliases):
    for field, group in REFERENCE_GROUPS.items():
        if row.get(field) in aliases[group]:
            row[field] = aliases[group][row[field]]


def prune_references(rows, removed):
    """Cascade explicit deletions through referencing rows, never through shared venues."""
    while True:
        orphaned = [(group, id_) for group, entities in rows.items() for id_, row in entities.items()
                    if any((target, row.get(field)) in removed for field, target in REFERENCE_GROUPS.items())]
        if not orphaned:
            return
        for group, id_ in orphaned:
            rows[group].pop(id_)
            removed.add((group, id_))


def as_pilot(baseline, rows):
    return {**baseline, **{group: sorted(entities.values(), key=lambda row: row['id'])
                           for group, entities in rows.items()}}


def apply_candidates(baseline, candidates):
    rows = indexed(baseline)
    removed = set()
    aliases = {group: {} for group in combine.GROUPS}
    for group in combine.GROUPS:
        for change_ in candidates:
            if change_.get('group') != group:
                continue
            id_ = change_['id']
            if change_['action'] == 'delete':
                rows[group].pop(id_, None)
                removed.add((group, id_))
                continue
            if change_['action'] != 'upsert':
                raise ValueError('Unknown candidate action')
            value = deepcopy(change_['value'])
            if group == 'clubs' and change_.get('appendOfficialEntries'):
                if id_ not in rows[group]:
                    raise ValueError('Approve the Club affiliation with or before its official links')
                entries = {normalized_url(entry['url']): entry for entry in effective_official_entries(rows[group][id_])}
                entries.update({normalized_url(entry['url']): entry for entry in value['officialEntries']})
                assign_official_entries(value, list(entries.values()))
            if value.get('id', id_) != id_ or 'ownerVerified' in value or 'youthVerified' in value:
                raise ValueError('Invalid automated candidate identity or provenance')
            value['id'] = id_
            remap(value, aliases)
            combine.check_public_row(group, value)
            if group == 'venues' and id_ not in rows[group]:
                match = next(possible_venue_matches(rows[group], value), None)
                if match:
                    raise ValueError(venue_identity_review(rows[group][match], value))
            matches = conflicts_with(rows[group], group, value) if id_ not in rows[group] else []
            if len(matches) > 1:
                raise ValueError('Ambiguous automated identity match')
            if group == 'clubs' and matches and combine.norm(value['name']) != combine.norm(rows[group][matches[0]]['name']):
                raise ValueError('A shared official URL with a different Club name requires identity review')
            if matches:
                aliases[group][id_] = id_ = matches[0]
                value['id'] = id_
            rows[group][id_] = {**rows[group].get(id_, {}), **value}
            removed.discard((group, id_))
    if any(candidate.get('group') not in combine.GROUPS for candidate in candidates):
        raise ValueError('Unknown candidate data group')
    prune_references(rows, removed)
    return as_pilot(baseline, rows)


def _conflict(operation, reason, *, field=None, automated=None):
    return dict(operation_id=operation['operation_id'], group=operation['group'], id=operation['id'],
                field=field, reason=reason, automated=deepcopy(automated))


def venue_identity_review(current, incoming):
    return (f"Possible duplicate venue requires identity review: {current['name']} "
            f"({current['id']}) and {incoming['name']} ({incoming['id']}). "
            "Existing training relationships are preserved.")


def merge_official_links(current, before, after):
    def links(entries):
        return {normalized_url(entry['url']): entry for entry in entries}

    old, manual, automated = links(before), links(after), links(current)
    changed = {url for url in old.keys() | manual.keys() if old.get(url) != manual.get(url)}
    conflicts = [entry for url, entry in automated.items()
                 if url in changed and entry not in (old.get(url), manual.get(url))]
    retained = [entry for url, entry in automated.items() if url not in changed]
    retained.extend(entry for url, entry in manual.items() if url in changed)
    return retained, conflicts


def merge(baseline, overrides):
    rows = indexed(baseline)
    automated = indexed(baseline)
    aliases = {group: {} for group in combine.GROUPS}
    conflicts = []
    hidden = set()
    active = [op for op in overrides if op['status'] == 'active']
    # Resolve alternate IDs using protected pre-edit and post-edit identities.
    for group in MANUAL_GROUPS:
        for row in rows[group].values():
            remap(row, aliases)
        for operation in (op for op in active if op['group'] == group):
            id_ = operation['id']
            for alternative in (operation.get('before'), operation.get('after')):
                if not alternative:
                    continue
                alternative = deepcopy(alternative)
                remap(alternative, aliases)
                if group == 'venues':
                    match = next(possible_venue_matches(rows[group], alternative), None)
                    if match:
                        raise ValueError(venue_identity_review(alternative, rows[group][match]))
                    continue
                candidates = conflicts_with(rows[group], group, alternative)
                if group == 'clubVenues' and operation['action'] == 'delete':
                    pair = (alternative.get('clubId'), alternative.get('venueId'))
                    candidates = [row['id'] for row in rows[group].values()
                                  if row['id'] != id_ and (row.get('clubId'), row.get('venueId')) == pair]
                for alias in candidates:
                    if alias in aliases[group]:
                        if aliases[group][alias] != id_:
                            raise ValueError('Ambiguous protected identity')
                        continue
                    aliases[group][alias] = id_
                    incoming = rows[group].pop(alias)
                    conflicts.append(_conflict(operation, 'Automated record matched a protected identity', automated=incoming))
                    if id_ not in rows[group]:
                        incoming = {**incoming, 'id': id_}
                        rows[group][id_] = incoming
                        automated[group][id_] = deepcopy(incoming)
    prune_references(rows, hidden)
    for group, entities in rows.items():
        for row in entities.values():
            remap(row, aliases)
    for operation in active:
        group, id_ = operation['group'], operation['id']
        if operation['action'] == 'delete':
            if id_ in rows[group]:
                conflicts.append(_conflict(operation, 'Automated record suppressed by manual deletion', automated=automated[group].get(id_)))
            rows[group].pop(id_, None)
            hidden.add((group, id_))
            continue
        if (group, id_) in hidden:
            hidden.remove((group, id_))
        before, after = operation['before'] or {}, operation['after']
        original = automated[group].get(id_)
        row = rows[group].get(id_)
        if row is None:
            if before:
                conflicts.append(_conflict(operation, 'Automated deletion conflicts with manual protection'))
            row = deepcopy(after)
            rows[group][id_] = row
        fields = set(operation['fields'])
        if group == 'clubs' and fields & LINK_FIELDS:
            old = effective_official_entries(before)
            manual = (after.get('officialEntries', []) if 'officialEntries' in fields
                      else with_website_edit(before, after))
            retained, link_conflicts = merge_official_links(effective_official_entries(row), old, manual)
            assign_official_entries(row, retained)
            for link in link_conflicts:
                conflicts.append(_conflict(operation, 'Automated official link conflicts with manual protection',
                                           field='officialEntries', automated=link))
            fields.difference_update(LINK_FIELDS)
        for field in sorted(fields):
            if original is not None and original.get(field) != before.get(field) and original.get(field) != after.get(field):
                conflicts.append(_conflict(operation, 'Automated value conflicts with a protected manual field',
                                           field=field, automated=original.get(field)))
            if field in after:
                row[field] = deepcopy(after[field])
            else:
                row.pop(field, None)
        row['ownerVerified'] = deepcopy(after['ownerVerified'])
        for dependency in operation.get('dependencies', []):
            target, dependency_id = dependency['group'], dependency['row']['id']
            if (target, dependency_id) not in hidden and dependency_id not in rows[target]:
                rows[target][dependency_id] = deepcopy(dependency['row'])
                conflicts.append(_conflict(operation, 'Automated deletion conflicts with a required manual dependency',
                                           automated={'group': target, 'id': dependency_id}))
    prune_references(rows, hidden)
    return as_pilot(baseline, rows), conflicts


def require_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} is required')
    return value.strip()


def check_private_contacts(value):
    if isinstance(value, dict):
        for item in value.values():
            check_private_contacts(item)
    elif isinstance(value, list):
        for item in value:
            check_private_contacts(item)
    elif isinstance(value, str):
        decoded = value
        for _ in range(3):
            if CONTACT.search(decoded):
                raise ValueError('Personal contact details cannot enter the dataset')
            next_value = unquote(decoded)
            if next_value == decoded:
                break
            decoded = next_value


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def provenance_date(request, patch):
    value = request.get('checkedAt', patch.get('checkedAt')) or date.today().isoformat()
    combine.checked_date(value)
    return value


def dependencies(pilot, row):
    tables = indexed(pilot)
    result = []
    queue = [row]
    while queue:
        current = queue.pop()
        for field, group in REFERENCE_GROUPS.items():
            target = tables[group].pop(current.get(field), None)
            if target:
                result.append({'group': group, 'row': target})
                queue.append(target)
    return result


def change(baseline, overrides, request):
    group, action = request.get('group'), request.get('action')
    if group not in MANUAL_GROUPS or action not in ('upsert', 'delete'):
        raise ValueError('Invalid manual operation')
    if action == 'delete' and group == 'associations':
        raise ValueError('Association deletion is unavailable')
    supplied_id = request.get('id')
    if supplied_id and (not isinstance(supplied_id, str) or not re.fullmatch(r'[\w.-]{1,140}', supplied_id)):
        raise ValueError('Invalid record ID')
    id_ = supplied_id or 'owner-' + uuid4().hex
    reason = require_text(request.get('reason'), 'Verification basis')
    if len(reason) > 240:
        raise ValueError('Verification basis must be 240 characters or fewer')
    pilot, _ = merge(baseline, overrides)
    table = indexed(pilot)[group]
    before = table.get(id_)
    if action == 'delete' and before is None:
        raise ValueError('Record to delete was not found')
    patch = deepcopy(request.get('value', {}))
    if not isinstance(patch, dict):
        raise ValueError('Record fields must be an object')
    if patch.pop('id', id_) != id_ or 'ownerVerified' in patch:
        raise ValueError('Record identity and verification metadata cannot be replaced')
    verified = {'type': 'owner_verified', 'checkedAt': provenance_date(request, patch)}
    after = None
    fields = []
    if action == 'upsert':
        after = {**(before or {}), **patch, 'id': id_, 'ownerVerified': verified}
        for field in ('sourceUrl', 'addressSourceUrl'):
            if field in patch and patch[field] == '':
                after.pop(field, None)
        if group in ('associations', 'clubs', 'clubVenues'):
            after['checkedAt'] = verified['checkedAt']
        if group == 'clubs':
            if LINK_FIELDS & patch.keys():
                entries = (after['officialEntries'] if 'officialEntries' in patch
                           else with_website_edit(before or {}, after))
                combine.check_official_entries(entries)
                assign_official_entries(after, entries)
            eligibility = request.get('youthVerified', patch.get('youthVerified'))
            if eligibility is not None:
                if type(eligibility) is not bool:
                    raise ValueError('Select a valid youth eligibility status')
                after['youthVerified'] = eligibility
                if eligibility is False:
                    after['eligibilityNote'] = UNKNOWN_YOUTH
                elif not after.get('eligibilityNote') or 'not yet' in after['eligibilityNote'].lower():
                    after['eligibilityNote'] = 'Youth participation verified by Owner. Confirm eligibility with the club.'
            elif before is None:
                after.update(youthVerified=False, eligibilityNote=UNKNOWN_YOUTH)
        if group == 'venues':
            after['address'] = require_text(after.get('address'), 'Physical address')
            point = patch.get('coordinates')
            if point is not None:
                if not isinstance(point, dict):
                    raise ValueError('Coordinates must be an object')
                after['coordinates'] = {
                    'source': 'Owner Verified', 'sourceType': 'owner_verified', 'attribution': 'Owner Verified',
                    'licence': 'Owner supplied', 'matchedAddress': after['address'], **point,
                    'checkedAt': verified['checkedAt'], 'ownerVerified': verified,
                }
                after['geocodingStatus'] = 'matched'
            elif 'coordinates' in patch:
                after['geocodingStatus'] = 'unmatched'
        if group == 'clubVenues' and before is None:
            after.setdefault('activityType', 'regular_team_training')
            after.setdefault('evidenceStatus', 'confirmed_regular')
        if group == 'clubVenues' and before is not None and any(
            after.get(field) != before.get(field) for field in ('clubId', 'venueId', 'activityType', 'evidenceStatus')
        ):
            after.pop('evidenceId', None)
            for field in ('sourceDate', 'sourceUrl'):
                if field not in patch:
                    after.pop(field, None)
        combine.check_public_row(group, after, allow_owner_verified=True)
        check_private_contacts(patch)
        if (not before or identity_keys(group, before) != identity_keys(group, after)) and conflicts_with(table, group, after):
            raise ValueError('Matching record already exists. Edit the existing record or review its identity.')
        fields = sorted(field for field in after.keys() | (before or {}).keys()
                        if field not in ('id', 'ownerVerified') and (before or {}).get(field) != after.get(field))
        if group == 'clubs' and set(fields) & LINK_FIELDS:
            # Legacy website is a projection of independently protected links.
            fields = sorted((set(fields) - LINK_FIELDS) | {'officialEntries'})
        if before is not None and not fields:
            raise ValueError('No record fields changed')
    operation = dict(operation_id=uuid4().hex, group=group, id=id_, action=action,
                     reason=reason, sourceType='owner_verified', checkedAt=verified['checkedAt'], changedAt=timestamp(),
                     before=before, after=after, fields=fields, originalFields=fields[:], status='active', revisions=[],
                     dependencies=dependencies(pilot, after) if after is not None else [])
    effective, _ = merge(baseline, [*overrides, operation])
    validate(effective)
    return operation


def revise(overrides, request):
    result = deepcopy(overrides)
    action = request.get('action')
    if action not in ('undo', 'release'):
        raise ValueError('Invalid override revision action')
    for op in result:
        if op['operation_id'] != request.get('id') or op['status'] != 'active':
            continue
        fields = request.get('fields')
        if fields is not None:
            if (action != 'release' or op['action'] == 'delete' or not isinstance(fields, list)
                    or not fields or any(not isinstance(field, str) or field not in op['fields'] for field in fields)):
                raise ValueError('Only currently protected fields may be released')
        changed_at = timestamp()
        if action == 'undo':
            op['status'] = 'undone'
            op['revisions'].append(dict(action=action, fields=None, changedAt=changed_at))
            return result
        released_fields = set(fields if fields is not None else op['fields'])
        if op['group'] == 'clubs' and released_fields & LINK_FIELDS:
            released_fields.update(LINK_FIELDS)
        for prior in result:
            if (prior['status'] != 'active' or prior['group'] != op['group'] or prior['id'] != op['id']):
                continue
            overlap = released_fields.intersection(prior['fields'])
            if not overlap and prior is not op:
                continue
            prior['fields'] = [field for field in prior['fields'] if field not in overlap]
            if not prior['fields']:
                prior['status'] = 'released'
            prior['revisions'].append(dict(action=action, fields=sorted(overlap) or None, changedAt=changed_at))
        return result
    raise ValueError('Active override was not found')


def validate(pilot):
    combine.validate(pilot, allow_owner_verified=True)
    clubs = {club['id']: club for club in pilot['clubs']}
    automated_training = {relation['clubId'] for relation in pilot['clubVenues']
                          if combine.active(relation) and not relation.get('ownerVerified')}
    for venue in pilot['venues']:
        if not venue.get('ownerVerified'):
            continue
        require_text(venue.get('address'), 'Physical address')
        point = venue.get('coordinates')
        if point and combine.norm(point.get('matchedAddress', '')) != combine.norm(venue['address']):
            raise ValueError('The venue address and coordinates must refer to the same physical site')
    for relation in pilot['clubVenues']:
        if (relation.get('ownerVerified') and relation['evidenceStatus'] == 'confirmed_regular'
                and relation['activityType'] != 'regular_team_training'):
            raise ValueError('Confirmed training must be ordinary team training')
        if not combine.active(relation):
            continue
        club = clubs[relation['clubId']]
        if club.get('youthVerified') is False or (relation.get('ownerVerified')
                and club.get('youthVerified') is not True and club['id'] not in automated_training):
            raise ValueError('Verify Club youth eligibility before confirming a training relationship')


def project(pilot):
    pilot = deepcopy(pilot)
    for club in pilot['clubs']:
        assign_official_entries(club, effective_official_entries(club))
    summary = pilot['summary']
    approved_dates = [row['checkedAt'][:10] for group in combine.GROUPS
                      for row in pilot[group] if row.get('checkedAt')]
    approved_dates.extend(row['ownerVerified']['checkedAt'][:10] for group in MANUAL_GROUPS
                          for row in pilot[group] if row.get('ownerVerified'))
    if approved_dates:
        summary['checkedAt'] = max(summary['checkedAt'], *approved_dates)
    accepted = [relation for relation in pilot['clubVenues'] if combine.active(relation)]
    clubs_by_venue = {}
    for relation in accepted:
        clubs_by_venue.setdefault(relation['venueId'], set()).add(relation['clubId'])
    mapped = [venue for venue in pilot['venues'] if venue.get('coordinates') and venue['id'] in clubs_by_venue]
    features = []
    for venue in mapped:
        point = venue['coordinates']
        properties = {field: point[field] for field in
                      ('source', 'sourceUrl', 'sourceType', 'precision', 'attribution', 'licence', 'licenceUrl', 'ownerVerified')
                      if field in point}
        properties.update(venueId=venue['id'], name=venue['name'], address=venue['address'],
                          clubIds=sorted(clubs_by_venue[venue['id']]))
        features.append({'type': 'Feature', 'id': venue['id'], 'properties': properties,
                         'geometry': {'type': 'Point', 'coordinates': [point['longitude'], point['latitude']]}})
    per_association = []
    for association in pilot['associations']:
        club_ids = {club['id'] for club in pilot['clubs'] if club['associationId'] == association['id']}
        per_association.append(dict(associationId=association['id'], clubCount=len(club_ids),
                                    confirmedRelationships=sum(r['clubId'] in club_ids for r in accepted),
                                    mappedVenues=sum(bool(clubs_by_venue[v['id']] & club_ids) for v in mapped)))
    summary.update(associationCount=len(pilot['associations']), clubCount=len(pilot['clubs']),
                   venueEntities=len(pilot['venues']), venueRecords=len(pilot['venues']),
                   relationshipCount=len(pilot['clubVenues']), confirmedRelationships=len(accepted),
                   historicalRelationships=sum(row['evidenceStatus'] == 'historical' for row in pilot['clubVenues']),
                   directoryEntryCount=len(pilot['directoryEntries']),
                   clubsWithConfirmedTraining=len({row['clubId'] for row in accepted}),
                   uniqueTrainingVenues=len(clubs_by_venue), mappedVenues=len(mapped),
                   mapMarkerCount=len({tuple(feature['geometry']['coordinates']) for feature in features}),
                   coordinateAttribution=' | '.join(sorted({v['coordinates']['attribution'] for v in mapped})),
                   reviewQueueItems=len(pilot['reviewItems']), perAssociation=per_association)
    if 'sourceCoverage' in summary:
        summary['sourceCoverage'] = {club['id']: summary['sourceCoverage'][club['id']] for club in pilot['clubs']
                                     if club['id'] in summary['sourceCoverage']}
    validate(pilot)
    return {'pilot.json': pilot, 'summary.json': summary, 'review.json': pilot['reviewItems'],
            'venues.geojson': {'type': 'FeatureCollection', 'features': features}}
