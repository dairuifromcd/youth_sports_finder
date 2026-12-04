"""Bounded multi-source candidate research; never a production pipeline.

Start: Ipswich official directory (all eight entries) and SWM's Algester Hawks.
Offline by default. --online explicitly enables Collector network access.
--phase discovery freezes a replayable snapshot; --phase extract never collects.
Time limits stop scheduling, not an in-flight Collector call (10/18s timeouts).
Source reads, cache hits and actual urllib opens (robots + redirects included)
are distinct costs. No browser, accounts, search API, OCR or geocoder is used.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit
import urllib.request

import discovery
from discovery import Collector, FB, Links, PRIVATE, SourceError, clean_url, source_type
from ipswich import DIRECTORY as IPSWICH_DIRECTORY, parse_directory, key as ipswich_key
from recovery_extract import Document, digest, extract, identity_names, name_key, same_name
from run_pipeline import ROOT, DIRECTORY as SWM_DIRECTORY, Page, extract_clubs, stable

VERSION = 'multi-source-recovery-experiment-3'
BASE = ROOT / 'data/v2/private/multi-source-recovery'
OUTPUT = ROOT / 'output/multi-source-recovery'
RELEVANT = re.compile(r'regist|junior|train|teams?|faq|about|contact|club|venue|basketball', re.I)
LOW_VALUE = re.compile(r'sponsors?|committee|privacy|polic(?:y|ies)|constitution|code.of.conduct|membership.terms|merch|\bshops?\b|stores?', re.I)
POST = re.compile(r'/posts/|/permalink/|/permalink\.php|/story\.php', re.I)
NOFOLLOW = re.compile(r'login|checkpoint|sharer|/share(?:/|$)|/dialog/|/plugins/|/tr/|/events/', re.I)
UNSUPPORTED_SOCIAL = {'instagram.com', 'twitter.com', 'x.com', 'youtube.com', 'youtu.be', 'tiktok.com', 'linkedin.com'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def safe_path(path):
    path = Path(path).resolve()
    if not any(path == root.resolve() or path.is_relative_to(root.resolve()) for root in (BASE, OUTPUT)):
        raise ValueError('All experiment outputs/caches/lead files must remain in recovery private/output directories')
    return path


def canonical(url):
    value = clean_url(url)
    part = urlsplit(value)
    host = part.hostname
    if host in FB:
        host = 'www.facebook.com'
    pairs = [(k, v) for k, v in parse_qsl(part.query, keep_blank_values=True)
             if not k.lower().startswith('utm_') and k.lower() not in ('fbclid', 'ref', 'refsrc', 'mibextid')]
    return urlunsplit((part.scheme, host, part.path.rstrip('/') or '/', urlencode(sorted(pairs)), ''))


def hosts_for(url):
    host = urlsplit(url).hostname
    return {host, host[4:] if host.startswith('www.') else 'www.' + host}


def channel(url):
    host = urlsplit(url).hostname or ''
    if any(host == h or host.endswith('.' + h) for h in UNSUPPORTED_SOCIAL):
        return 'unsupported_social'
    return 'facebook' if host in FB else 'website'


def kind_for(url):
    kind = source_type(url)
    if kind == 'html' and re.search(r'\.(?:png|jpe?g|webp|gif)(?:/|$)', unquote(urlsplit(url).path), re.I):
        return 'image'
    return kind


def relevance_rank(row):
    value = row['label'] + ' ' + urlsplit(row['sourceUrl']).path
    for rank, word in enumerate(('train', 'regist', 'junior', 'faq', 'team', 'about', 'contact')):
        if re.search(word, value, re.I):
            return rank
    return 7


def facebook_owner(url):
    p = urlsplit(url)
    bits = [b.lower() for b in p.path.split('/') if b]
    if bits and bits[0] == 'profile.php':
        return 'profile:' + dict(parse_qsl(p.query)).get('id', '')
    if bits and bits[0] in ('groups', 'people'):
        return '/'.join(bits[:3] if bits[0] == 'people' else bits[:2])
    return bits[0] if bits else ''


def dump(path, obj):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


@contextmanager
def count_network(cost, events, max_requests):
    """Count actual opener calls, including robots and redirect re-entry."""
    original = urllib.request.OpenerDirector.open
    original_ocr = discovery.visual_text

    def counted(opener, fullurl, *args, **kwargs):
        if cost['networkRequests'] >= max_requests:
            raise SourceError('network_request_budget')
        target = fullurl.full_url if isinstance(fullurl, urllib.request.Request) else str(fullurl)
        cost['networkRequests'] += 1
        events.append({'url': target, 'kind': 'robots' if urlsplit(target).path == '/robots.txt' else 'source_or_redirect',
                       'requestedAt': now()})
        return original(opener, fullurl, *args, **kwargs)

    urllib.request.OpenerDirector.open = counted
    # Collector's optional OCR is not visual verification, and is outside this experiment.
    discovery.visual_text = lambda path, cache: ''
    try:
        yield
    finally:
        urllib.request.OpenerDirector.open = original
        discovery.visual_text = original_ocr


def empty_cost():
    return {'sourceReadAttempts': 0, 'networkRequests': 0, 'cacheHits': 0, 'retrievedSources': 0,
            'uniquePages': 0, 'uniquePosts': 0, 'uniqueMedia': 0, 'activeSeconds': 0.0, 'retries': 0}


def read_source(collector, url, hosts, cost, events, limit, retries=0):
    for attempt in range(retries + 1):
        before = cost['networkRequests']
        cost['sourceReadAttempts'] += 1
        started = time.monotonic()
        previous_refresh = collector.refresh
        if attempt:
            collector.refresh = True
            cost['retries'] += 1
        try:
            with count_network(cost, events, limit):
                result = collector.read(url, hosts)
            cost['retrievedSources'] += 1
            if cost['networkRequests'] == before:
                cost['cacheHits'] += 1
            return result
        except SourceError as exc:
            if attempt >= retries or exc.status not in ('network_error', 'http_error', 'robots_unavailable'):
                raise
            # Collector persists failure caches. A retry must actually retry the transport.
            if collector.offline:
                raise
        finally:
            collector.refresh = previous_refresh
            cost['activeSeconds'] = round(cost['activeSeconds'] + time.monotonic() - started, 6)


def swm_fragment(raw, clubs, selected):
    doc = Document(raw)
    boundaries = []
    for club in clubs:
        short = re.sub(r'\s*\([^)]*\)', '', club['name'])
        matches = [n for n in doc.nodes if n['tag'] in ('p', 'h1', 'h2', 'h3', 'h4', 'span')
                   and same_name(re.sub(r'\s*\([^)]*\)', '', doc.text(n)), short)]
        if matches:
            boundaries.extend((n, club['id']) for n in matches)
    matching = [n for n, cid in boundaries if cid == selected['id']]
    if not matching:
        raise ValueError('Selected SWM Club has no unambiguous directory boundary')
    containers = []
    for ancestor in doc.ancestors(min(matching, key=lambda n: n['end'] - n['start'])):
        if ancestor['tag'] not in ('div', 'section', 'article', 'li'):
            continue
        owners = {cid for n, cid in boundaries if n['start'] >= ancestor['start'] and n['end'] <= ancestor['end']}
        if owners == {selected['id']} and Links(doc.fragment(ancestor)).links:
            containers.append(ancestor)
        elif len(owners) > 1:
            break
    if not containers:
        raise ValueError('No structurally isolated SWM Club container; refusing adjacent Club traversal')
    return doc.fragment(containers[-1])


def discover_directories(collector, args):
    clubs, directory_sources = [], []
    cost, events = empty_cost(), []
    for directory in (IPSWICH_DIRECTORY, SWM_DIRECTORY):
        source = read_source(collector, directory, hosts_for(directory), cost, events, 12, args.retries)
        if canonical(source['finalUrl']) != canonical(directory):
            raise ValueError('Association directory redirected away from approved start')
        directory_sources.append(source)
        if directory == IPSWICH_DIRECTORY:
            entries = parse_directory(source['text'], source['checkedAt'])
            if len(entries) != 8:
                raise ValueError('Ipswich directory count changed; experiment expects all eight entries')
            for entry in entries:
                fragments = [entry['card']['html']]
                if entry['body']:
                    fragments.append(entry['body']['html'])
                clubs.append({'id': entry['id'], 'name': entry['name'], 'associationId': entry['associationId'],
                              'directoryUrl': directory, 'fragments': fragments, 'directorySource': source,
                              'aliases': list(dict.fromkeys([entry['card']['name']] + ([entry['body']['name']] if entry['body'] and ipswich_key(entry['body']['name']) == ipswich_key(entry['card']['name']) else []))),
                              'directoryIdentityReview': entry['identityReview']})
        else:
            entries = extract_clubs(source['text'], source['checkedAt'])
            selected = [c for c in entries if same_name(re.sub(r'\s*\([^)]*\)', '', c['name']), 'Algester Hawks')]
            if len(selected) != 1:
                raise ValueError('Expected exactly one Algester Hawks directory entry')
            entry = selected[0]
            clubs.append({'id': entry['id'], 'name': entry['name'], 'associationId': entry['associationId'],
                          'directoryUrl': directory, 'fragments': [swm_fragment(source['text'], entries, entry)],
                          'directorySource': source, 'directoryIdentityReview': False})
    return clubs, directory_sources, cost, events


class Experiment:
    def __init__(self, args, collector, clubs):
        self.args, self.collector, self.clubs = args, collector, clubs
        self.ledger, self.deferred, self.sources, self.events = [], [], {}, []
        self.costs = {c['id']: {k: empty_cost() for k in ('website', 'facebook')} for c in clubs}
        self.by_key, self.queues, self.roots = {}, defaultdict(list), defaultdict(set)

    def defer(self, club, url, parent, reason, label='', depth=0):
        self.deferred.append({'clubId': club['id'], 'url': url, 'parentUrl': parent,
                              'reason': reason, 'label': label, 'depth': depth})

    def enqueue(self, club, url, parent, depth, label='', origin='verified_parent_link', parent_verified=True, assisted=None):
        try:
            url = canonical(url)
        except (ValueError, TypeError):
            self.defer(club, url, parent, 'invalid_or_non_http_url', label, depth)
            return
        key = (club['id'], url)
        if key in self.by_key:
            self.defer(club, url, parent, 'duplicate_link', label, depth)
            self.by_key[key]['discoveredVia'].append({'parentUrl': parent, 'label': label, 'origin': origin})
            return
        row = {'clubId': club['id'], 'sourceId': stable('source', url), 'sourceUrl': url, 'parentUrl': parent,
               'depth': depth, 'label': label, 'channel': channel(url), 'type': kind_for(url),
               'discoveryStatus': 'discovered', 'identityStatus': 'unverified', 'identityBasis': None,
               'accessStatus': 'not_attempted', 'retrievalStatus': 'not_attempted', 'evidenceStatus': 'not_extracted',
               'origin': origin, 'parentIdentityVerified': parent_verified,
               'discoveredVia': [{'parentUrl': parent, 'label': label, 'origin': origin}],
               'isPost': bool(POST.search(url)), 'domainRoot': urlsplit(url).scheme + '://' + urlsplit(url).netloc,
               'assistedLead': assisted}
        self.by_key[key] = row
        self.ledger.append(row)
        if row['channel'] == 'unsupported_social':
            row['accessStatus'] = 'deferred'; row['retrievalStatus'] = 'unsupported_social_channel'
            self.defer(club, url, parent, 'unsupported_social_channel', label, depth)
            return
        if PRIVATE.search(urlsplit(url).path) or NOFOLLOW.search(url):
            row['accessStatus'] = 'deferred'; row['retrievalStatus'] = 'privacy_or_login_link'
            self.defer(club, url, parent, 'privacy_or_login_link', label, depth)
            return
        self.queues[(club['id'], row['channel'])].append(row)

    def initial(self):
        for club in self.clubs:
            for fragment in club['fragments']:
                doc = Document(fragment)
                for anchor in [n for n in doc.nodes if n['tag'] == 'a' and n['attrs'].get('href')]:
                    link = {'url': anchor['attrs']['href'], 'label': doc.text(anchor)}
                    url = urljoin(club['directoryUrl'], link['url'])
                    if urlsplit(url).hostname == urlsplit(club['directoryUrl']).hostname:
                        self.defer(club, url, club['directoryUrl'], 'association_navigation_not_club_source', link['label'])
                        continue
                    self.enqueue(club, url, club['directoryUrl'], 0, link['label'])
                    try:
                        row = self.by_key.get((club['id'], canonical(url)))
                    except ValueError:
                        row = None
                    if row:
                        row['officialParentEvidence'] = {'sourceUrl': club['directoryUrl'],
                            'sourceHash': club['directorySource']['sha256'], 'checkedAt': club['directorySource']['checkedAt'],
                            'clubScope': club['name'], 'fragmentSha256': digest(fragment),
                            'linkContext': doc.fragment(anchor), 'linkContextSha256': digest(doc.fragment(anchor))}
        # Shared Association/social navigation is not a Club identity, even inside a card.
        owners = defaultdict(set)
        for row in self.ledger:
            owners[(row['channel'], facebook_owner(row['sourceUrl']) if row['channel'] == 'facebook' else row['sourceUrl'])].add(row['clubId'])
        for row in self.ledger:
            key = (row['channel'], facebook_owner(row['sourceUrl']) if row['channel'] == 'facebook' else row['sourceUrl'])
            if len(owners[key]) > 1:
                row['sharedAcrossClubs'] = True
            club = next(c for c in self.clubs if c['id'] == row['clubId'])
            compact = re.sub(r'[^a-z0-9]', '', (urlsplit(row['sourceUrl']).netloc + urlsplit(row['sourceUrl']).path).lower())
            def distinctive(c):
                return [t for t in name_key(c['name']).split() if len(t) > 3 and t not in ('school', 'state', 'valley', 'grammar', 'city', 'central')]
            own = any(t in compact for t in distinctive(club))
            wrong = [c['name'] for c in self.clubs if c['id'] != club['id'] and
                     any(t in compact for t in distinctive(c)) and not any(t in distinctive(club) for t in distinctive(c))]
            if wrong and not own:
                row['identityStatus'] = 'rejected_wrong_club'
                row['identityBasis'] = 'Pre-request URL points to another directory Club: ' + ', '.join(wrong)
            elif row.get('sharedAcrossClubs') and not own:
                row['identityStatus'] = 'review_shared_source'
                row['identityBasis'] = 'Shared Association/channel link does not identify this Club'
            elif row['channel'] in ('website', 'facebook'):
                row['identityStatus'] = 'verified'
                row['identityBasis'] = 'Unique official Association Club-scoped direct link; access is separate from identity'
                row['identityVerifiedBeforeRetrieval'] = True
            if row['identityStatus'] in ('rejected_wrong_club', 'review_shared_source'):
                row['accessStatus'] = 'deferred'; row['retrievalStatus'] = 'identity_conflict_before_request'
                self.defer(club, row['sourceUrl'], row['parentUrl'], 'identity_conflict_before_request', row['label'], row['depth'])
                queue = self.queues[(club['id'], row['channel'])]
                if row in queue:
                    queue.remove(row)
        if self.args.assisted_leads:
            leads = json.loads(safe_path(self.args.assisted_leads).read_text())
            for lead in leads:
                club = next((c for c in self.clubs if c['id'] == lead.get('clubId')), None)
                if not club:
                    raise ValueError('Assisted lead outside approved Club scope')
                if not all(k in lead for k in ('url', 'origin', 'searchQuery', 'identityStatus')):
                    raise ValueError('Assisted lead requires url/origin/searchQuery/identityStatus')
                self.enqueue(club, lead['url'], lead.get('parentUrl'), 0, lead.get('label', ''),
                             origin='assisted_search', parent_verified=False, assisted=lead)

    def verify(self, row, source, club):
        names = identity_names(source.get('text', ''))
        row['identityNames'] = names[:20]
        aliases = [club['name']] + club.get('aliases', [])
        matching = any(same_name(n, re.sub(r'\s*\([^)]*\)', '', alias)) for n in names for alias in aliases)
        wrong = [c['name'] for c in self.clubs if c['id'] != club['id'] and any(same_name(n, c['name']) for n in names)]
        if row.get('sharedAcrossClubs') and not row.get('identityVerifiedBeforeRetrieval'):
            return 'review_shared_source', 'Same channel identity linked for multiple Clubs'
        if wrong:
            return 'rejected_wrong_club', 'Retrieved identity belongs to ' + ', '.join(wrong)
        # A target Club mentioned in a child heading cannot mask a different
        # document owner, including a similarly named Club outside this sample.
        doc = Document(source.get('text', ''))
        primary = [doc.text(n) for n in doc.nodes if n['tag'] in ('title', 'h1')]
        owners = []
        for name in primary:
            owner = re.match(r'^(?:Welcome to\s+)?(.+?)\s+Basketball\s+Club(?:\s*[|–—-].*)?$', name, re.I)
            if owner:
                organisation = re.split(r'\s*[|–—]\s*', owner[1])[-1]
                organisation = re.sub(r'^(?:About|Contact(?:\s+Us)?|FAQ|Welcome to)\s+', '', organisation, flags=re.I)
                owners.append(organisation)
        def equal_owner(owner, alias):
            if same_name(owner, alias):
                return True
            return club.get('associationId') == 'association-ipswich-basketball' and name_key(ipswich_key(owner)) == name_key(ipswich_key(alias))
        if any(not any(equal_owner(owner, alias) for alias in aliases) for owner in owners):
            return 'review_content_identity_conflict', 'Retrieved document owner conflicts with directory identity: ' + ', '.join(owners)
        if not row['parentIdentityVerified']:
            return 'unverified', 'Assisted discovery lacks a verified official parent link'
        if matching:
            return 'verified', 'Exact retrieved heading/title identity and verified official parent link'
        if row.get('identityVerifiedBeforeRetrieval'):
            return 'verified', row['identityBasis']
        if row['depth'] > 0:
            parent = self.by_key.get((club['id'], row['parentUrl']))
            if parent and parent['identityStatus'] == 'verified':
                if row['channel'] == 'facebook' and facebook_owner(row['sourceUrl']) == facebook_owner(parent['sourceUrl']):
                    return 'verified', 'Verified Facebook identity; same owner boundary (publisher still checked per post)'
                if row['channel'] == 'website' and row['domainRoot'] in self.roots[(club['id'], 'website')]:
                    return 'verified', 'Same verified official website domain; relation remains source-bound'
        return 'unverified', 'No exact retrieved Club identity; URL/slug/label alone insufficient'

    def follow(self, row, source, club):
        if source['type'] not in ('html', 'facebook'):
            return
        page = Links(source['text'])
        for link in page.links + page.images:
            target = urljoin(source['finalUrl'], link['url'])
            kind = kind_for(target)
            label = link['label']
            depth = row['depth'] + 1
            if LOW_VALUE.search(urlsplit(target).path + ' ' + label):
                self.defer(club, target, row['sourceUrl'], 'low_value_or_policy_page', label, depth); continue
            if row['identityStatus'] != 'verified':
                self.defer(club, target, row['sourceUrl'], 'parent_identity_unverified', label, depth); continue
            if depth > self.args.max_depth:
                self.defer(club, target, row['sourceUrl'], 'depth_limit', label, depth); continue
            if not (RELEVANT.search(urlsplit(target).path + ' ' + label) or channel(target) == 'facebook' or kind in ('image', 'pdf')):
                self.defer(club, target, row['sourceUrl'], 'irrelevant_link', label, depth); continue
            if channel(target) == 'website' and urlsplit(target).hostname != urlsplit(source['finalUrl']).hostname:
                # Explicit registration/media/official website links can extend a verified domain.
                if not re.search(r'regist|website|official|club', label + ' ' + urlsplit(target).path, re.I) and kind not in ('image', 'pdf'):
                    self.defer(club, target, row['sourceUrl'], 'unverified_external_domain', label, depth); continue
            if channel(target) == 'facebook' and row['channel'] == 'facebook' and facebook_owner(target) != facebook_owner(row['sourceUrl']):
                self.defer(club, target, row['sourceUrl'], 'different_facebook_owner', label, depth); continue
            self.enqueue(club, target, row['sourceUrl'], depth, label)

    def process(self, row, club):
        cost = self.costs[club['id']][row['channel']]
        # Each channel reserves half of per-Club transport/time budget. A failed FB read
        # cannot consume the website allocation or suppress the website round.
        request_limit = self.args.max_club_requests // 2
        max_time = self.args.max_seconds / 2
        media = row['type'] in ('image', 'pdf')
        reason = ('channel_time_limit' if cost['activeSeconds'] >= max_time else
                  'channel_request_limit' if cost['networkRequests'] >= request_limit else
                  'media_limit' if media and cost['uniqueMedia'] >= self.args.max_media else
                  'post_limit' if row['isPost'] and cost['uniquePosts'] >= self.args.max_posts else
                  'page_limit' if not media and not row['isPost'] and cost['uniquePages'] >= self.args.max_pages else None)
        if reason:
            row['accessStatus'] = 'deferred'; row['retrievalStatus'] = reason
            self.defer(club, row['sourceUrl'], row['parentUrl'], reason, row['label'], row['depth'])
            return
        counter = 'uniqueMedia' if media else 'uniquePosts' if row['isPost'] else 'uniquePages'
        cost[counter] += 1
        row['retrievalStatus'] = 'attempted'
        try:
            source = read_source(self.collector, row['sourceUrl'], hosts_for(row['sourceUrl']), cost,
                                 self.events, request_limit, self.args.retries)
            row.update({'accessStatus': source['status'], 'retrievalStatus': 'retrieved', 'type': source['type'],
                        'checkedAt': source['checkedAt'], 'sourceHash': source.get('sha256'), 'finalUrl': source['finalUrl']})
            row['identityStatus'], row['identityBasis'] = self.verify(row, source, club)
            if row['identityStatus'] == 'verified':
                self.roots[(club['id'], row['channel'])].add(row['domainRoot'])
            self.sources[club['id'] + '|' + row['sourceId']] = source
            self.follow(row, source, club)
        except SourceError as exc:
            row['accessStatus'] = exc.status; row['retrievalStatus'] = 'failed'
            row['error'] = str(exc)

    def run(self):
        self.initial()
        # Root identity rounds precede any depth expansion; same allocation for every Club.
        for roots_only in (True, False):
            while True:
                progressed = False
                for club in self.clubs:
                    for kind in ('website', 'facebook'):
                        queue = self.queues[(club['id'], kind)]
                        candidates = [r for r in queue if not roots_only or r['depth'] == 0]
                        if not candidates:
                            continue
                        candidates.sort(key=lambda r: (r['depth'], relevance_rank(r),
                                                       r['type'] in ('image', 'pdf'), r['sourceUrl']))
                        row = candidates[0]; queue.remove(row)
                        self.process(row, club)
                        progressed = True
                if not progressed:
                    break

    def snapshot(self):
        clubs = [{k: v for k, v in c.items() if k not in ('fragments', 'directorySource')} for c in self.clubs]
        # Directory evidence is scoped to the actual card/body and bound to full source hash.
        fragments = []
        for club in self.clubs:
            source = club['directorySource']
            for fragment in club['fragments']:
                fragments.append({'clubId': club['id'], 'source': {**source, 'text': fragment,
                    'offsetBase': source['text'].find(fragment), 'scope': 'association_club_fragment'},
                    'ledger': {'clubId': club['id'], 'sourceId': stable('source', club['directoryUrl']),
                    'sourceUrl': club['directoryUrl'], 'type': 'html', 'identityStatus': 'verified',
                    'identityBasis': 'Official Association card/body, not unrelated page navigation'}})
        return {'version': VERSION, 'clubs': clubs, 'sourceLedger': self.ledger, 'sources': self.sources,
                'directoryFragments': fragments, 'deferredLinks': self.deferred,
                'costs': self.costs, 'networkEvents': self.events}


def extraction(snapshot, evaluation):
    clubs = snapshot['clubs']; candidates = []
    for fragment in snapshot['directoryFragments']:
        club = next(c for c in clubs if c['id'] == fragment['clubId'])
        candidates.extend(extract(fragment['source'], fragment['ledger'], club, clubs, evaluation))
    for row in snapshot['sourceLedger']:
        source = snapshot['sources'].get(row['clubId'] + '|' + row['sourceId'])
        if not source:
            continue
        club = next(c for c in clubs if c['id'] == row['clubId'])
        found = extract(source, row, club, clubs, evaluation)
        candidates.extend(found)
        row['evidenceStatus'] = 'candidates_extracted' if found else 'no_candidate_extracted'
        row['candidateCount'] = len(found)
    unique = {c['id']: c for c in candidates}
    return list(unique.values())


def summary(snapshot, candidates):
    rows = snapshot['sourceLedger']
    result = []
    for club in snapshot['clubs']:
        selected = [r for r in rows if r['clubId'] == club['id']]
        result.append({'clubId': club['id'], 'name': club['name'], 'channels': {
            kind: {'status': 'attempted' if any(r['channel'] == kind and r['retrievalStatus'] in ('retrieved', 'failed') for r in selected)
                   else 'not_discovered' if not any(r['channel'] == kind for r in selected) else 'deferred',
                   'discovered': sum(r['channel'] == kind for r in selected),
                   'verifiedIdentities': sum(r['channel'] == kind and r['identityStatus'] == 'verified' for r in selected),
                   'domainRoots': sorted({r['domainRoot'] for r in selected if r['channel'] == kind}),
                   **snapshot['costs'][club['id']][kind]} for kind in ('website', 'facebook')},
            'candidates': sum(c['clubId'] == club['id'] for c in candidates),
            'eligibleRegularCandidates': sum(c['clubId'] == club['id'] and c['eligibleRegularCandidate'] for c in candidates)})
    return {'version': VERSION, 'status': 'candidate_research_only', 'clubCount': len(result), 'clubs': result,
            'candidateCount': len(candidates), 'discoveredSourceCount': len(rows),
            'deferredLinkCount': len(snapshot['deferredLinks']), 'noProductionChanges': True,
            'limits': ['All findings review-only; no coordinates, production acceptance or publishing.',
                       'Time is an active scheduling cap; an in-flight call may overrun by transport timeout.',
                       'No browser/JavaScript execution or OCR; Facebook inaccessible content remains unresolved.',
                       'Post date is not activity period; unknown date does not invalidate ordinary official training.',
                       'Unique page/post/media counts include attempted inaccessible targets, not only retrieved pages.']}


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--run-id', required=True)
    p.add_argument('--output', type=Path)
    p.add_argument('--cache', type=Path)
    p.add_argument('--phase', choices=('all', 'discovery', 'extract'), default='all')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--online', action='store_true', help='Explicitly allow controlled collection via existing Collector')
    mode.add_argument('--offline', action='store_true', help='Cache replay (the default)')
    p.add_argument('--refresh', action='store_true')
    p.add_argument('--assisted-leads', type=Path)
    p.add_argument('--max-club-requests', type=int, default=16)
    p.add_argument('--max-pages', type=int, default=10, help='Per Club/channel unique page attempts')
    p.add_argument('--max-posts', type=int, default=4, help='Per Club/channel unique post attempts')
    p.add_argument('--max-media', type=int, default=0, help='Per Club/channel image/PDF attempts; never visually verified')
    p.add_argument('--max-depth', type=int, default=2)
    p.add_argument('--max-seconds', type=float, default=45)
    p.add_argument('--retries', type=int, choices=range(3), default=0)
    p.add_argument('--evaluation-date', type=date.fromisoformat, default=date.today())
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    code_hashes = {n: digest(Path(__file__).with_name(n).read_text()) for n in ('recovery.py', 'recovery_extract.py')}
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,90}', args.run_id):
        raise ValueError('Invalid run-id')
    if min(args.max_pages, args.max_posts, args.max_media, args.max_depth) < 0 or args.max_club_requests < 2 or args.max_seconds <= 0:
        raise ValueError('Invalid limits')
    output = safe_path(args.output or BASE / args.run_id)
    output.mkdir(parents=True, exist_ok=True)
    if args.phase != 'extract' and (output / 'discovery.json').exists():
        raise ValueError('Use a new run-id/output; existing discovery snapshots are not overwritten')
    if args.phase == 'extract':
        snapshot = json.loads((output / 'discovery.json').read_text())
    else:
        cache = safe_path(args.cache or output / 'cache')
        collector = Collector(cache, offline=not args.online, refresh=args.refresh)
        clubs, dirs, bootstrap_cost, bootstrap_events = discover_directories(collector, args)
        experiment = Experiment(args, collector, clubs)
        experiment.run()
        snapshot = experiment.snapshot()
        snapshot['bootstrap'] = {'costs': bootstrap_cost, 'networkEvents': bootstrap_events,
                                 'sources': [{k: s.get(k) for k in ('url', 'finalUrl', 'sha256', 'checkedAt')} for s in dirs]}
        snapshot['run'] = {'runId': args.run_id, 'createdAt': now(), 'mode': 'online' if args.online else 'offline',
                           'assisted': bool(args.assisted_leads), 'evaluationDate': args.evaluation_date.isoformat(),
                           'limits': {k: getattr(args, k) for k in ('max_club_requests', 'max_pages', 'max_posts', 'max_media', 'max_depth', 'max_seconds', 'retries')},
                           'codeHashes': code_hashes}
        dump(output / 'discovery.json', snapshot)
    candidates = [] if args.phase == 'discovery' else extraction(snapshot, args.evaluation_date)
    if args.phase != 'discovery':
        dump(output / 'candidates.json', candidates)
        dump(output / 'extraction.json', {'version': VERSION, 'evaluationDate': args.evaluation_date.isoformat(),
             'discoverySnapshotSha256': digest((output / 'discovery.json').read_text()), 'candidates': candidates})
    dump(output / 'source-ledger.json', snapshot['sourceLedger'])
    dump(output / 'deferred-links.json', snapshot['deferredLinks'])
    result = summary(snapshot, candidates)
    result['bootstrap'] = snapshot.get('bootstrap')
    result['extractionStatus'] = 'not_run' if args.phase == 'discovery' else 'complete_review_only'
    dump(output / 'summary.json', result)
    print(json.dumps({'output': str(output.relative_to(ROOT)), 'clubCount': result['clubCount'],
                      'discoveredSourceCount': result['discoveredSourceCount'], 'candidateCount': len(candidates),
                      'networkRequests': sum(c[k]['networkRequests'] for c in snapshot['costs'].values() for k in c) + snapshot.get('bootstrap', {}).get('costs', {}).get('networkRequests', 0),
                      'status': result['status']}))
    return result


if __name__ == '__main__':
    main()
