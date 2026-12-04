"""Source-bound, review-only extraction for the recovery experiment.

No output from this module is a production relation or a coordinate decision.
Publication dates, activity periods, and retrieval/check dates stay separate.
"""
import hashlib
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlsplit

from discovery import period_status, regular_training_status
from run_pipeline import Page, stable


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def name_key(value):
    words = re.findall(r"[a-z0-9]+", value.lower())
    return ' '.join(w for w in words if w not in {
        'basketball', 'club', 'facebook', 'official', 'home', 'page', 'inc', 'incorporated'})


def same_name(candidate, club):
    # Substring/slug similarity is deliberately insufficient (North Falcons != Falcons).
    return bool(name_key(club)) and name_key(candidate) == name_key(club)


class Document(HTMLParser):
    """Small DOM retaining byte-for-byte HTML slices; no renderer or JS execution."""
    VOID = {'br', 'hr', 'img', 'meta', 'link', 'input', 'source', 'area', 'wbr', 'embed'}

    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.raw = raw
        self.offsets = [0]
        for match in re.finditer('\n', raw):
            self.offsets.append(match.end())
        self.root = {'tag': 'document', 'attrs': {}, 'start': 0, 'end': len(raw), 'children': [], 'parent': None}
        self.stack = [self.root]
        self.nodes = []
        self.feed(raw)
        for node in self.stack[1:]:
            node['end'] = len(raw)

    def position_offset(self):
        line, column = self.getpos()
        return self.offsets[line - 1] + column

    def handle_starttag(self, tag, attrs):
        node = {'tag': tag, 'attrs': dict(attrs), 'start': self.position_offset(),
                'end': self.position_offset() + len(self.get_starttag_text()), 'children': [], 'parent': self.stack[-1]}
        self.stack[-1]['children'].append(node)
        self.nodes.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack[-1]['tag'] == tag and tag not in self.VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]['tag'] == tag:
                end = self.raw.find('>', self.position_offset()) + 1
                for node in self.stack[index:]:
                    node['end'] = end or len(self.raw)
                self.stack = self.stack[:index]
                break

    def fragment(self, node):
        return self.raw[node['start']:node['end']]

    def text(self, node):
        raw = self.fragment(node)
        raw = re.sub(r'<(nav|footer|aside|script|style)\b[^>]*>.*?</\1\s*>', '', raw, flags=re.S | re.I)
        return Page(raw).text

    def ancestors(self, node):
        while node:
            yield node
            node = node['parent']

    def context_flags(self, node):
        values = ' '.join(str(v) for n in self.ancestors(node) for k, v in n['attrs'].items()
                          if k in ('class', 'id', 'aria-label', 'role') and v)
        return bool(re.search(r'comment|reply|visitor.?post|review', values, re.I))

    def headings(self, node):
        """Carry the nearest enclosing section heading, not a distant page claim."""
        for scope in self.ancestors(node):
            parent = scope['parent']
            if not parent:
                break
            preceding = [n for n in parent['children'] if n['tag'] in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6')
                         and n['end'] <= scope['start']]
            if preceding:
                heading = preceding[-1]
                return [{'text': self.text(heading), 'rawContext': self.fragment(heading),
                         'rawContextSha256': digest(self.fragment(heading)),
                         'sourceOffset': [heading['start'], heading['end']]}]
        return []


def identity_names(raw):
    doc = Document(raw)
    names = [doc.text(n) for n in doc.nodes if n['tag'] in ('title', 'h1', 'h2')]
    names += [n['attrs'].get('content', '') for n in doc.nodes
              if n['tag'] == 'meta' and n['attrs'].get('property') in ('og:title', 'twitter:title')]
    # Facebook's title suffix is metadata, not part of an organisation name.
    return [re.sub(r'\s*[|–—]\s*(?:Facebook|Home)\s*$', '', n, flags=re.I).strip() for n in names]


VENUES = re.compile(
    r"\b([A-Z][A-Za-z’'.-]*(?:[ \t]+(?:[A-Z][A-Za-z’'.-]*|of|the|and)){0,6}?"
    r"[ \t]+(?:State High School|State School|School Gymnasium|Community College|Sports Complex|"
    r"Sports Centre|Recreation Centre|High School|College|School|Stadium|Arena|Gymnasium|Hall|Centre|Center|Courts?))\b")
