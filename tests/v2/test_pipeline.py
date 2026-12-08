import importlib.util
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('pipeline', ROOT/'scripts/v2/run_pipeline.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

def fixture_collector(factory):
    class FixtureCollector:
        def __init__(self, *args): self.fetcher = factory(*args)
        def read(self, url, hosts):
            try:
                obj = self.fetcher.get(url)
            except Exception as exc:
                raise p.SourceError('network_error', str(exc))
            return {**obj, 'finalUrl':url, 'type':'html', 'text':obj['html'], 'status':'read'}
    return FixtureCollector

class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = ROOT / 'output'
        output.mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(prefix='v2-pipeline-', dir=output)
        cls.addClassCleanup(scratch.cleanup)
        cls.scratch = Path(scratch.name)
        private_runs = patch.object(p, 'PRIVATE_RUNS', cls.scratch.relative_to(ROOT) / 'private-runs')
        private_runs.start()
        cls.addClassCleanup(private_runs.stop)

    def test_directory_is_parsed_not_seeded(self):
        html = '<h2>AFFILIATED CLUBS</h2><p>New Junior Club</p><p>President: Adult</p><p>club@example.org</p><p>St. Philomena Seawolves</p><p>Basketball Convenor: Adult</p><p>*school club - St. Philomena students only</p><p>school@example.org</p><h2>FEES</h2><h2>VENUES</h2><p>Competition Arena</p>'
        clubs = p.extract_clubs(html, '2026-11-14')
        self.assertEqual([c['name'] for c in clubs], ['New Junior Club', 'St. Philomena Seawolves'])
        self.assertEqual(clubs[1]['eligibilityNote'], 'St. Philomena students only')
        self.assertEqual(clubs[0]['contactUrl'], 'mailto:club@example.org')
        self.assertEqual(clubs, p.extract_clubs(html, '2026-11-14'))
    def test_directory_missing_section_fails(self):
        with self.assertRaises(ValueError):
            p.extract_clubs('<p>VENUES</p><p>Some stadium</p>', '2026-11-14')
    def test_display_suburb_normalization_keeps_identity_across_rebuilds(self):
        directory = '<h2>AFFILIATED CLUBS</h2><p>Runcorn Rockets</p><p>President: A</p><p>a@example.org</p><h2>FEES</h2>'
        class DirectoryFetcher:
            def __init__(self, *args): self.manifest=[]; self.errors=[]; self.failure_times={}
            def get(self, url):
                if url != p.DIRECTORY: raise ValueError('No external sources in synthetic identity regression')
                return {'url':url,'html':directory,'checkedAt':'2026-11-15T00:00:00+00:00','sha256':'fixture'}
        source = {'url':p.SOURCES['Runcorn Rockets'][1],'type':'html','trusted':True,'checkedAt':'2026-11-15T00:00:00+00:00',
                  'sha256':'fixture','text':'<p>Summer 2026/27</p><p>TRAINING SCHEDULE</p><p>Monday</p><p>Hibiscus Stadium</p><p>Team: Synthetic fixture</p>'}
        original_id = p.stable('venue','Hibiscus Stadium Upper Mt Gravatt')
        def normalize_display(venue, *args):
            venue['suburb']='Upper Mount Gravatt'
            venue['coordinates']=None
            return {'resolvedAddress':venue['address'],'sourceUrl':source['url']}
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            root=Path(temp); output=root/'acquisition'; baseline=root/'public/data/v2/pilot.json'
            baseline.parent.mkdir(parents=True)
            baseline.write_text(json.dumps({'venues':[{'id':original_id,'name':'Hibiscus Stadium','suburb':'Upper Mt Gravatt'}]}))
            config=root/'verification.json'; config.write_text(json.dumps({'version':1,'venues':[]}))
            args=SimpleNamespace(cache=root/'cache',output=output,offline=True,refresh=False,gnaf_csv=None,gnaf_index=None,geocoding_verifications=config)
            identities=[]
            with patch.object(p,'ROOT',root), patch.object(p,'Fetcher',DirectoryFetcher), patch.object(p,'crawl',return_value=([source],[])), patch.object(p,'resolve_geocoding',side_effect=normalize_display):
                for _ in range(3):
                    p.run(args)
                    result=json.loads((output/'pilot.json').read_text())
                    self.assertEqual(result['venues'][0]['id'],original_id)
                    self.assertEqual(result['venues'][0]['suburb'],'Upper Mount Gravatt')
                    identities.append(result['clubVenues'][0]['id'])
            self.assertEqual(len(set(identities)),1)

    def test_all_acquisition_adapters_refuse_formal_or_linked_paths(self):
        from ipswich import run as run_ipswich
        from northside import run as run_northside
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            root = Path(temp)
            link = root / 'alias'
            link.symlink_to(ROOT / 'public/data/v2')
            protected = ROOT / 'data/v2/inputs'
            for run in (p.run, run_ipswich, run_northside):
                candidates = [ROOT / 'public/data/v2/combined', protected, protected.parent,
                              protected.relative_to(Path.cwd()) if protected.is_relative_to(Path.cwd()) else protected,
                              ROOT / 'PUBLIC/data/v2/combined', link / 'combined']
                for candidate in candidates:
                    with self.subTest(adapter=run.__module__, path=candidate), self.assertRaises(ValueError):
                        run(SimpleNamespace(output=candidate))
                with self.assertRaises(ValueError):
                    run(SimpleNamespace(output=root / 'isolated', cache=protected))

    def test_acquisition_never_writes_through_legacy_temp_links(self):
        from output_paths import write_acquisition_files
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            path = Path(temp)
            sentinel = path / 'protected.json'
            sentinel.write_bytes(b'unchanged')
            output = path / 'exports'
            output.mkdir()
            (output / 'pilot.json.tmp').symlink_to(sentinel)
            os.link(sentinel, output / 'summary.json.tmp')
            write_acquisition_files(output, {'pilot.json': b'new', 'summary.json': b'new'})
            (output / 'review.json').symlink_to(sentinel)
            with self.assertRaises(ValueError):
                write_acquisition_files(output, {'review.json': b'unsafe'})
            self.assertEqual((output / 'pilot.json').read_bytes(), b'new')
            self.assertEqual(sentinel.read_bytes(), b'unchanged')
    def test_multiline_name_and_area_preserved(self):
        html = '<h2>AFFILIATED CLUBS</h2><p>Sunnybank Hills<br>Hurricanes</p><p>President: A</p><p>x@example.org</p><p>Cannons Southside (Calamvale area)</p><p>President: B</p><p>b@example.org</p><h2>FEES</h2>'
        clubs = p.extract_clubs(html, 'date')
        self.assertEqual(clubs[0]['name'], 'Sunnybank Hills Hurricanes')
        self.assertEqual(clubs[1]['name'], 'Cannons Southside (Calamvale area)')
    def test_gnaf_exact_and_ambiguous(self):
        header = 'address,suburb,state,postcode,longitude,latitude,gnaf_pid,source_url,release\n'
        row = '77 Symons Road,Sunnybank Hills,QLD,4109,153.055,-27.595,TEST-PID,https://data.gov.au/,synthetic-test-only\n'
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            f = Path(temp)/'gnaf-test.csv'
            f.write_text(header + row)
            g = p.Geocoder(f)
            point, status = g.match('77 Symons Rd Sunnybank Hills QLD 4109')
            self.assertEqual(status, 'matched')
            self.assertEqual(point['precision'], 'property')
            self.assertEqual(g.match('78 Symons Road Sunnybank Hills QLD 4109')[1], 'unmatched')
            f.write_text(header + row + row.replace('153.055', '153.100'))
            self.assertEqual(p.Geocoder(f).match('77 Symons Rd Sunnybank Hills QLD 4109')[1], 'ambiguous')
    def test_official_fallback_identity_and_location_required(self):
        obj = {'features':[{'attributes':{'centre_name':'Sunnybank Hills State School','centre_code':'1889'},'geometry':{'x':153.055,'y':-27.595}}]}
        result = p.official_school_coordinates(json.dumps(obj), 'Sunnybank Hills State School', '1889', 'https://official.test', 'address')
        self.assertEqual(result['precision'], 'school_campus')
        self.assertNotEqual(result['source'], 'G-NAF')
        self.assertIsNone(p.official_school_coordinates(json.dumps(obj), 'Different school', '1889', 'https://official.test', 'address'))
        obj['features'][0]['attributes']['centre_name'] = 'Sunnybank Hills SS'
        self.assertIsNotNone(p.official_school_coordinates(json.dumps(obj), 'Sunnybank Hills State School', '1889', 'https://official.test', 'address'))
    def test_conflicting_school_address_is_not_silently_changed(self):
        school = p.SCHOOLS['Warrigal Rd State School']
        source = {'url':school[3], 'checkedAt':p.now(), 'sha256':'fixture', 'html':'314 Warrigal Road, Eight Mile Plains QLD 4113'}
        with self.assertRaisesRegex(ValueError, 'Address conflict'):
            p.corroborate_school_address(school, ['312 Warrigal Road, Eight Mile Plains QLD 4113'], source)
        school = p.SCHOOLS['Stretton State College Primary']
        source['html'] = '990 Gowan Road, Stretton QLD 4116'
        with self.assertRaisesRegex(ValueError, 'not corroborated'):
            p.corroborate_school_address(school, ['966 Gowan Road, Stretton QLD 4116'], source)
    def test_systemic_club_failure_preserves_previous_output(self):
        directory = '<h2>AFFILIATED CLUBS</h2><p>Runcorn Rockets</p><p>President: A</p><p>a@example.org</p><h2>FEES</h2>'
        class FailedClubFetcher:
            def __init__(self, *args):
                self.manifest, self.errors, self.failure_times = [], [], {}
            def get(self, url):
                if url != p.DIRECTORY:
                    raise RuntimeError('simulated all club hosts unavailable')
                return {'url':url,'checkedAt':p.now(),'sha256':'fixture','html':directory}
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            folder = Path(temp)
            old = folder/'pilot.json'
            old.write_text('existing-approved-data')
            args = SimpleNamespace(cache=folder/'cache', output=folder, offline=True, refresh=False, gnaf_csv=None, gnaf_index=None)
            with patch.object(p, 'Fetcher', FailedClubFetcher), patch.object(p, 'Collector', fixture_collector(FailedClubFetcher)):
                with self.assertRaisesRegex(RuntimeError, 'Systemic discovery failure'):
                    p.run(args)
            self.assertEqual(old.read_text(), 'existing-approved-data')
    def test_school_conflict_never_reaches_gnaf(self):
        directory = '<h2>AFFILIATED CLUBS</h2><p>Runcorn Rockets</p><p>President: A</p><p>a@example.org</p><h2>FEES</h2>'
        calls = []
        class FakeFetcher:
            def __init__(self, *args):
                self.manifest, self.errors, self.failure_times = [], [], {}
            def get(self, url):
                html = directory if url == p.DIRECTORY else '<p>TRAINING SCHEDULE</p><p>Monday</p><p>Warrigal Rd State School</p><p>312 Warrigal Road, Eight Mile Plains QLD 4113</p><p>Team: Synthetic test</p>'
                if url == p.SCHOOLS['Warrigal Rd State School'][3]:
                    html = '314 Warrigal Road, Eight Mile Plains QLD 4113'
                return {'url':url,'checkedAt':p.now(),'sha256':'fixture','html':html}
        class FakeGeocoder:
            def __init__(self, *args): pass
            def match(self, address):
                calls.append(address)
                return {'longitude':153.0,'latitude':-27.5,'source':'G-NAF','sourceUrl':'https://example.test','precision':'property'}, 'matched'
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            folder = Path(temp)
            args = SimpleNamespace(cache=folder/'cache',output=folder,offline=True,refresh=False,gnaf_csv=None,gnaf_index=None)
            with patch.object(p, 'Fetcher', FakeFetcher), patch.object(p, 'Collector', fixture_collector(FakeFetcher)), patch.object(p, 'Geocoder', FakeGeocoder), patch.object(p, 'current_summer_source', return_value=True):
                result = p.run(args)
            self.assertEqual(calls, [])
            self.assertEqual(result['mappedVenues'], 0)
            venue = json.loads((folder/'pilot.json').read_text())['venues'][0]
            self.assertTrue(venue['address'].startswith('312 '))
            self.assertIsNone(venue['coordinates'])
    def test_confirmed_non_numeric_address_supersedes_earlier_candidate(self):
        directory = '<h2>AFFILIATED CLUBS</h2><p>Algester Hawks</p><p>President: A</p><p>a@example.org</p><p>Runcorn Rockets</p><p>President: B</p><p>b@example.org</p><h2>FEES</h2>'
        class FakeFetcher:
            def __init__(self, *args):
                self.manifest, self.errors, self.failure_times = [], [], {}
            def get(self, url):
                if url == p.DIRECTORY:
                    html = directory
                elif url == p.SOURCES['Algester Hawks'][0]:
                    html = 'Club trainings at Yugumbir State School or Calamvale College'
                elif url in p.SOURCES['Runcorn Rockets']:
                    html = '<p>TRAINING SCHEDULE</p><p>Monday</p><p>Calamvale CC School Gymnasium</p><p>School Access Rd, off Hamish St, Calamvale QLD 4116</p><p>Team: Synthetic test</p>'
                else:
                    raise RuntimeError('Official address unavailable in this synthetic test')
                return {'url':url,'checkedAt':p.now(),'sha256':'fixture','html':html}
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            folder = Path(temp)
            args = SimpleNamespace(cache=folder/'cache',output=folder,offline=True,refresh=False,gnaf_csv=None,gnaf_index=None)
            with patch.object(p, 'Fetcher', FakeFetcher), patch.object(p, 'Collector', fixture_collector(FakeFetcher)), patch.object(p, 'current_summer_source', return_value=True):
                p.run(args)
            pilot = json.loads((folder/'pilot.json').read_text())
            venue = next(v for v in pilot['venues'] if v['name'] == 'Calamvale Community College')
            self.assertEqual(venue['address'], 'School Access Rd, off Hamish St, Calamvale QLD 4116')
            self.assertNotIn('rawAddresses', venue)
            private = json.loads(p.private_output_path(args.output).read_text())
            venue = next(v for v in private['venues'] if v['name'] == 'Calamvale Community College')
            self.assertIn('Calamvale College (community directory)', venue['rawAddresses'])
            self.assertIn(venue['address'], venue['rawAddresses'])
            self.assertIsNone(venue['coordinates'])
    def test_generic_document_activity_does_not_confirm_every_venue(self):
        directory='<h2>AFFILIATED CLUBS</h2><p>Runcorn Rockets</p><p>President: A</p><p>a@example.org</p><h2>FEES</h2>'
        class DirectoryFetcher:
            def __init__(self,*args):self.manifest=[];self.errors=[];self.failure_times={}
            def get(self,url):
                if url!=p.DIRECTORY:raise ValueError('No official address evidence in fixture')
                return {'url':url,'html':directory,'checkedAt':p.now(),'sha256':'directory'}
        source={'url':'https://www.rocketsbasketball.com.au/mixed.pdf','finalUrl':'https://www.rocketsbasketball.com.au/mixed.pdf','type':'pdf','trusted':True,'checkedAt':p.now(),'sha256':'mixed','text':'Summer 2026/27 Team Training Monday Nissan Arena. Competition Tuesday Example Stadium.'}
        registry=[{'clubId':'fixture','type':'pdf','status':'read','sourceUrl':source['url']}]
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            args=SimpleNamespace(cache=Path(temp)/'cache',output=Path(temp),offline=True,refresh=False,gnaf_csv=None,gnaf_index=None)
            with patch.object(p,'Fetcher',DirectoryFetcher),patch.object(p,'crawl',return_value=([source],registry)):
                result=p.run(args)
            self.assertEqual(result['clubsWithConfirmedTraining'],0)
            pilot=json.loads(p.private_output_path(args.output).read_text())
            self.assertTrue(pilot['clubVenues'])
            self.assertTrue(all(r['evidenceStatus']=='candidate' for r in pilot['clubVenues']))

    def test_confirmed_relation_evidence_cannot_be_downgraded_by_generic_candidate(self):
        directory='<h2>AFFILIATED CLUBS</h2><p>Runcorn Rockets</p><p>President: A</p><p>a@example.org</p><h2>FEES</h2>'
        class DirectoryFetcher:
            def __init__(self,*args):self.manifest=[];self.errors=[];self.failure_times={}
            def get(self,url):
                if url!=p.DIRECTORY:raise ValueError('No official address evidence in fixture')
                return {'url':url,'html':directory,'checkedAt':p.now(),'sha256':'directory'}
        source={'url':'https://www.rocketsbasketball.com.au/new-training','finalUrl':'https://www.rocketsbasketball.com.au/new-training','type':'html','trusted':True,'checkedAt':p.now(),'sha256':'confirmed-fixture','text':'<p>Summer 2026/27</p><p>TRAINING SCHEDULE</p><p>Monday</p><p>Nissan Arena</p><p>590 Mains Road, Nathan QLD 4111</p><p>Team: U16 Girls</p>'}
        registry=[{'clubId':'fixture','type':'html','status':'read','sourceUrl':source['url']}]
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            args=SimpleNamespace(cache=Path(temp)/'cache',output=Path(temp),offline=True,refresh=False,gnaf_csv=None,gnaf_index=None)
            with patch.object(p,'Fetcher',DirectoryFetcher),patch.object(p,'crawl',return_value=([source],registry)):
                p.run(args)
            pilot=json.loads(p.private_output_path(args.output).read_text())
            relation=next(r for r in pilot['clubVenues'] if r['evidenceStatus']=='confirmed_regular')
            evidence=next(e for e in pilot['evidence'] if e['id']==relation['evidenceId'])
            self.assertEqual(evidence['status'],'confirmed_regular')
            self.assertEqual(evidence['contentHash'],'confirmed-fixture')
    def test_downloaded_image_can_use_verified_visual_without_claiming_ocr(self):
        directory='<h2>AFFILIATED CLUBS</h2><p>Runcorn Rockets</p><p>President: A</p><p>a@example.org</p><h2>FEES</h2>'
        class DirectoryFetcher:
            def __init__(self,*args):self.manifest=[];self.errors=[];self.failure_times={}
            def get(self,url):
                if url!=p.DIRECTORY:raise ValueError('No address evidence in fixture')
                return {'url':url,'html':directory,'checkedAt':p.now(),'sha256':'directory'}
        source={'url':'https://www.rocketsbasketball.com.au/training.jpg','finalUrl':'https://www.rocketsbasketball.com.au/training.jpg','type':'image','status':'visual_review_required','trusted':True,'checkedAt':p.now(),'sha256':'image-fixture','text':'','parentUrl':'https://www.rocketsbasketball.com.au/'}
        registry=[{'clubId':'fixture','type':'image','status':'visual_review_required','sourceUrl':source['url']}]
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            folder=Path(temp); visual=folder/'visual.json'
            record={'attestationVersion':1,'clubId':p.stable('club',p.ASSOCIATION+' Runcorn Rockets'),'parentUrl':source['parentUrl'],'verificationStatus':'verified','reviewMethod':'Synthetic unit test only','sourceUrl':source['url'],'sha256':'image-fixture','visualVerified':True,'period':'2026 Term 4','activities':[{'venueName':'Example State School','activityType':'regular_team_training','evidenceText':'Synthetic verified row'}]}
            visual.write_text(json.dumps({'reviews':[record]}))
            args=SimpleNamespace(cache=folder/'cache',output=folder/'output',offline=True,refresh=False,gnaf_csv=None,gnaf_index=None,visual_reviews=visual)
            with patch.object(p,'Fetcher',DirectoryFetcher),patch.object(p,'crawl',return_value=([source],registry)):
                result=p.run(args)
                self.assertEqual(result['clubsWithConfirmedTraining'],1)
                self.assertEqual(result['processedSources']['image'],0)
                self.assertEqual(result['visualReviewedSources']['image'],1)
                record['sha256']='wrong-hash';visual.write_text(json.dumps({'reviews':[record]}))
                args.output=folder/'wrong-hash'
                self.assertEqual(p.run(args)['clubsWithConfirmedTraining'],0)
    def test_viewport_coordinates_cannot_be_campus(self):
        self.assertIsNone(p.campus_coordinates('<iframe src="https://google.com/maps?ll=-27.5,153.0"></iframe>', 'https://school.test', 'address'))
    def test_historical_season_and_stale_source_never_current(self):
        self.assertFalse(p.current_summer_source({'checkedAt':p.now(), 'html':'Summer Season 2020/2021'}))
        self.assertTrue(p.current_summer_source({'checkedAt':'2020-11-14T00:00:00+00:00', 'html':'Summer Season 2026/2027'}))
    def test_offline_cache_and_timestamp(self):
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            url = p.DIRECTORY
            key = p.hashlib.sha256(url.encode()).hexdigest()
            obj = {'url':url,'checkedAt':'2026-01-01T00:00:00+00:00','sha256':'test','html':'test'}
            (Path(temp)/(key+'.json')).write_text(json.dumps(obj))
            fetch = p.Fetcher(temp, offline=True)
            self.assertEqual(fetch.get(url)['checkedAt'], '2026-01-01T00:00:00+00:00')
            with self.assertRaises(RuntimeError):
                fetch.get('https://fixture.test/uncached')

    def test_untrusted_facebook_cannot_confirm_training(self):
        directory = '<h2>AFFILIATED CLUBS</h2><p>Sunnybank Hills Hurricanes</p><p>President: Adult</p><p>a@example.org</p><h2>FEES</h2>'
        class FakeFetcher:
            def __init__(self, *args):
                self.manifest, self.errors, self.failure_times = [], [], {}
            def get(self, url):
                return {'url':url,'checkedAt':p.now(),'sha256':'fixture','html':directory}
        source = {'url':'https://www.facebook.com/profile.php?id=123','finalUrl':'https://www.facebook.com/profile.php?id=123','type':'facebook','status':'read','checkedAt':p.now(),'sha256':'fixture','trusted':False,'text':'Summer 2026/27. All team training will be held at Example State School (1 Example Road, Example QLD 4111)'}
        with tempfile.TemporaryDirectory(dir=self.scratch) as temp:
            folder=Path(temp)
            args=SimpleNamespace(cache=folder/'cache',output=folder,offline=True,refresh=False,gnaf_csv=None,gnaf_index=None)
            with patch.object(p,'Fetcher',FakeFetcher), patch.object(p,'crawl',return_value=([source],[])):
                result=p.run(args)
            pilot=json.loads((folder/'pilot.json').read_text())
            self.assertEqual(result['clubsWithConfirmedTraining'],0)
            self.assertTrue(all(r['evidenceStatus']!='confirmed_regular' for r in pilot['clubVenues']))

    def test_attestation_identity_and_version_fail_closed(self):
        review=json.loads((ROOT/'data/v2/evidence/training-attestations.json').read_text())['reviews'][0]
        source={'url':review['sourceUrl'],'sha256':review['sha256'],'parentUrl':review['parentUrl'],'trusted':True}
        self.assertTrue(p.attestation_matches(review,source,review['clubId']))
        for key,value in [('attestationVersion',None),('attestationVersion',2),('sha256','changed'),('clubId','wrong'),('parentUrl','https://wrong.test/'),('verificationStatus','candidate')]:
            changed=dict(review);changed[key]=value
            self.assertFalse(p.attestation_matches(changed,source,review['clubId']))
        self.assertFalse(p.attestation_matches(review,{**source,'trusted':False},review['clubId']))

if __name__ == '__main__':
    unittest.main()
