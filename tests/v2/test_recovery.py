"""Synthetic negative cases; no reference venues, networking or production exports."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import date
from unittest.mock import patch
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/v2'))
from discovery import Collector, SourceError
from recovery import (BASE, ROOT, Experiment, canonical, channel, count_network, empty_cost, kind_for,
                      parser, read_source, safe_path, swm_fragment)
from recovery_extract import Document, digest, extract, same_name


TODAY = date(2026, 11, 17)


def source(url, raw, kind='html'):
    return {'url': url, 'finalUrl': url, 'text': raw, 'type': kind, 'status': 'read',
            'sha256': digest(raw), 'checkedAt': '2026-11-17T02:00:00+00:00'}


def club(name='Falcons', fragment=''):
    directory = 'https://association.example.test/clubs'
    return {'id': name.lower().replace(' ', '-'), 'name': name + ' Basketball Club',
            'associationId': 'association-example', 'directoryUrl': directory,
            'fragments': [fragment], 'directorySource': source(directory, fragment)}


class FakeCollector:
    offline = True
    refresh = False

    def __init__(self, sources=None):
        self.sources = sources or {}
        self.calls = []

    def read(self, url, hosts):
        self.calls.append(url)
        value = self.sources.get(url)
        if isinstance(value, Exception):
            raise value
        if not value:
            raise SourceError('offline_cache_miss')
        return value


def experiment(clubs, sources=None, *options):
    args = parser().parse_args(['--run-id', 'synthetic-tests', *options])
    return Experiment(args, FakeCollector(sources), clubs)


class RecoveryExtractionTests(unittest.TestCase):
    def findings(self, raw, kind='html', identity='verified', name='Falcons', url=None):
        url = url or 'https://falcons.example.test/training'
        return extract(source(url, raw, kind), {'sourceId': 'source-test', 'sourceUrl': url,
                       'identityStatus': identity, 'type': kind}, club(name), today=TODAY)

    def test_document_offsets_are_real_html_offsets(self):
        raw = '<main>\n<p>Test &amp; exact</p></main>'
        doc = Document(raw)
        p = next(n for n in doc.nodes if n['tag'] == 'p')
        self.assertEqual(doc.fragment(p), '<p>Test &amp; exact</p>')
        self.assertEqual(doc.text(p), 'Test & exact')

    def test_undated_official_training_candidate_does_not_claim_current_season(self):
        found = self.findings('<p>Our junior teams train weekly at Maple State School.</p>')
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]['eligibleRegularCandidate'])
        self.assertTrue(found[0]['juniorEvidenceCandidate'])
        self.assertEqual(found[0]['activityPeriod']['status'], 'unknown')
        self.assertEqual(found[0]['status'], 'review_only')
        self.assertIsNone(found[0]['coordinates'])
        self.assertEqual(found[0]['contextSha256'], digest(found[0]['context']))

    def test_explicit_directory_venue_field_is_candidate(self):
        found = self.findings('<p>TRAINING VENUE: Maple State School</p>')
        self.assertTrue(found[0]['eligibleRegularCandidate'])

    def test_scoped_historical_heading_is_not_dropped(self):
        found = self.findings('<section><h2>Winter 2023 training</h2><p>Our teams train weekly at Maple State School.</p></section>')
        self.assertTrue(found)
        self.assertFalse(any(x['eligibleRegularCandidate'] for x in found))
        self.assertIn('historical_or_discontinued', found[0]['reasons'])
        self.assertEqual(found[0]['sectionContext'][0]['text'], 'Winter 2023 training')

    def test_explicit_uninterpreted_season_requires_review(self):
        found = self.findings('<section><h2>Training schedule – Season 1, 2026</h2><p>Our teams train weekly at Maple State School.</p></section>')
        self.assertFalse(any(x['eligibleRegularCandidate'] for x in found))
        self.assertIn('explicit_activity_period_requires_review', found[0]['reasons'])

    def test_nbsp_venue_and_subfacility_labels(self):
        found = self.findings('<p>Our teams train weekly at Maple\u00a0College. Junior Hall and Top Courts.</p>')
        self.assertEqual(found[0]['venueCandidates'], ['Maple College'])

    def test_distinct_section_periods_keep_separate_evidence(self):
        raw = '<section><h2>Winter 2023</h2><p>Our teams train weekly at Maple State School.</p></section><section><h2>Training venues</h2><p>Our teams train weekly at Maple State School.</p></section>'
        found = self.findings(raw)
        self.assertEqual(len(found), 2)
        self.assertEqual(len({f['id'] for f in found}), 2)

    def test_negative_relations(self):
        for text in ('Our teams never train at Maple State School.',
                     'Our weekly training is not held at Maple State School.',
                     'We no longer train weekly at Maple State School.',
                     'Our teams do not train at Maple State School.'):
            with self.subTest(text=text):
                found = self.findings('<p>' + text + '</p>')
                self.assertTrue(found)
                self.assertFalse(any(x['eligibleRegularCandidate'] for x in found))

    def test_competition_camp_change_cancel_are_not_regular(self):
        for text in ('Our teams train weekly at Maple State School for a competition game.',
                     'Our teams train weekly at Maple State School for the holiday camp.',
                     'Our teams train at Maple State School tonight only.',
                     'Our weekly training at Maple State School is cancelled.',
                     'Training venue: Maple State School; venue changed this week.'):
            with self.subTest(text=text):
                found = self.findings('<p>' + text + '</p>')
                self.assertTrue(found)
                self.assertFalse(any(x['eligibleRegularCandidate'] for x in found))

    def test_foreign_subject_absent_from_sample(self):
        found = self.findings('<p>Visitors United teams train weekly at Maple State School.</p>')
        self.assertFalse(found[0]['eligibleRegularCandidate'])
        self.assertIn('wrong_or_multiple_club_relation', found[0]['reasons'])

    def test_third_party_comment_cannot_be_official_post(self):
        raw = '<article><span itemprop="author">Falcons Basketball Club</span><div class="comment"><p>Our teams train weekly at Maple State School.</p></div></article>'
        found = self.findings(raw, 'facebook')
        self.assertTrue(found)
        self.assertFalse(any(x['eligibleRegularCandidate'] for x in found))
        self.assertTrue(any('third_party_comment' in x['reasons'] for x in found))

    def test_wrong_post_author_and_group_feed_require_review(self):
        raw = '<article><span itemprop="author">A Parent</span><p>Our teams train weekly at Maple State School.</p></article>'
        found = self.findings(raw, 'facebook', url='https://www.facebook.com/groups/123/posts/456')
        self.assertFalse(found[0]['eligibleRegularCandidate'])
        self.assertIn('publisher_unverified', found[0]['reasons'])

    def test_post_date_is_not_training_period(self):
        raw = '<article><span itemprop="author">Falcons Basketball Club</span><time datetime="2020-01-01">Published</time><p>Our teams train weekly at Maple State School.</p></article>'
        found = self.findings(raw, 'facebook')
        self.assertEqual(found[0]['postPublishedDate'], '2020-01-01')
        self.assertEqual(found[0]['activityPeriod']['status'], 'unknown')
        self.assertNotEqual(found[0]['checkedAt'][:10], found[0]['postPublishedDate'])

    def test_unreviewed_image_text_cannot_establish_relation(self):
        found = self.findings('Our junior teams train weekly at Maple State School.', 'image')
        self.assertTrue(found)
        self.assertFalse(found[0]['eligibleRegularCandidate'])
        self.assertIn('media_unreviewed', found[0]['reasons'])

    def test_image_alt_and_lat_long_are_not_evidence_or_coordinates(self):
        self.assertEqual(self.findings('<img alt="Our teams train weekly at Maple State School">'), [])
        found = self.findings('<p>Our teams train weekly at Maple State School. Coordinates: -27.111, 152.222.</p>')
        self.assertTrue(all(x['coordinates'] is None and x['coordinateStatus'] == 'not_attempted' for x in found))

    def test_unverified_identity_does_not_become_official(self):
        found = self.findings('<p>Our teams train weekly at Maple State School.</p>', identity='unverified')
        self.assertFalse(found[0]['eligibleRegularCandidate'])

    def test_full_source_offsets_for_directory_fragment(self):
        prefix = '<header>Association</header>'
        fragment = '<h2>Training venue</h2><p>Training venue: Maple State School</p>'
        full = prefix + fragment + '<footer>End</footer>'
        src = {**source('https://association.example.test/clubs', full), 'text': fragment, 'offsetBase': len(prefix)}
        found = extract(src, {'sourceId': 's', 'sourceUrl': src['url'], 'identityStatus': 'verified'}, club(), today=TODAY)
        start, end = found[0]['sourceOffset']
        self.assertEqual(full[start:end], found[0]['rawContext'])
        self.assertEqual(found[0]['sourceHash'], digest(full))
        hstart, hend = found[0]['sectionContext'][0]['sourceOffset']
        self.assertEqual(full[hstart:hend], found[0]['sectionContext'][0]['rawContext'])


class RecoveryDiscoveryTests(unittest.TestCase):
    def test_structural_boundary_includes_no_adjacent_club_image_link(self):
        raw = '<main><section><h2>Falcons</h2><a href="https://facebook.com/groups/123"><img alt="Facebook"></a></section><section><a href="https://eagles.example.test"><img alt="Eagles"></a><h2>Eagles (North area)</h2></section></main>'
        clubs = [{'id': 'falcons', 'name': 'Falcons'}, {'id': 'eagles', 'name': 'Eagles (North area)'}]
        fragment = swm_fragment(raw, clubs, clubs[0])
        self.assertIn('groups/123', fragment)
        self.assertNotIn('eagles.example.test', fragment)
        self.assertNotIn('Eagles', fragment)

    def test_unisolated_text_fails_closed(self):
        raw = '<main><p>Falcons</p><a href="https://falcons.example.test">Website</a><p>Eagles</p></main>'
        with self.assertRaisesRegex(ValueError, 'isolated'):
            swm_fragment(raw, [{'id': 'f', 'name': 'Falcons'}, {'id': 'e', 'name': 'Eagles'}], {'id': 'f', 'name': 'Falcons'})

    def test_official_numeric_group_identity_survives_access_denial(self):
        c = club(fragment='<h2>Falcons Basketball Club</h2><a href="https://facebook.com/groups/123"><img alt="Facebook"></a>')
        e = experiment([c], {'https://www.facebook.com/groups/123': SourceError('login_required')})
        e.run()
        row = e.ledger[0]
        self.assertEqual(row['identityStatus'], 'verified')
        self.assertEqual(row['accessStatus'], 'login_required')
        self.assertEqual(row['retrievalStatus'], 'failed')
        self.assertIn('linkContextSha256', row['officialParentEvidence'])

    def test_wrong_club_image_href_is_rejected_before_fetch(self):
        f = club(fragment='<h2>Falcons Basketball Club</h2><a href="https://eagles.example.test/register"><img></a>')
        e = experiment([f, club('Eagles')])
        e.run()
        self.assertEqual(e.collector.calls, [])
        self.assertEqual(e.ledger[0]['identityStatus'], 'rejected_wrong_club')

    def test_shared_association_facebook_cannot_identify_clubs(self):
        fragment = '<a href="https://facebook.com/AssociationBasketball">Facebook</a>'
        e = experiment([club(fragment=fragment), club('Eagles', fragment)])
        e.run()
        self.assertEqual(e.collector.calls, [])
        self.assertTrue(all(r['identityStatus'] == 'review_shared_source' for r in e.ledger))

    def test_shared_wrong_href_does_not_remove_correct_named_owner(self):
        fragment = '<a href="https://facebook.com/EaglesBasketball">Facebook</a>'
        e = experiment([club(fragment=fragment), club('Eagles', fragment)])
        e.run()
        by_club = {r['clubId']: r for r in e.ledger}
        self.assertEqual(by_club['falcons']['identityStatus'], 'rejected_wrong_club')
        self.assertEqual(by_club['eagles']['identityStatus'], 'verified')

    def test_unknown_similar_name_owner_and_wrong_title_override_target_h2(self):
        c = club(fragment='<a href="https://falcons.example.test">Website</a>')
        for owner in ('North Falcons', 'Eagles'):
            e = experiment([c, club('Eagles')], {'https://falcons.example.test/': source('https://falcons.example.test/',
                '<title>' + owner + ' Basketball Club</title><h1>' + owner + ' Basketball Club</h1><h2>Falcons Basketball Club</h2>')})
            e.run()
            self.assertNotEqual(e.ledger[0]['identityStatus'], 'verified')

    def test_generic_child_titles_do_not_conflict_with_owner(self):
        c = club(fragment='<a href="https://falcons.example.test/">Website</a>')
        for title in ('About Falcons Basketball Club', 'FAQ | Falcons Basketball Club', 'Contact Us | Falcons Basketball Club'):
            e = experiment([c], {'https://falcons.example.test/': source('https://falcons.example.test/', '<title>' + title + '</title><h1>Falcons Basketball Club</h1>')})
            e.run()
            self.assertEqual(e.ledger[0]['identityStatus'], 'verified')

    def test_register_prioritised_and_transformed_media_and_merch_deferred(self):
        c = club(fragment='<a href="https://falcons.example.test/">Website</a>')
        url = 'https://images.example.test/content/poster.png/:/rs=w:100'
        raw = '<h1>Falcons Basketball Club</h1><a href="/about-us">About</a><a href="/register-to-play">Register to play</a><a href="https://store.example.test/club-stores/falcons">Club merchandise</a><img src="' + url + '" alt="Training">'
        e = experiment([c], {'https://falcons.example.test/': source('https://falcons.example.test/', raw)}); e.run()
        self.assertEqual(e.collector.calls[1], 'https://falcons.example.test/register-to-play')
        self.assertNotIn(url, e.collector.calls)
        self.assertFalse(any('store.example' in u for u in e.collector.calls))
        self.assertEqual(kind_for(url), 'image')
        self.assertTrue(any(d['reason'] == 'media_limit' for d in e.deferred))

    def test_assisted_self_claim_never_confers_official_identity(self):
        e = experiment([club()])
        e.enqueue(club(), 'https://falcons.example.test/', None, 0, origin='assisted_search', parent_verified=False)
        row = e.ledger[0]
        status, _ = e.verify(row, source(row['sourceUrl'], '<h1>Falcons Basketball Club</h1>'), club())
        self.assertEqual(status, 'unverified')

    def test_duplicate_links_posts_and_unsupported_social(self):
        c = club(fragment='<a href="https://m.facebook.com/Falcons/posts/123/?fbclid=x">Post</a><a href="https://www.facebook.com/Falcons/posts/123">Post</a><a href="https://instagram.com/falcons">Instagram</a>')
        e = experiment([c]); e.run()
        self.assertEqual(len([r for r in e.ledger if r['isPost']]), 1)
        self.assertEqual(len(e.collector.calls), 1)
        self.assertTrue(any(r['reason'] == 'duplicate_link' for r in e.deferred))
        self.assertTrue(any(r['reason'] == 'unsupported_social_channel' for r in e.deferred))
        self.assertEqual(channel('https://www.instagram.com/falcons'), 'unsupported_social')

    def test_facebook_failure_does_not_block_website_or_other_club_round(self):
        cs, sources = [], {}
        for name in ('Falcons', 'Eagles'):
            site = 'https://' + name.lower() + '.example.test/'
            fb = 'https://www.facebook.com/' + name
            cs.append(club(name, '<a href="' + site + '">Website</a><a href="' + fb + '">Facebook</a>'))
            sources[site] = source(site, '<h1>' + name + ' Basketball Club</h1><a href="/training">Training</a>')
            sources[fb] = SourceError('robots_disallowed')
        e = experiment(cs, sources, '--max-pages', '1'); e.run()
        self.assertEqual(e.collector.calls[:4], ['https://falcons.example.test/', 'https://www.facebook.com/Falcons',
                                               'https://eagles.example.test/', 'https://www.facebook.com/Eagles'])
        self.assertEqual(len(e.collector.calls), 4)
        self.assertTrue(any(d['reason'] == 'page_limit' for d in e.deferred))

    def test_policy_and_sponsor_links_deferred(self):
        c = club(fragment='<a href="https://falcons.example.test/">Website</a>')
        raw = '<h1>Falcons Basketball Club</h1><a href="/about/committee">Committee</a><a href="/about/sponsors">Sponsors</a><a href="/privacy-policy">Privacy</a>'
        e = experiment([c], {'https://falcons.example.test/': source('https://falcons.example.test/', raw)}); e.run()
        self.assertEqual(len(e.collector.calls), 1)
        self.assertEqual(sum(d['reason'] == 'low_value_or_policy_page' for d in e.deferred), 3)

    def test_paths_cannot_escape_to_public_or_via_symlink(self):
        with self.assertRaises(ValueError): safe_path(ROOT / 'public/leak')
        with self.assertRaises(ValueError): safe_path(BASE / '../../../../../public')
        BASE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BASE) as folder:
            link = Path(folder) / 'escape'
            link.symlink_to(ROOT / 'public', target_is_directory=True)
            with self.assertRaises(ValueError): safe_path(link / 'raw.json')

    def test_real_network_open_accounting_includes_robots_and_redirect(self):
        cost, events = empty_cost(), []
        def fake_open(opener, url, *args, **kwargs):
            if url == 'https://falcons.example.test/start':
                return opener.open('https://falcons.example.test/redirect')
            return 'synthetic'
        with patch.object(urllib.request.OpenerDirector, 'open', fake_open):
            with count_network(cost, events, 3):
                opener = urllib.request.build_opener()
                opener.open('https://falcons.example.test/robots.txt')
                opener.open('https://falcons.example.test/start')
                with self.assertRaisesRegex(SourceError, 'network_request_budget'):
                    opener.open('https://falcons.example.test/over-limit')
        self.assertEqual(cost['networkRequests'], 3)
        self.assertEqual(events[0]['kind'], 'robots')

    def test_offline_collector_replay_records_zero_network(self):
        BASE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BASE) as folder:
            url = 'https://falcons.example.test/'
            obj = source(url, '<h1>Falcons Basketball Club</h1>')
            (Path(folder) / (hashlib.sha256(url.encode()).hexdigest() + '.source.json')).write_text(json.dumps(obj))
            cost, events = empty_cost(), []
            with patch.object(urllib.request.OpenerDirector, 'open', side_effect=AssertionError('network forbidden')):
                result = read_source(Collector(folder, offline=True), url, {'falcons.example.test'}, cost, events, 2)
            self.assertEqual(result['sha256'], obj['sha256'])
            self.assertEqual(cost['networkRequests'], 0)
            self.assertEqual(cost['cacheHits'], 1)

    def test_retry_bound_is_respected(self):
        class RetryCollector(FakeCollector):
            offline = False
            def read(self, url, hosts):
                self.calls.append(url)
                raise SourceError('network_error')
        collector = RetryCollector(); cost = empty_cost()
        with self.assertRaises(SourceError):
            read_source(collector, 'https://falcons.example.test/', {'falcons.example.test'}, cost, [], 4, retries=2)
        self.assertEqual(cost['sourceReadAttempts'], 3)
        self.assertEqual(cost['retries'], 2)
        self.assertFalse(collector.refresh)


if __name__ == '__main__':
    unittest.main()