JUNIOR = re.compile(r'\bjunior(?:s)?\b|\bunder[ -]?(?:[6-9]|1[0-9])\b|\bU(?:[6-9]|1[0-9])\b|\bchildren\b', re.I)
TRAINING = re.compile(r'\btrain(?:s|ing)?\b', re.I)


def venue_names(text):
    text = re.sub(r'[^\S\n]+', ' ', text)
    names = [m.group(1) for m in VENUES.finditer(text)]
    # Explicit directory field: preserve the literal name instead of guessing a facility suffix.
    field = re.search(r'\btraining\s+venue(?:s)?\s*:\s*([^\n.;]+)', text, re.I)
    if field:
        names.extend(x.strip() for x in re.split(r'\s*&\s*|\s+and\s+', field.group(1)) if x.strip())
    # Floor/court descriptors are subfacilities, not independent venue identities.
    names = [n for n in names if not re.fullmatch(r'(?:Top|Bottom|Junior|Senior|Main|Upper|Lower|Indoor|Outdoor)\s+(?:Courts?|Hall|Gymnasium)', n, re.I)]
    return list(dict.fromkeys(names))


def classify(text, identity, *, today=None, comment=False, media=False,
             publisher=True, other_club=False):
    today = today or date.today()
    reasons = []
    if identity != 'verified': reasons.append('identity_unverified')
    if comment: reasons.append('third_party_comment')
    if media: reasons.append('media_unreviewed')
    if not publisher: reasons.append('publisher_unverified')
    if other_club: reasons.append('wrong_or_multiple_club_relation')
    if re.search(r'\bnever\b.{0,60}\btrain|\btrain(?:ing)?\b.{0,55}\bnot\s+(?:held|at|located|conducted)|\bdo\s+not\s+train|\bno\s+regular\s+training', text, re.I):
        reasons.append('negated_training_relationship')
    advisory = regular_training_status(text, today)
    historical = (advisory == 'historical' or bool(re.search(r'\barchiv(?:e|ed)\b|\bused to train\b', text, re.I)))
    if historical:
        reasons.append('historical_or_discontinued')
    if re.search(r'\b(?:season|semester)\s*\d+\s*,?\s*20\d{2}\b', text, re.I):
        reasons.append('explicit_activity_period_requires_review')
    if re.search(r'cancel(?:led|ed|lation)?|postpon|no\s+training|(?:training|venue).{0,35}(?:chang|relocat)|tonight|today|this\s+(?:week|weekend)|one[ -]off|instead of', text, re.I):
        reasons.append('one_off_change_or_cancellation')
    if re.search(r'\bcamp\b|holiday\s+(?:camp|program)|skills\s+(?:program|clinic)|representative\s+training', text, re.I):
        reasons.append('non_regular_activity')
    if re.search(r'competition|\bgames?\b|\bmatches\b|tournament', text, re.I):
        reasons.append('competition_context_requires_review')
    regular = bool(TRAINING.search(text) and (advisory == 'confirmed_regular' or
                   re.search(r'\btraining\s+venues?\s*:|\b(?:our|club|junior|all)\s+teams?.{0,35}\btrain', text, re.I)))
    if not regular: reasons.append('regular_relationship_unresolved')
    if not venue_names(text): reasons.append('venue_not_extracted')
    return {'eligibleRegularCandidate': not reasons, 'reasons': reasons,
            'classification': 'historical' if historical else 'regular_candidate' if not reasons else 'review_required',
            'existingClassifierAdvisory': advisory}


def _post_metadata(doc, node, club):
    article = next((n for n in doc.ancestors(node) if n['tag'] == 'article' or n['attrs'].get('role') == 'article'), None)
    scope = article or node
    descendants = [n for n in doc.nodes if n['start'] >= scope['start'] and n['end'] <= scope['end']]
    authors = [doc.text(n) for n in descendants if n['attrs'].get('itemprop') == 'author' or
               n['attrs'].get('rel') == 'author' or n['attrs'].get('data-role') == 'author']
    times = [n['attrs'].get('datetime') for n in descendants if n['tag'] == 'time' and n['attrs'].get('datetime')]
    return {'publisherVerified': bool(authors) and all(same_name(a, club['name']) for a in authors),
            'postPublishedDate': times[0] if len(set(times)) == 1 else None,
            'postDateStatus': 'known' if len(set(times)) == 1 else 'unknown',
            'publisherNames': authors}


