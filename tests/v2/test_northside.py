"""Synthetic adapter boundaries; real source results are recorded separately."""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/v2'))
from discovery import main_content, within_club, regular_training_status, SourceError
from northside import directory_entries, training_facts, venue_identity, run

TODAY = date(2026, 11, 16)
ROOT = 'https://northsidewizards.com/players/junior-club/aspley-devils/'


def source(html, url=ROOT):
    return {'url': url, 'finalUrl': url, 'type': 'html', 'status': 'read', 'checkedAt': '2026-11-16T00:00:00+00:00',
            'sha256': 'synthetic', 'text': html}


def directory():
    return '<nav>Aspley Devils Training Nudgee College 2026/2027</nav><main><h1>Junior Club Contact Details</h1><h4>Boys:</h4><p><strong>Aspley Devils Basketball Club</strong><br><a href="' + ROOT + '">Website</a></p><h4>Girls:</h4><p><strong>Northside Girls Basketball League (NGBL)</strong><a href="https://northsidewizards.com/players/junior-club/northside-girls-basketball-league/">Website</a></p></main><footer>Train at Games College</footer>'


class NorthsideTests(unittest.TestCase):
    def setUp(self):
        self.club = {'id': 'synthetic-club', 'website': ROOT}

    def test_real_entries_not_navigation_and_nonclub(self):
        entries = directory_entries(directory(), '2026-11-16')
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]['entityType'], 'club')
        self.assertEqual(entries[1]['status'], 'excluded_non_club')
        self.assertEqual(entries[0]['status'], 'not_investigated')
        self.assertEqual(entries[0]['directoryGroup'], 'boys')

    def test_duplicate_alias_same_root_has_one_identity(self):
        html = directory().replace('<h4>Girls:', '<p><strong>Devils alias</strong><a href="' + ROOT + '">Website</a></p><h4>Girls:')
        entries = directory_entries(html, '2026-11-16')
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]['aliases'], ['Devils alias'])
        self.assertEqual(entries[0]['id'], directory_entries(directory(), '2026-11-16')[0]['id'])

    def test_unknown_named_entry_fails_instead_of_silent_drop(self):
        with self.assertRaisesRegex(ValueError, 'Unaccounted'):
            directory_entries(directory().replace('</main>', '<p><strong>Unknown Club</strong></p></main>'), '2026-11-16')

    def test_missing_or_ambiguous_body_fails(self):
        for html in ('<nav>only</nav>', '<main>x</main><main>y</main>'):
            with self.assertRaises(ValueError):
                main_content(html)

    def test_subtree_host_prefix_and_redirect_boundaries(self):
        self.assertTrue(within_club(ROOT + 'training/', ROOT))
        for target in (ROOT.replace('aspley-devils', 'aspley-devils-other'), ROOT.replace('aspley-devils', 'petrie-pythons'), ROOT.replace('https:', 'http:'), ROOT.replace('northsidewizards.com', 'evil.example')):
            self.assertFalse(within_club(target, ROOT))
        s = source('<main><p>Aspley Devils train weekly at Nudgee College.</p></main>')
        s['finalUrl'] = ROOT.replace('aspley-devils', 'petrie-pythons')
        with self.assertRaisesRegex(ValueError, 'Cross-club'):
            training_facts(s, self.club, TODAY)

    def test_single_official_undated_listing_without_second_source(self):
        s = source('<nav>Winter 2020 Training Games College</nav><main><h1>Aspley Devils</h1><p>We train each week at Example State School and Nudgee College.</p></main>')
        facts = training_facts(s, self.club, TODAY)
        self.assertEqual({f['venueName'] for f in facts}, {'Example State School', 'Nudgee College'})
        self.assertEqual({f['evidenceStatus'] for f in facts}, {'confirmed_regular'})

    def test_nested_semantic_navigation_is_not_training_evidence(self):
        s = source('<main><h1>Aspley Devils</h1><nav>We train weekly at Wrong State School.</nav><footer>We train weekly at Footer State School.</footer><aside>We train weekly at Aside State School.</aside><p>We train weekly at Correct State School.</p></main>')
        self.assertEqual([f['venueName'] for f in training_facts(s, self.club, TODAY)], ['Correct State School'])

    def test_other_club_body_or_unreviewed_media_rejected(self):
        s = source('<main><p>Petrie Pythons train weekly at Nudgee College.</p></main>')
        with self.assertRaisesRegex(ValueError, 'Club identity'):
            training_facts(s, self.club, TODAY)
        s['type'] = 'image'
        with self.assertRaisesRegex(ValueError, 'media'):
            training_facts(s, self.club, TODAY)

    def test_correct_heading_cannot_confer_other_club_training(self):
        s = source('<main><h1>Aspley Devils</h1><p>Chermside Redbacks teams train once a week at Nudgee College.</p></main>')
        with self.assertRaisesRegex(ValueError, 'Different club subject'):
            training_facts(s, self.club, TODAY)

    def test_historical_body_cannot_be_refreshed_by_current_navigation(self):
        s = source('<nav>2026/2027 Summer</nav><main><h1>Aspley Devils</h1><h2>Winter 2026</h2><p>Training allocations at UniSC Petrie.</p></main>')
        facts = training_facts(s, self.club, TODAY)
        self.assertEqual([(f['venueName'], f['evidenceStatus']) for f in facts], [('UniSC Petrie', 'historical')])

    def test_discontinued_competition_camp_and_unknown_rejected(self):
        self.assertEqual(regular_training_status('No longer training weekly at Example State School.', TODAY), 'historical')
        for value in ('Competition games each week at Example State School.', 'Holiday camp training weekly at Example State School.', 'Training at Example State School.'):
            self.assertNotEqual(regular_training_status(value, TODAY), 'confirmed_regular')
        for value in ('We do not train at Boondall State School on Mondays.', 'Representative team training every Monday at Boondall State School.'):
            self.assertNotEqual(regular_training_status(value, TODAY), 'confirmed_regular')

    def test_physical_address_identity_not_coordinate_or_name_only(self):
        one = venue_identity('Example State School', {'address': '1 First Road, Test QLD 4000'})
        self.assertEqual(one, venue_identity('Example State School', {'address': '1 First Road, Test QLD 4000'}))
        self.assertNotEqual(one, venue_identity('Example State School', {'address': '2 Other Road, Test QLD 4000'}))
        self.assertNotEqual(one, venue_identity('Example State School'))
        self.assertNotEqual(venue_identity('Example State School'), venue_identity('Other State School'))

    def test_required_isolated_output_protects_swm(self):
        from run_pipeline import ROOT as PROJECT
        with self.assertRaisesRegex(ValueError, 'isolated'):
            run(SimpleNamespace(output=PROJECT / 'public/data/v2'))

    def test_directory_failure_preserves_previous_outputs(self):
        from run_pipeline import ROOT as PROJECT
        with tempfile.TemporaryDirectory(dir=PROJECT / 'output') as temp:
            out = Path(temp); sentinel = out / 'pilot.json'; sentinel.write_text('previous-approved')
            args = SimpleNamespace(output=out, geocoding_verifications=None, cache=out / 'cache', offline=True, refresh=False)
            with self.assertRaises(SourceError):
                run(args)
            self.assertEqual(sentinel.read_text(), 'previous-approved')


if __name__ == '__main__':
    unittest.main()
