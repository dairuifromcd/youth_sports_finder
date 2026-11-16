"""Bounded Ipswich directory adapter using shared transport, geocoding and exports."""
import hashlib
import json
import re
from pathlib import Path
from datetime import date
from urllib.parse import urljoin, urlsplit

from discovery import Collector, Links, SourceError, regular_training_status
from geocoding import resolve
from run_pipeline import ROOT, Page, stable, normalize, Geocoder, public_projection, private_output_path
from combine import validate, encoded

DIRECTORY = 'https://ipswichbasketball.com.au/our-clubs'
BQ = 'https://www.queensland.basketball/about/bq-associations'
ASSOCIATION = 'association-ipswich-basketball'
FACTS = ROOT / 'data/v2/evidence/ipswich-geocoding-verifications.json'
DEEP = ('brothers', 'springfield brumbies', 'swifts comets')


def clean(fragment):
    # Semantic navigation/auxiliary content cannot establish or negate a fact.
    fragment = re.sub(r'<(nav|footer|aside|script|style)\b[^>]*>.*?</\1\s*>', '', fragment, flags=re.S | re.I)
    # GoDaddy renders hidden sizing labels which belong to other cards.
    fragment = re.sub(r'<div\b[^>]*aria-hidden="true"[^>]*>.*?</div>', '', fragment, flags=re.S | re.I)
    return Page(fragment).text


def key(name):
    return normalize(re.sub(r'\b(basketball|club|thunder)\b', '', name, flags=re.I))


def parse_directory(html, checked):
    widgets = re.split(r'<div\b(?=[^>]*class="widget )', html)
    bodies, cards = [], []
    for widget in widgets:
        heading = re.search(r'<h2\b[^>]*data-ux="SectionHeading"[^>]*>(.*?)</h2>', widget, re.S)
        if heading:
            bodies.append({'name': clean(heading[1]), 'html': widget, 'text': clean(widget)})
        for card in re.split(r'<div\b[^>]*data-ux="ContentCard"[^>]*>', widget)[1:]:
            heading = re.search(r'<h4\b[^>]*data-ux="ContentCardHeading"[^>]*>(.*?)</h4>', card, re.S)
            description = re.search(r'<div\b[^>]*data-ux="ContentCardText"[^>]*>(.*?)</div>', card, re.S)
            if heading and description:
                cards.append({'name': clean(heading[1]), 'description': clean(description[1]), 'html': card})
    if not cards or len({key(c['name']) for c in cards}) != len(cards):
        raise ValueError('Missing/duplicate directory identity; previous output retained')
    entries = []
    for card in cards:
        matches = [b for b in bodies if key(b['name']) == key(card['name'])]
        # Easts is explicitly identified inside the Tigers section; no legal alias claim.
        if not matches:
            matches = [b for b in bodies if re.search(r'COME PLAY BALL with\s+' + re.escape(card['name']) + r'\s+Club', b['text'], re.I)]
        body = matches[0] if len(matches) == 1 else None
        text = body['text'] if body else ''
        junior = bool(re.search(r'junior|boys and girls aged|5 years of age|7-18', text, re.I))
        school = 'STUDENTS ONLY' in card['description']
        name = body['name'] if body and key(body['name']) == key(card['name']) else card['name'].title()
        entry = {'id': stable('club', ASSOCIATION + '|' + key(card['name'])), 'name': name,
                 'associationId': ASSOCIATION, 'website': DIRECTORY, 'sourceUrl': DIRECTORY, 'checkedAt': checked,
                 'entityType': 'club' if junior else 'ambiguous_eligibility',
                 'status': 'investigated' if any(k in key(name) for k in DEEP) else 'not_investigated',
                 'eligibilityNote': 'Ipswich Grammar School students only; junior IBA participation.' if school and junior else
                    'Official directory explicitly supports junior participation; enquire with the Club.' if junior else
                    'Association-listed Club; junior eligibility is unresolved in the approved directory source.',
                 'body': body, 'card': card, 'identityReview': not body or key(body['name']) != key(card['name']) or any(
                     l['url'].startswith('/our-clubs#') and ('id="'+l['url'].split('#')[-1]+'"') not in body['html']
                     for l in Links(card['html']).links)}
        # Contacts only from explicit labelled identity links; never image hrefs.
        if body:
            named = [urljoin(DIRECTORY,l['url']) for l in Links(body['html']).links if l['label'].strip() and l['url'].startswith('https://') and
                     ('website' == l['label'].strip().lower() or key(name).replace(' ','') in normalize(l['label']).replace(' ',''))]
            if named: entry['website'] = named[0]
        entries.append(entry)
    if any(not any(key(b['name']) == key(e['name']) or b is e['body'] for e in entries) for b in bodies):
        raise ValueError('Unaccounted body identity; review directory structure')
    return entries