def extract(source, ledger, club, other_clubs=(), today=None):
    """Only bounded source text is evidence; all candidates require later review."""
    today = today or date.today()
    raw = source.get('text', '')
    kind = source.get('type', ledger.get('type', 'html'))
    doc = Document(raw)
    blocks = []
    if kind in ('image', 'pdf') or '<' not in raw:
        blocks = [doc.root]
    else:
        for node in doc.nodes:
            if node['tag'] not in ('p', 'li', 'div', 'article', 'section', 'td'):
                continue
            text = doc.text(node)
            if len(text) <= 1600 and (JUNIOR.search(text) or (TRAINING.search(text) and venue_names(text))):
                blocks.append(node)
        # Prefer the smallest source-bound paragraph containing the claim.
        blocks = [n for n in blocks if not any(c is not n and c['start'] >= n['start'] and c['end'] <= n['end']
                  and (TRAINING.search(doc.text(c)) and venue_names(doc.text(c))) for c in blocks)]
    result, seen = [], set()
    for node in blocks:
        text = doc.text(node) if kind not in ('image', 'pdf') else raw
        if not (JUNIOR.search(text) or TRAINING.search(text)) or len(text) > 1800:
            continue
        comment = doc.context_flags(node)
        headings = doc.headings(node)
        context = '\n'.join(h['text'] for h in headings) + '\n' + text
        context_hash = digest(text)
        evidence_hash = digest(context)
        if evidence_hash in seen:
            continue
        seen.add(evidence_hash)
        post = _post_metadata(doc, node, club) if kind == 'facebook' else {
            'publisherVerified': True, 'postPublishedDate': None, 'postDateStatus': 'unknown', 'publisherNames': []}
        # An About page can state organisation facts without a post author, but a group/feed cannot.
        if kind == 'facebook' and re.search(r'/about(?:/|$)', urlsplit(ledger['sourceUrl']).path) and '/groups/' not in ledger['sourceUrl']:
            post['publisherVerified'] = ledger['identityStatus'] == 'verified' and not comment
        other = any(name_key(c['name']) != name_key(club['name']) and
                    re.search(r'\b' + re.escape(name_key(c['name'])) + r'\b', name_key(text))
                    for c in other_clubs if name_key(c['name']))
        # A different named team can appear on the correct Club's site. Do not
        # assume it is ours merely because it is absent from this experiment's roster.
        subjects = re.findall(r'\b([A-Z][A-Za-z\x27’.-]*(?:\s+[A-Z][A-Za-z\x27’.-]*){0,4})\s+(?:teams?\s+)?train(?:s|ing)?\b', text)
        foreign_subjects = [s for s in subjects if s.lower() not in ('our', 'all', 'junior', 'the', 'team', 'teams')
                            and not same_name(s, club['name'])]
        other = other or bool(foreign_subjects)
        decision = classify(context, ledger['identityStatus'], today=today, comment=comment,
                            media=kind == 'image' or source.get('status') == 'visual_review_required',
                            publisher=post['publisherVerified'], other_club=other)
        activity = period_status(context, today)
        base = max(source.get('offsetBase', 0), 0)
        for heading in headings:
            heading['sourceOffset'] = [base + offset for offset in heading['sourceOffset']]
        item = {'id': stable('candidate', club['id'] + '|' + ledger['sourceId'] + '|' + evidence_hash),
                'clubId': club['id'], 'sourceId': ledger['sourceId'], 'sourceUrl': ledger['sourceUrl'],
                'sourceHash': source.get('sha256'), 'context': text, 'contextSha256': context_hash,
                'evidenceContextSha256': evidence_hash,
                'rawContext': doc.fragment(node), 'rawContextSha256': digest(doc.fragment(node)),
                'sourceOffset': [base + node['start'], base + node['end']], 'venueCandidates': venue_names(text),
                'sectionContext': headings, 'foreignSubjects': foreign_subjects,
                'juniorEvidenceCandidate': bool(JUNIOR.search(text)), 'trainingEvidenceCandidate': bool(TRAINING.search(text)),
                'status': 'review_only', 'coordinates': None, 'coordinateStatus': 'not_attempted',
                'checkedAt': source.get('checkedAt'), 'activityPeriod': {'status': 'unknown' if activity == 'unconfirmed' else activity,
                    'basis': 'explicit_context_only'}, **post, **decision}
        result.append(item)
    return result
