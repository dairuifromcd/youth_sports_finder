"""Ipswich actual snapshot integration and bounded parser failure regressions."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/v2'))
import ipswich
import combine
ROOT=ipswich.ROOT


def widget(name, text):
    return '<div class="widget body"><h2 data-ux="SectionHeading">'+name+'</h2><p>'+text+'</p></div>'


def directory(name='Test Basketball', body='Test Basketball Club', text='A junior club.', venue='Training Venue: Test School'):
    return '<div class="widget cards"><div data-ux="ContentCard"><h4 data-ux="ContentCardHeading">'+name+'</h4><div aria-hidden="true">Wrong Club</div><div data-ux="ContentCardText">'+venue+'</div></div></div>'+widget(body,text)


class IpswichTests(unittest.TestCase):
    def test_actual_snapshot_reference_precision_and_eligibility(self):
        p=json.loads((ROOT/'data/v2/inputs/ipswich-basketball.json').read_text());combine.validate(p)
        self.assertEqual(len(p['clubs']),8)
        self.assertEqual(sum(c['trainingInvestigationStatus']=='unresolved' for c in p['clubs']),3)
        self.assertEqual(sum(r['evidenceStatus']=='confirmed_regular' for r in p['clubVenues']),4)
        self.assertEqual(sum(r['evidenceStatus']=='candidate' for r in p['clubVenues']),4)
        self.assertEqual(sum(bool(v['coordinates']) for v in p['venues']),2)
        igs=next(c for c in p['clubs'] if 'Grammar' in c['name']);self.assertIn('students only',igs['eligibilityNote'])
        brumbies=next(c for c in p['clubs'] if 'Brumbies' in c['name'])
        names={v['id']:v['name'] for v in p['venues']}
        self.assertEqual([names[r['venueId']] for r in p['clubVenues'] if r['clubId']==brumbies['id']],['Woodcrest State College'])
        for v in p['venues']:
            if v['coordinates']:
                self.assertEqual(v['coordinates']['precision'],'school_campus')
                self.assertIn(v['coordinates']['centreCode'],('0456','2050'))
                self.assertTrue(v['addressSourceUrl'].startswith('https://'))

    def test_real_collected_directory_when_cache_available(self):
        path=ROOT/'data/v2/private/ipswich-scalability/cache'/ (hashlib.sha256(ipswich.DIRECTORY.encode()).hexdigest()+'.source.json')
        if not path.exists():self.skipTest('Private real source cache unavailable; snapshot integration still tested')
        s=json.loads(path.read_text());rows=ipswich.parse_directory(s['text'],s['checkedAt'])
        self.assertEqual(len(rows),8)
        self.assertEqual(sum(r['identityReview'] for r in rows),3)
        self.assertEqual(sum(r['entityType']=='ambiguous_eligibility' for r in rows),3)
        self.assertTrue(all('Wrong Club' not in r['name'] for r in rows))
        brothers=next(r for r in rows if 'Brothers' in r['name'])
        self.assertIn('BrothersBasketballClubIpswich',brothers['website'])
        self.assertNotIn('Easts',brothers['website'])

    def test_hidden_labels_not_new_clubs_and_stable_ids(self):
        a=ipswich.parse_directory(directory(),'2026-11-16')[0]
        b=ipswich.parse_directory(directory().replace('Wrong Club','Another Label'),'2026-11-17')[0]
        self.assertEqual(a['id'],b['id']);self.assertEqual(a['name'],'Test Basketball Club')

    def test_duplicate_card_or_missing_body_not_silently_merged(self):
        with self.assertRaises(ValueError):ipswich.parse_directory(directory()+directory(),'2026-11-16')
        with self.assertRaises(ValueError):ipswich.parse_directory(directory(body='Other Basketball Club'),'2026-11-16')

    def test_easts_tigers_source_mismatch_retains_one_row(self):
        e=ipswich.parse_directory(directory('Easts Basketball','Tigers Basketball Club','COME PLAY BALL with Easts Basketball Club. We cater from 5 years of age.'),'2026-11-16')[0]
        self.assertTrue(e['identityReview']);self.assertEqual(e['entityType'],'club')

    def test_single_undated_official_training_field(self):
        e=ipswich.parse_directory(directory(),'2026-11-16')[0]
        self.assertEqual(ipswich.training_facts(e,'2026-11-16')[0]['evidenceStatus'],'confirmed_regular')
        e['body']['text']='Junior club. Weekly games at Another School.'
        self.assertEqual([f['venueName'] for f in ipswich.training_facts(e,'2026-11-16')],['Test School'])

    def test_historical_camp_representative_not_promoted(self):
        for body in ('Junior club no longer training at Test School.','Junior club Winter 2024 training.','Junior club representative training only.','Junior club holiday program training.'):
            e=ipswich.parse_directory(directory(text=body),'2026-11-16')[0]
            self.assertNotEqual(ipswich.training_facts(e,'2026-11-16')[0]['evidenceStatus'],'confirmed_regular')

    def test_nested_navigation_cannot_supply_eligibility_or_negate_training(self):
        for tag in ('nav', 'footer', 'aside', 'script', 'style'):
            with self.subTest(tag=tag):
                e=ipswich.parse_directory(directory(text='Committee only.<'+tag+'>Junior club weekly training at Other School.</'+tag+'>'),'2026-11-16')[0]
                self.assertEqual(e['entityType'],'ambiguous_eligibility')
                self.assertEqual(ipswich.training_facts(e,'2026-11-16')[0]['evidenceStatus'],'candidate')
                e=ipswich.parse_directory(directory(text='Junior club.<'+tag+'>No longer training at Test School.</'+tag+'>'),'2026-11-16')[0]
                self.assertEqual(ipswich.training_facts(e,'2026-11-16')[0]['evidenceStatus'],'confirmed_regular')

    def test_unknown_junior_eligibility_remains_candidate(self):
        e=ipswich.parse_directory(directory(text='Committee and contact details.'),'2026-11-16')[0]
        self.assertEqual(e['entityType'],'ambiguous_eligibility')
        self.assertEqual(ipswich.training_facts(e,'2026-11-16')[0]['evidenceStatus'],'candidate')
        e['body']['text']='Formerly trained at Test School.'
        self.assertEqual(ipswich.training_facts(e,'2026-11-16')[0]['evidenceStatus'],'historical')


if __name__=='__main__':unittest.main()