def training_facts(entry, evaluation):
    description = entry['card']['description']
    match = re.fullmatch(r'TRAINING VENUE:\s*(.+)', description, re.I)
    if not match:
        return []
    # An explicit venue field in an ordinary affiliated Club directory establishes
    # regular Club training. Contradictory/historical wording still fails closed.
    context = description + ' ' + (entry['body']['text'] if entry['body'] else '')
    status = regular_training_status(context, date.fromisoformat(evaluation))
    if status != 'historical' and not re.search(r'camp|holiday program|representative|skills program|one.off|competition.only|games.only', context, re.I):
        status = 'confirmed_regular'  # explicit TRAINING VENUE field in ordinary Club directory
    names = [n.strip().title() for n in match[1].split('&')]
    return [{'venueName': n, 'evidenceStatus': status if entry['entityType'] == 'club' or status == 'historical' else 'candidate'} for n in names]


class Fetch:
    def __init__(self, args, records):
        self.collector = Collector(args.cache, args.offline, args.refresh)
        self.hosts = {'ipswichbasketball.com.au', 'www.queensland.basketball'} | {urlsplit(r[k]).hostname for r in records for k in ('addressUrl','coordinateUrl')}
        self.manifest = []
    def read(self, url):
        source = self.collector.read(url, self.hosts)
        self.manifest.append({k: source[k] for k in ('url','finalUrl','sha256','checkedAt','type')})
        return source
    def get(self, url):
        s = self.read(url)
        return {'url': s['url'], 'html': s['text'], 'sha256': s['sha256'], 'checkedAt': s['checkedAt']}


