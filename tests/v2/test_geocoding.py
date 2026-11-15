"""Synthetic negative/positive checks; never evidence of real coordinates."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('verified_geocoding', ROOT/'scripts/v2/geocoding.py')
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class Fetcher:
    def __init__(self, sources):
        self.sources, self.calls = sources, []

    def get(self, url):
        self.calls.append(url)
        return self.sources[url]


class Geocoder:
    def __init__(self, result=(None, 'unmatched')):
        self.result, self.calls = result, []

    def match(self, address):
        self.calls.append(address)
        return copy.deepcopy(self.result)


class VerifiedGeocodingTests(unittest.TestCase):
    def setUp(self):
        self.venue = {'id': 'venue-test', 'name': 'Example Junior Campus', 'address': 'old address',
                      'coordinates': {'longitude': 153, 'latitude': -27.5}}
        self.address = '10 Example Road, Example QLD 4111'
        self.record = {
            'version': 1, 'venueId': 'venue-test', 'venueName': 'Example Junior Campus',
            'address': self.address, 'suburb': 'Example', 'state': 'QLD', 'postcode': '4111',
            'addressUrl': 'https://school.example/contact', 'addressSha256': 'test-address-hash',
            'identityTerms': ['Example College', 'Junior Campus (P-6)'],
            'addressParts': ['10 Example Road', 'Example', 'QLD', '4111'],
            'acceptedRawAddresses': ['Example College Primary (full address unresolved)',
                                     '8 Example Road, Example QLD 4111'],
            'resolutionReason': 'Synthetic reviewed address correction; not real evidence',
            'coordinateUrl': 'https://government.example/query?centre_code=TEST',
            'centreCode': 'TEST', 'apiNames': ['Example College Junior Campus'],
            'sourceType': 'official_school_campus', 'source': 'Synthetic official source',
            'precision': 'school_campus', 'attribution': 'Synthetic government attribution',
            'licence': 'CC BY 4.0', 'licenceUrl': 'https://creativecommons.org/licenses/by/4.0/',
            'campus': 'Junior (P-6)',
        }
        self.point = {'features': [{'attributes': {'centre_code': 'TEST', 'centre_name': 'Example College Junior Campus',
                                                'data_currency': '2026-01-01'},
                                   'geometry': {'x': 153.02, 'y': -27.5}}],
                      'spatialReference': {'wkid': 4326}}
        self.sources = {
            self.record['addressUrl']: {'url': self.record['addressUrl'], 'sha256': 'test-address-hash',
                                       'checkedAt': '2026-01-01', 'html': '<h1>Example College</h1><p>Junior Campus (P-6)</p><p>' + self.address + '</p>'},
            self.record['coordinateUrl']: {'url': self.record['coordinateUrl'], 'sha256': 'test-point-hash',
                                          'checkedAt': '2026-01-02', 'html': json.dumps(self.point)},
        }
        self.fetch = Fetcher(self.sources)
        self.geocoder = Geocoder()

    def run_resolve(self, raw=None):
        return g.resolve(self.venue, raw or [self.address], self.fetch, self.geocoder, [self.record])

    def update_point(self):
        self.sources[self.record['coordinateUrl']]['html'] = json.dumps(self.point)

    def test_existing_reliable_coordinate_sources_never_call_pls(self):
        class RejectPLS:
            def match(self, record):
                raise AssertionError('Existing reliable coordinates must not call PLS')
        self.run_resolve()
        expected = copy.deepcopy(self.venue['coordinates'])
        self.record['plsVerification'] = {'lot': '1', 'plan': 'SP123'}
        g.resolve(self.venue, [self.address], self.fetch, self.geocoder, [self.record], RejectPLS())
        self.assertEqual(self.venue['coordinates'], expected)
        self.polygon_fixture()
        self.run_resolve()
        expected = copy.deepcopy(self.venue['coordinates'])
        g.resolve(self.venue, [self.address], self.fetch, self.geocoder, [self.record], RejectPLS())
        self.assertEqual(self.venue['coordinates'], expected)

    def test_pls_failure_keeps_verified_address_without_marker(self):
        class FailPLS:
            def match(self, record):
                raise ValueError('PLS API access failure: synthetic network failure')
        del self.record['coordinateUrl']
        self.record['plsVerification'] = {'lot': '1', 'plan': 'SP123'}
        with self.assertRaisesRegex(ValueError, 'access failure'):
            g.resolve(self.venue, [self.address], self.fetch, self.geocoder, [self.record], FailPLS())
        self.assertIsNone(self.venue['coordinates'])
        self.assertEqual(self.venue['address'], self.address)
        self.assertEqual(self.venue['geocodingStatus'], 'coordinate_unresolved')

    def test_school_identity_address_and_provenance(self):
        resolution = self.run_resolve()
        point = self.venue['coordinates']
        self.assertEqual(point['sourceType'], 'official_school_campus')
        self.assertEqual(point['precision'], 'school_campus')
        self.assertEqual(point['centreCode'], 'TEST')
        self.assertEqual(point['checkedAt'], '2026-01-02')
        self.assertEqual(point['dataCurrency'], '2026-01-01')
        self.assertEqual(point['verificationStatus'], 'verified')
        self.assertEqual(point['matchedAddress'], self.address)
        self.assertEqual(point['licence'], 'CC BY 4.0')
        self.assertEqual(resolution['contentHash'], 'test-address-hash')
        self.assertEqual(self.geocoder.calls, [self.address])

    def test_verified_address_survives_missing_coordinate_source(self):
        self.record.pop('coordinateUrl')
        self.record['coordinateUnavailableReason'] = 'Synthetic unavailable sports point source'
        self.run_resolve()
        self.assertEqual(self.venue['address'], self.address)
        self.assertIsNone(self.venue['coordinates'])
        self.assertEqual(self.venue['geocodingStatus'], 'coordinate_unresolved')
        self.assertIn('unavailable', self.venue['geocodingNote'])

    def test_exact_reviewed_correction_and_unresolved_alias_accepted(self):
        for raw in self.record['acceptedRawAddresses']:
            self.run_resolve([raw])
            self.assertEqual(self.venue['address'], self.address)
        self.run_resolve(['10 Example Rd, Example Queensland 4111'])

    def test_unknown_numeric_conflict_rejected_before_gnaf(self):
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.run_resolve(['12 Example Road, Example QLD 4111'])
        self.assertEqual(self.geocoder.calls, [])
        self.assertIsNone(self.venue['coordinates'])

    def test_unknown_non_numeric_address_rejected(self):
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.run_resolve(['Different Campus Primary'])

    def test_address_hash_change_degrades_instead_of_reusing_point(self):
        self.sources[self.record['addressUrl']]['sha256'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'content changed'):
            self.run_resolve()
        self.assertIsNone(self.venue['coordinates'])
        self.assertEqual(self.geocoder.calls, [])

    def test_wrong_campus_contact_rejected(self):
        self.sources[self.record['addressUrl']]['html'] = '<h1>Example College</h1><p>Secondary Campus</p>' + self.address
        with self.assertRaisesRegex(ValueError, 'campus physical address'):
            self.run_resolve()

    def test_script_only_identity_is_not_official_visible_evidence(self):
        self.sources[self.record['addressUrl']]['html'] = '<script>Example College Junior Campus (P-6) ' + self.address + '</script>'
        with self.assertRaises(ValueError):
            self.run_resolve()

    def test_code_and_name_both_required(self):
        for field, value in [('centre_code', 'WRONG'), ('centre_name', 'Example College Secondary Campus')]:
            attrs = self.point['features'][0]['attributes']
            previous = attrs[field]
            attrs[field] = value
            self.update_point()
            with self.assertRaisesRegex(ValueError, 'centre code/name'):
                self.run_resolve()
            attrs[field] = previous

    def test_multiple_campuses_are_ambiguous(self):
        self.point['features'].append(copy.deepcopy(self.point['features'][0]))
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            self.run_resolve()

    def test_missing_nonfinite_and_wrong_crs_points_rejected(self):
        for value in [None, float('nan'), float('inf'), True, 0, 155]:
            self.point['features'][0]['geometry']['x'] = value
            self.update_point()
            with self.assertRaisesRegex(ValueError, 'finite Queensland'):
                self.run_resolve()
        self.point['features'][0]['geometry']['x'] = 153.02
        self.point['spatialReference']['wkid'] = 3857
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'WGS84'):
            self.run_resolve()

    def test_polygon_cannot_be_silently_replaced_by_centroid(self):
        self.point['features'][0]['geometry'] = {'rings': [[[153, -27.5], [153.1, -27.6], [153, -27.5]]]}
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'finite Queensland'):
            self.run_resolve()

    def test_gnaf_ambiguity_prevents_fallback(self):
        self.geocoder.result = (None, 'ambiguous')
        with self.assertRaisesRegex(ValueError, 'multiple point candidates'):
            self.run_resolve()
        self.assertNotIn(self.record['coordinateUrl'], self.fetch.calls)
        self.assertIsNone(self.venue['coordinates'])
        self.assertEqual(self.venue['geocodingStatus'], 'ambiguous')

    def test_real_gnaf_metadata_required_and_prioritized(self):
        point = {'longitude': 153.03, 'latitude': -27.51, 'source': 'G-NAF', 'sourceUrl': 'https://data.example/gnaf',
                 'gnafPid': 'SYNTHETIC-TEST', 'release': 'synthetic-only'}
        self.geocoder.result = (point, 'matched')
        self.run_resolve()
        self.assertEqual(self.venue['coordinates']['sourceType'], 'gnaf_property')
        self.assertNotIn(self.record['coordinateUrl'], self.fetch.calls)
        del point['gnafPid']
        with self.assertRaisesRegex(ValueError, 'PID/release'):
            self.run_resolve()

    def test_optional_coordinate_hash_rejects_changed_snapshot(self):
        self.record['coordinateSha256'] = 'original-point-hash'
        with self.assertRaisesRegex(ValueError, 'content changed'):
            self.run_resolve()

    def test_invalid_record_or_duplicate_venue_record_rejected(self):
        for field, value in [('version', 2), ('venueName', 'Different School'), ('postcode', '9999')]:
            prior = self.record[field]
            self.record[field] = value
            with self.assertRaises(ValueError):
                self.run_resolve()
            self.record[field] = prior
        with self.assertRaisesRegex(ValueError, 'unique'):
            g.resolve(self.venue, [self.address], self.fetch, self.geocoder, [self.record, self.record])

    def test_provenance_and_precision_cannot_be_missing_or_mislabelled(self):
        for field, value in [('licence', ''), ('attribution', ''), ('precision', 'hall_entrance'),
                             ('sourceType', 'Google Maps')]:
            prior = self.record[field]
            self.record[field] = value
            with self.assertRaises(ValueError):
                self.run_resolve()
            self.record[field] = prior

    def test_official_sports_point_requires_exact_selector(self):
        self.record.update(sourceType='official_sports_venue', precision='sports_venue',
                           identityFields={'VENUE': ['Example Sports Complex'], 'ID': ['123']})
        self.point['features'][0]['attributes'] = {'VENUE': 'Example Sports Complex', 'ID': 123}
        self.update_point()
        self.run_resolve()
        self.assertEqual(self.venue['coordinates']['sourceType'], 'official_sports_venue')
        self.assertNotIn('centreCode', self.venue['coordinates'])
        self.point['features'][0]['attributes']['ID'] = 124
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'Sports venue coordinate identity'):
            self.run_resolve()

    def test_same_cached_inputs_produce_same_resolution(self):
        self.run_resolve()
        first = copy.deepcopy(self.venue)
        self.run_resolve()
        self.assertEqual(self.venue, first)

    def test_unnumbered_official_school_street_skips_gnaf(self):
        address = 'Example Road, Example QLD 4111'
        self.record.update(address=address, addressParts=[address])
        self.sources[self.record['addressUrl']]['html'] = '<h1>Example College</h1><p>Junior Campus (P-6)</p><p>' + address + '</p>'
        g.resolve(self.venue, [address], self.fetch, self.geocoder, [self.record])
        self.assertEqual(self.geocoder.calls, [])
        self.assertEqual(self.venue['gnafStatus'], 'incomplete_address')
        self.assertEqual(self.venue['coordinates']['precision'], 'school_campus')
        self.assertEqual(self.venue['coordinates']['matchedAddress'], address)

    def test_unnumbered_sports_and_postal_school_addresses_rejected(self):
        self.record['address'] = 'Example Road, Example QLD 4111'
        self.record['sourceType'] = 'official_sports_venue'
        with self.assertRaisesRegex(ValueError, 'physical street number'):
            self.run_resolve()
        self.record['sourceType'] = 'official_school_campus'
        for address in ('PO Box 10, Example QLD 4111', 'Example Campus, Example QLD 4111',
                        'PO Box 10 Example Road, Example QLD 4111'):
            self.record['address'] = address
            with self.assertRaisesRegex(ValueError, 'official physical street address'):
                self.run_resolve()

    def test_supporting_sources_are_hash_bound_and_required(self):
        url = 'https://school.example/campus-map'
        self.record['supportingSources'] = [{'url': url, 'sha256': 'support-hash',
                                            'terms': ['Example College', 'Colwyn Street side of school']}]
        self.sources[url] = {'url': url, 'sha256': 'support-hash', 'checkedAt': '2026-01-03',
                             'html': '<h1>Example College</h1><p>Colwyn Street side of school</p>'}
        resolution = self.run_resolve()
        self.assertEqual(resolution['supportingSources'], [{'sourceUrl': url, 'contentHash': 'support-hash',
                                                           'checkedAt': '2026-01-03'}])
        self.sources[url]['sha256'] = 'changed-support'
        with self.assertRaisesRegex(ValueError, 'content changed'):
            self.run_resolve()
        self.assertIsNone(self.venue['coordinates'])
        self.sources[url]['sha256'] = 'support-hash'
        self.sources[url]['html'] = '<p>Different School</p>'
        with self.assertRaisesRegex(ValueError, 'Supporting source'):
            self.run_resolve()

    def polygon_fixture(self):
        self.record.update(sourceType='verified_open_geospatial_fallback', precision='property',
                           coordinateFormat='arcgis_polygon',
                           identityFields={'name': ['Synthetic Sports Complex'], 'feature_type': ['Sporting Complex'],
                                           'pfi': ['SYNTHETIC-123']})
        self.point = {'geometryType': 'esriGeometryPolygon', 'spatialReference': {'wkid': 4326},
                      'features': [{'attributes': {'name': 'Synthetic Sports Complex',
                                                  'feature_type': 'Sporting Complex', 'pfi': 'SYNTHETIC-123'},
                                    'geometry': {'rings': [[[153, -27.5], [153.01, -27.5],
                                                            [153.01, -27.51], [153, -27.51], [153, -27.5]]]}}]}
        self.update_point()

    def test_official_polygon_centroid_preserves_property_provenance(self):
        self.polygon_fixture()
        self.run_resolve()
        point = self.venue['coordinates']
        self.assertAlmostEqual(point['longitude'], 153.005)
        self.assertAlmostEqual(point['latitude'], -27.505)
        self.assertEqual(point['coordinateMethod'], 'verified_polygon_centroid')
        self.assertEqual(point['featureId'], 'SYNTHETIC-123')
        self.assertEqual(point['sourceType'], 'verified_open_geospatial_fallback')
        self.assertEqual(point['precision'], 'property')
        self.assertEqual(point['licence'], 'CC BY 4.0')

    def test_ring_area_centroid_is_not_bbox_centre(self):
        self.polygon_fixture()
        # Right triangle: actual area centroid is 1/3 of each leg.
        self.point['features'][0]['geometry']['rings'] = [[[153, -27.5], [153.03, -27.5],
                                                         [153, -27.53], [153, -27.5]]]
        self.update_point()
        self.run_resolve()
        self.assertAlmostEqual(self.venue['coordinates']['longitude'], 153.01)
        self.assertAlmostEqual(self.venue['coordinates']['latitude'], -27.51)

    def test_polygon_exact_name_type_and_stable_identity_required(self):
        for key, wrong in [('pfi', 'SYNTHETIC-999'), ('name', 'Different Sports Complex'), ('feature_type', 'Swimming Pool')]:
            self.polygon_fixture()
            self.point['features'][0]['attributes'][key] = wrong
            self.update_point()
            with self.assertRaisesRegex(ValueError, 'identity mismatch'):
                self.run_resolve()
        self.polygon_fixture()
        del self.record['identityFields']['pfi']
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            self.run_resolve()

    def test_polygon_ambiguity_truncation_and_wrong_crs_rejected(self):
        self.polygon_fixture()
        self.point['features'].append(copy.deepcopy(self.point['features'][0]))
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            self.run_resolve()
        self.polygon_fixture()
        self.point['exceededTransferLimit'] = True
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.run_resolve()
        self.polygon_fixture()
        self.point['spatialReference']['wkid'] = 3857
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'WGS84'):
            self.run_resolve()

    def test_unclosed_degenerate_self_intersecting_and_holed_polygon_rejected(self):
        cases = [
            [[153, -27.5], [153.01, -27.5], [153.01, -27.51]],
            [[153, -27.5], [153.01, -27.5], [153.02, -27.5], [153, -27.5]],
            [[153, -27.5], [153.01, -27.51], [153.01, -27.5], [153, -27.51], [153, -27.5]],
        ]
        for ring in cases:
            self.polygon_fixture()
            self.point['features'][0]['geometry']['rings'] = [ring]
            self.update_point()
            with self.assertRaises(ValueError):
                self.run_resolve()
        self.polygon_fixture()
        rings = self.point['features'][0]['geometry']['rings']
        rings.append(copy.deepcopy(rings[0]))
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'holes/multiple rings'):
            self.run_resolve()

    def test_concave_ring_centroid_outside_property_rejected(self):
        self.polygon_fixture()
        # U-shaped polygon's area centroid falls in its open cutout.
        offsets = [(0, 0), (3, 0), (3, 3), (2, 3), (2, 1), (1, 1), (1, 3), (0, 3), (0, 0)]
        self.point['features'][0]['geometry']['rings'] = [[[153 + x * .001, -27.5 + y * .001] for x, y in offsets]]
        self.update_point()
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.run_resolve()

    def test_derived_polygon_point_cannot_be_labelled_official_or_entrance(self):
        self.polygon_fixture()
        self.record.update(sourceType='official_sports_venue', precision='sports_venue')
        with self.assertRaisesRegex(ValueError, 'property fallback'):
            self.run_resolve()


if __name__ == '__main__':
    unittest.main()
