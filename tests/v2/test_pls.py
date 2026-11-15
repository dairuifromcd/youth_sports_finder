"""Synthetic contract/security regressions; live evidence is kept separately."""
import copy
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/v2'))
import pls


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / 'output')
        self.addCleanup(self.tmp.cleanup)
        self.adapter = pls.PLS(self.tmp.name)
        self.record = {'address': '10 Example Street West, Sample QLD 4111', 'state': 'QLD', 'postcode': '4111', 'suburb': 'Sample',
                       'plsVerification': {'lot': '1', 'plan': 'SP123'}}
        self.row = {'Address': {'RoadNumber': {'First': '10'}, 'Road': {'Name': 'Example', 'TypeCode': 'ST', 'Suffix': 'W'},
                                'Locality': 'Sample', 'State': 'QLD', 'Postcode': '4111'},
                    'PhysicalAddressIndicator': 'Y', 'Confidence': '100', 'Parcel': {'Lot': '1', 'Plan': 'SP123'},
                    'Geocode': {'Longitude': '153.005', 'Latitude': '-27.505', 'TypeCode': 'PC'}}
        self.result = {'ResultCount': '1', 'Results': {'Result': self.row}}
        attrs = {'lotplan': '1SP123', 'geocode_type': 'PC', 'address': '10 Example Street West Sample QLD', 'address_pid': 12}
        self.q2020 = {'geometryType': 'esriGeometryPoint', 'spatialReference': {'wkid': 7844},
                      'features': [{'attributes': copy.deepcopy(attrs), 'geometry': {'x': 153.005, 'y': -27.505}}]}
        self.qmap = copy.deepcopy(self.q2020)
        self.qmap['spatialReference']['wkid'] = 4326
        self.qmap['features'][0]['geometry'] = {'x': 153.005001, 'y': -27.504999}
        self.parcel = {'geometryType': 'esriGeometryPolygon', 'spatialReference': {'wkid': 7844},
                       'features': [{'attributes': {'lotplan': '1SP123'}, 'geometry': {'rings': [[[153, -27.5], [153.01, -27.5], [153.01, -27.51], [153, -27.51], [153, -27.5]]]}}]}
        self.adapter.request = lambda url, body: self.wrap({'ParseAddressResponse': {'ParseAddressResult': self.result}})
        self.adapter.query = lambda layer, lot, sr: self.wrap(self.parcel if layer == 120 else self.q2020 if sr == 7844 else self.qmap)

    def wrap(self, response):
        return {'response': response, 'checkedAt': '2026-01-01T00:00:00+00:00', 'request': {'endpoint': 'https://official.example/test'}}

    def match(self):
        return self.adapter.match(self.record)

    def test_exact_abbreviations_and_wgs84_source(self):
        result = self.match()
        self.assertEqual(result['source'], 'Queensland PLS')
        self.assertEqual(result['precision'], 'property')
        self.assertEqual(result['longitude'], self.qmap['features'][0]['geometry']['x'])
        self.assertNotEqual(result['longitude'], float(self.row['Geocode']['Longitude']))
        self.assertEqual(result['crsProvenance']['outputCrs'], 'EPSG:4326')
        self.assertIsNone(result['crsProvenance']['plsDeclaredCrs'])
        self.record['address'] = '10 Example St W, Sample Queensland 4111'
        self.match()

    def test_road_component_boundaries_must_agree(self):
        self.row['Address']['Road'] = {'Name': 'Example ST', 'TypeCode': 'W'}
        with self.assertRaisesRegex(ValueError, 'component'):
            self.match()

    def test_multiple_missing_and_no_match(self):
        for count, rows in [('2', [self.row, self.row]), ('1', [self.row, self.row]), ('0', [])]:
            self.result.update(ResultCount=count, Results={'Result': rows})
            with self.assertRaisesRegex(ValueError, 'unique'):
                self.match()

    def test_address_component_mismatches(self):
        for obj,key,value in [(self.row['Address']['RoadNumber'],'First','11'),
                              (self.row['Address']['Road'],'Name','Other'),
                              (self.row['Address']['Road'],'TypeCode','RD'),
                              (self.row['Address']['Road'],'Suffix','E'),
                              (self.row['Address'],'Locality','Nearby'),
                              (self.row['Address'],'State','NSW'),
                              (self.row['Address'],'Postcode','4112'),
                              (self.row,'PhysicalAddressIndicator','N'),(self.row,'Confidence','99')]:
            old=obj[key];obj[key]=value
            with self.assertRaises(ValueError): self.match()
            obj[key]=old

    def test_range_unit_and_incomplete(self):
        self.row['Address']['RoadNumber']['Last']='12'
        with self.assertRaises(ValueError):self.match()
        del self.row['Address']['RoadNumber']['Last']
        self.row['Address']['Unit']={'Number':'1'}
        with self.assertRaises(ValueError):self.match()

    def test_geocode_types_coordinates(self):
        for code in ['BC','TGP','CDF','UNKNOWN',None]:
            self.row['Geocode']['TypeCode']=code
            with self.assertRaises(ValueError):self.match()
        self.row['Geocode']['TypeCode']='PC'
        for lon in ['NaN','Infinity',0,True,None,155]:
            self.row['Geocode']['Longitude']=lon
            with self.assertRaises(ValueError):self.match()

    def test_lotplan_binding(self):
        self.row['Parcel']['Lot']='2'
        with self.assertRaisesRegex(ValueError,'Lot/Plan'):self.match()
        self.row['Parcel']['Lot']='1'
        self.q2020['features'][0]['attributes']['lotplan']='2SP123'
        with self.assertRaisesRegex(ValueError,'identity'):self.match()

    def test_uncertain_crs_rejected(self):
        self.q2020['features'][0]['geometry']['x'] += .00001
        with self.assertRaisesRegex(ValueError,'CRS unresolved'):self.match()
        self.q2020['features'][0]['geometry']['x'] -= .00001
        self.qmap['spatialReference']['wkid']=7844
        with self.assertRaisesRegex(ValueError,'CRS'):self.match()

    def test_transform_identity_and_truncation(self):
        self.qmap['features'][0]['attributes']['address_pid']=999
        with self.assertRaisesRegex(ValueError,'identity'):self.match()
        self.qmap['features'][0]['attributes']['address_pid']=12
        self.parcel['exceededTransferLimit']=True
        with self.assertRaises(ValueError):self.match()

    def test_outside_property_rejected(self):
        ring=self.parcel['features'][0]['geometry']['rings'][0]
        for p in ring:p[0]+=.02
        with self.assertRaisesRegex(ValueError,'outside'):self.match()


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2]/'output')
        self.addCleanup(self.tmp.cleanup)
        self.adapter=pls.PLS(self.tmp.name)
        self.body={'ParseAddress':{'AddressString':'10 Test Road'}}
        self.calls=0
        outer=self
        class Response(io.BytesIO):
            status=200
            def geturl(self):return pls.ENDPOINT
        class Opener:
            def open(self,req,timeout):
                outer.calls+=1
                return Response(b'{"ok":true}')
        self.adapter.opener=Opener()

    @patch('pls.time.sleep')
    def test_live_cache_offline_refresh_and_body_key(self,sleep):
        first=self.adapter.request(pls.ENDPOINT,self.body)
        self.assertEqual(self.calls,1)
        self.assertEqual(self.adapter.request(pls.ENDPOINT,self.body),first)
        self.assertEqual(self.calls,1)
        offline=pls.PLS(self.tmp.name,offline=True)
        self.assertEqual(offline.request(pls.ENDPOINT,self.body),first)
        with self.assertRaisesRegex(ValueError,'offline cache miss'):
            offline.request(pls.ENDPOINT,{'different':'body'})
        self.adapter.refresh=True
        self.adapter.request(pls.ENDPOINT,self.body)
        self.assertEqual(self.calls,2)

    def test_endpoint_and_redirect_guards(self):
        for url in [pls.ENDPOINT.replace('https:','http:'),pls.ENDPOINT+'?x=1','https://evil.example/query',pls.QSCF+'0/query',pls.ENDPOINT+'#x']:
            with self.assertRaises(ValueError):self.adapter.request(url)
        with self.assertRaisesRegex(ValueError,'redirect rejected'):
            pls.NoRedirect().redirect_request(None,None,302,'',{},'https://evil.example')

    @patch('pls.time.sleep')
    def test_failure_retries_bounded_and_retains_cache(self,sleep):
        first=self.adapter.request(pls.ENDPOINT,self.body)
        self.adapter.refresh=True
        with patch.object(self.adapter.opener,'open',side_effect=urllib.error.URLError('test')) as open_:
            with self.assertRaisesRegex(ValueError,'access failure'):self.adapter.request(pls.ENDPOINT,self.body)
            self.assertEqual(open_.call_count,3)
        self.assertEqual(pls.PLS(self.tmp.name,offline=True).request(pls.ENDPOINT,self.body),first)
        with patch.object(self.adapter.opener,'open',side_effect=urllib.error.HTTPError(pls.ENDPOINT,403,'denied',{},None)) as open_:
            with self.assertRaisesRegex(ValueError,'access failure'):self.adapter.request(pls.ENDPOINT,self.body)
            self.assertEqual(open_.call_count,1)

    @patch('pls.time.sleep')
    def test_cache_tamper_fails(self,sleep):
        self.adapter.request(pls.ENDPOINT,self.body)
        path=next(self.adapter.cache.glob('*.json'))
        obj=json.loads(path.read_text());obj['response']={'changed':1};path.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError,'mismatch'):self.adapter.request(pls.ENDPOINT,self.body)

if __name__=='__main__':unittest.main()