def run(args):
    if args.output.resolve().is_relative_to((ROOT/'public').resolve()):
        raise ValueError('Ipswich acquisition requires an isolated non-public --output')
    records = json.loads((args.geocoding_verifications or FACTS).read_text())['venues']
    fetch = Fetch(args, records)
    directory, bq = fetch.read(DIRECTORY), fetch.read(BQ)
    if directory['finalUrl'] != DIRECTORY or not any('ipswichbasketball.com.au' in l['url'] for l in Links(bq['text']).links):
        raise ValueError('Association source identity changed')
    entries = parse_directory(directory['text'], directory['checkedAt'])
    clubs, venues, relations, evidence, reviews = [], {}, [], [], []
    def review(entry, reason, status='unresolved', vid=None):
        reviews.append({'id': stable('review',entry['id']+'|'+reason+'|'+str(vid)), 'clubId': entry['id'], 'venueId': vid,
                        'sourceUrl': DIRECTORY, 'checkedAt': directory['checkedAt'], 'status': status, 'reason': reason})
    for entry in entries:
        clubs.append({k:v for k,v in entry.items() if k not in ('body','card','identityReview')})
        for kind in ('affiliation','junior_eligibility'):
            evidence.append({'id': stable('evidence',entry['id']+'|'+kind), 'kind':kind, 'clubId':entry['id'],
                'sourceUrl': DIRECTORY, 'checkedAt':directory['checkedAt'], 'status':'confirmed' if kind=='affiliation' or entry['entityType']=='club' else 'unresolved'})
        if entry['identityReview']: review(entry,'Directory headline/body identity mismatch retained for review')
        if entry['entityType'] != 'club': review(entry,'Junior eligibility unresolved in approved directory')
        if entry['status']=='not_investigated': review(entry,'Not investigated beyond explicit directory fields','not_investigated')
        for fact in training_facts(entry, args.evaluation_date):
            raw = fact['venueName']
            matches = [r for r in records if normalize(raw) in {normalize(a) for a in r['acceptedRawAddresses']}]
            record = matches[0] if len(matches)==1 else None
            name = record['venueName'] if record else raw
            vid = record['venueId'] if record else stable('venue',ASSOCIATION+'|unresolved|'+normalize(raw))
            venues.setdefault(vid,{'id':vid,'name':name,'address':'','suburb':'','coordinates':None,'geocodingStatus':'address_unresolved'})
            rid = stable('club-venue',entry['id']+'|'+vid+'|regular_team_training')
            eid = stable('evidence',rid+'|'+DIRECTORY)
            relations.append({'id':rid,'clubId':entry['id'],'venueId':vid,'activityType':'regular_team_training','sourceUrl':DIRECTORY,
                'sourceDate':None,'checkedAt':directory['checkedAt'],'evidenceStatus':fact['evidenceStatus'],'evidenceId':eid})
            evidence.append({'id':eid,'kind':'training','clubId':entry['id'],'venueId':vid,'sourceUrl':DIRECTORY,'checkedAt':directory['checkedAt'],'status':fact['evidenceStatus']})
            if fact['evidenceStatus']!='confirmed_regular':
                review(entry, 'Historical training information' if fact['evidenceStatus']=='historical' else
                       'Training venue candidate; junior eligibility unresolved' if entry['entityType']!='club' else
                       'Training activity requires review', fact['evidenceStatus'], vid)
    geocoder = Geocoder(args.gnaf_csv,args.gnaf_index)
    for venue in venues.values():
        accepted = [r for r in relations if r['venueId']==venue['id'] and r['evidenceStatus']=='confirmed_regular']
        if not accepted: continue
        try:
            record = next((r for r in records if r['venueId']==venue['id']),None)
            resolution = resolve(venue,[record['acceptedRawAddresses'][0] if record else venue['name']],fetch,geocoder,records)
            evidence.append({'id':stable('evidence',venue['id']+'|address'),'kind':'address_resolution','venueId':venue['id'],**resolution})
        except (ValueError, SourceError) as exc:
            venue['geocodingNote']=str(exc)
        if not venue['coordinates']:
            for relation in accepted: review(next(e for e in entries if e['id']==relation['clubId']),'Coordinates unresolved: '+venue.get('geocodingNote','Source unavailable'),vid=venue['id'])
    summary={'checkedAt':max(m['checkedAt'] for m in fetch.manifest),'pipelineVersion':'ipswich-scalability-1', 'evaluationDate':args.evaluation_date,
        'associationCount':1,'clubCount':len(clubs),'directoryEntryCount':len(entries),'clubsAttempted':sum(e['status']=='investigated' for e in entries),
        'clubsWithConfirmedTraining':len({r['clubId'] for r in relations if r['evidenceStatus']=='confirmed_regular'}),
        'confirmedRelationships':sum(r['evidenceStatus']=='confirmed_regular' for r in relations),'candidateRelationships':sum(r['evidenceStatus']=='candidate' for r in relations),
        'uniqueTrainingVenues':len({r['venueId'] for r in relations if r['evidenceStatus']=='confirmed_regular'}),'mappedVenues':sum(bool(v['coordinates']) for v in venues.values()),
        'historicalRelationships':sum(r['evidenceStatus']=='historical' for r in relations),'reviewQueueItems':len(reviews),'gnafStatus':'Not Verified — no usable real G-NAF match',
        'inputVersion':hashlib.sha256(encoded(fetch.manifest)).hexdigest(),'inputManifest':fetch.manifest,
        'limitations':['Undated official Club training fields do not independently confirm the current season.','Campus points do not identify hall entrances.','Three Clubs have unresolved junior eligibility; their venue fields remain candidates.']}
    pilot={'associations':[{'id':ASSOCIATION,'name':'Ipswich Basketball Association','sourceUrl':DIRECTORY,'checkedAt':directory['checkedAt']}],
        'clubs':clubs,'venues':list(venues.values()),'clubVenues':relations,'evidence':evidence,'reviewItems':reviews,'summary':summary}
    private=private_output_path(args.output);private.parent.mkdir(parents=True,exist_ok=True);private.write_bytes(encoded(pilot))
    public=public_projection(pilot)
    public['directoryEntries']=[{k:e[k] for k in ('id','name','associationId','website','sourceUrl','checkedAt','entityType','status','eligibilityNote')} for e in entries]
    for e,c in zip(entries,public['clubs']):c['trainingInvestigationStatus']=e['status'] if e['entityType']=='club' else 'unresolved'
    validate(public)
    features=[{'type':'Feature','id':v['id'],'geometry':{'type':'Point','coordinates':[v['coordinates']['longitude'],v['coordinates']['latitude']]},
        'properties':{'venueId':v['id'],'name':v['name'],'address':v['address'],'clubIds':[r['clubId'] for r in relations if r['venueId']==v['id'] and r['evidenceStatus']=='confirmed_regular'],**v['coordinates']}} for v in public['venues'] if v['coordinates']]
    args.output.mkdir(parents=True,exist_ok=True)
    for name,obj in [('pilot.json',public),('summary.json',public['summary']),('review.json',public['reviewItems']),('venues.geojson',{'type':'FeatureCollection','features':features})]:
        temporary=args.output/(name+'.tmp');temporary.write_bytes(encoded(obj));temporary.replace(args.output/name)
    return public['summary']
