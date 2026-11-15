import sys
import json
import hashlib
import tempfile
from unittest.mock import patch
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/v2'))
from discovery import association_links, Collector, GuardedRedirect, clean_url, permitted, facebook_state, period_status, activity_type, venue_candidates, crawl, SourceError

class DiscoveryTests(unittest.TestCase):
    def test_association_empty_anchor_at_next_club_boundary(self):
        html='<p>Algester Hawks</p><p>President: Example</p><a href="https://www.facebook.com/groups/123/"></a><p>Cannons Southside</p><p>President: Example</p><p>Rochedale Wildcats</p><a href="https://www.facebook.com/people/Rochedale-Wildcats/123/"></a><p>Runcorn Rockets</p>'
        clubs=[{'id':n,'name':n} for n in ['Algester Hawks','Cannons Southside','Rochedale Wildcats','Runcorn Rockets']]
        found=association_links(html,clubs,str.lower)
        self.assertEqual(found['Algester Hawks'],['https://www.facebook.com/groups/123/'])
        self.assertEqual(found['Cannons Southside'],[])
        self.assertEqual(found['Runcorn Rockets'],[])
        self.assertEqual(len(found['Rochedale Wildcats']),1)
    def test_url_validation(self):
        for url in ['file:///secret','https://user:pw@club.test/','http://127.0.0.1/a','http://localhost/a','https://club.test:123/a']:
            with self.assertRaises(ValueError):clean_url(url)
        self.assertFalse(permitted('https://evil.test/facebook.com',{'club.test'}))
        self.assertFalse(permitted('mailto:training@club.test',{'club.test'}))
        self.assertFalse(permitted('javascript:void(0)',{'club.test'}))
        self.assertFalse(permitted('https://facebook.com.evil.test/',{'club.test'}))
        self.assertTrue(permitted('https://www.facebook.com/publicclub',{'club.test'}))
    def test_season_is_not_thirty_day_publication_window(self):
        self.assertEqual(period_status('Summer 2026/27; published 1 September',date(2026,11,14)),'current')
        self.assertEqual(period_status('Summer 2026/27',date(2027,5,1)),'historical')
        self.assertEqual(period_status('2026 Term 4',date(2026,11,14)),'current')
        self.assertEqual(period_status('2026 Term 3',date(2026,11,14)),'historical')
        self.assertEqual(period_status('Training weekly',date(2026,11,14)),'unconfirmed')
        self.assertEqual(period_status('2026 Term 4; 7 Oct - 7 Dec 2026',date(2026,12,20)),'historical')
        self.assertEqual(period_status('2026 Term 4; 7 Oct - 7 Dec 2026',date(2026,11,14)),'current')
    def test_distinguishes_activities(self):
        self.assertEqual(activity_type('Skills Development Program weekly'),'skills_development')
        self.assertEqual(activity_type('Holiday Camp'),'camp')
        self.assertEqual(activity_type('Team Training weekly'),'regular_team_training')
        self.assertEqual(activity_type('Competition game location'),'competition')
    def test_login_wall_is_response_based(self):
        self.assertEqual(facebook_state('Log in to continue','https://www.facebook.com/club'),'login_required')
        self.assertEqual(facebook_state('','https://www.facebook.com/login/?next=club'),'login_required')
        self.assertEqual(facebook_state('Content not available','https://www.facebook.com/club'),'access_denied')
        self.assertEqual(facebook_state('Public club training post','https://www.facebook.com/club'),'read')
    def test_bounded_same_domain_discovery_no_rosters(self):
        class Fake:
            def read(self,url,hosts):
                if not permitted(url,hosts):raise SourceError('domain_rejected')
                return {'url':url,'finalUrl':url,'type':'html','status':'read','checkedAt':'2026-11-14','sha256':'fixture','text':'<a href="/training">Training</a><a href="/roster.pdf">Team roster</a><a href="https://evil.test/training">Training</a>'}
        sources,registry=crawl({'id':'test'},['https://club.test/'],Fake(),max_depth=2,max_sources=3)
        self.assertEqual(len(registry),2)
        self.assertEqual(registry[1]['parentUrl'],'https://club.test/')
        self.assertTrue(all('evil' not in r['sourceUrl'] and 'roster' not in r['sourceUrl'] for r in registry))
    def test_numeric_facebook_crosslink_needs_identity_verification(self):
        class Fake:
            def read(self,url,hosts):
                return {'url':url,'finalUrl':url,'type':'facebook' if 'facebook.com' in url else 'html','status':'read','checkedAt':'2026-11-14','sha256':'fixture','text':'<a href="https://www.facebook.com/profile.php?id=123">Social page</a>' if 'club.test' in url else 'Public sponsor page'}
        sources,registry=crawl({'id':'test','name':'Example Club'},['https://club.test/'],Fake())
        fb=[r for r in registry if r['type']=='facebook']
        self.assertEqual(len(fb),1)
        self.assertFalse(fb[0]['trusted'])
        self.assertFalse(next(s for s in sources if s['type']=='facebook')['trusted'])
    def test_names_come_from_source(self):
        self.assertIn('Wishart State School',venue_candidates('Wishart State School'))
        self.assertIn('Nissan Arena',venue_candidates('Nissan Arena'))

    def test_redirect_and_cached_final_url_rechecked(self):
        from urllib.request import Request
        def check(url):
            if not permitted(url, {'club.test'}): raise SourceError('domain_rejected')
        redirect = GuardedRedirect(check)
        with self.assertRaises(SourceError):
            redirect.redirect_request(Request('https://club.test/training'), None, 302, '', {}, 'https://evil.test/training')
        folder = Path(__file__).resolve().parents[2]/'data/v2/private'
        folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            url='https://club.test/training'
            file=Path(temp)/(hashlib.sha256(url.encode()).hexdigest()+'.source.json')
            file.write_text(json.dumps({'url':url,'finalUrl':'https://evil.test/training','status':'read','checkedAt':'2026-11-14T00:00:00+00:00','text':'anything'}))
            with self.assertRaises(SourceError):Collector(temp,offline=True).read(url,{'club.test'})
            file.write_text(json.dumps({'url':url,'finalUrl':'https://www.facebook.com/login/','status':'read','checkedAt':'2026-11-14T00:00:00+00:00','text':'Log in to continue'}))
            with self.assertRaisesRegex(SourceError,'login_required'):Collector(temp,offline=True).read(url,{'club.test'})

    def test_visual_required_cache_remains_available_for_actual_visual_review(self):
        folder=Path(__file__).resolve().parents[2]/'data/v2/private';folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            url='https://club.test/training.jpg'
            obj={'url':url,'finalUrl':url,'type':'image','status':'visual_review_required','checkedAt':'2026-11-14T00:00:00+00:00','sha256':'synthetic-image-hash','text':''}
            file=Path(temp)/(hashlib.sha256(url.encode()).hexdigest()+'.source.json');file.write_text(json.dumps(obj))
            with patch('discovery.urllib.request.build_opener',side_effect=AssertionError('Unexpected network')):
                result=Collector(temp,offline=True).read(url,{'club.test'})
            self.assertEqual(result['status'],'visual_review_required')
            self.assertEqual(result['sha256'],'synthetic-image-hash')
    def test_pdf_text_is_extracted_and_offline_cached(self):
        try: import pymupdf
        except ImportError:self.skipTest('Optional project-local PyMuPDF not installed in this interpreter')
        doc=pymupdf.open();page=doc.new_page();page.insert_text((40,40),'Summer 2026/27 Training times Monday U16 Girls Nissan Arena')
        payload=doc.tobytes();doc.close()
        class Headers:
            def get_content_type(self):return 'application/pdf'
        class Response:
            headers=Headers()
            def __init__(self,url):self.url=url
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def geturl(self):return self.url
            def read(self,*args):return b'User-agent: *\nAllow: /' if self.url.endswith('robots.txt') else payload
        class Opener:
            def open(self,request,**kwargs):return Response(request if isinstance(request,str) else request.full_url)
        folder=Path(__file__).resolve().parents[2]/'data/v2/private';folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            url='https://club.test/training.pdf?version=2'
            with patch('discovery.urllib.request.build_opener',return_value=Opener()):result=Collector(temp).read(url,{'club.test'})
            self.assertEqual(result['type'],'pdf')
            self.assertIn('Nissan Arena',result['text'])
            with patch('discovery.urllib.request.build_opener',side_effect=AssertionError('Unexpected network')):
                self.assertEqual(Collector(temp,offline=True).read(url,{'club.test'})['sha256'],result['sha256'])

    def test_image_fanout_cannot_starve_explicit_training_seed(self):
        class Fake:
            def read(self,url,hosts):
                text=''.join('<img src="/training%s.jpg">'%i for i in range(30))
                return {'url':url,'finalUrl':url,'type':'image' if url.endswith('.jpg') else 'html','status':'read','checkedAt':'2026-11-14','sha256':'fixture','text':text}
        _, registry=crawl({'id':'test','name':'Example Club'},['https://club.test/','https://club.test/training'],Fake(),max_sources=18)
        self.assertEqual({r['sourceUrl'] for r in registry[:2]}, {'https://club.test/','https://club.test/training'})
        self.assertLessEqual(sum(r['type']=='image' for r in registry),5)

if __name__=='__main__':unittest.main()
