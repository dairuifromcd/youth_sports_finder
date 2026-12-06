"""Actual approved inputs, offline reproducibility and conservative identity faults."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/v2'))
import combine

ROOT = combine.ROOT


class CombinedTests(unittest.TestCase):
    def setUp(self):
        (ROOT / 'output').mkdir(exist_ok=True)
        self.config, self.all_pilots = combine.load_inputs()
        self.pilots = self.all_pilots[:2]  # Keep original two-input regression unchanged.

    def test_three_association_integrity(self):
        config, legacy = combine.load_inputs(combine.LEGACY_CONFIG)
        self.assertEqual(self.config['inputs'][:3], config['inputs'])
        self.assertEqual(self.all_pilots[:3], legacy)
        output = combine.combine(legacy)
        s = output['summary.json']
        self.assertEqual((s['associationCount'],s['clubCount'],s['confirmedRelationships'],s['mappedVenues']), (3,24,21,16))
        combine.validate(output['pilot.json'])
        for source in legacy:
            for group in combine.GROUPS:
                for row in source.get(group, []):
                    self.assertIn(row, output['pilot.json'][group])

    def test_fourth_snapshot_preserves_legacy_rows_and_adds_only_licensed_points(self):
        _, legacy = combine.load_inputs(combine.LEGACY_CONFIG)
        original = combine.combine(legacy)
        full = combine.combine(self.all_pilots)
        logan = self.all_pilots[3]
        self.assertEqual((len(logan['clubs']), len(logan['clubVenues']), len(logan['venues'])), (8, 12, 7))
        self.assertEqual(sum(len(club['officialEntries']) for club in logan['clubs']), 16)
        for group in combine.GROUPS:
            for row in original['pilot.json'][group]:
                self.assertIn(row, full['pilot.json'][group])
        for feature in original['venues.geojson']['features']:
            self.assertIn(feature, full['venues.geojson']['features'])
        full_summary = full['summary.json']
        self.assertEqual((full_summary['clubsWithConfirmedTraining'], full_summary['venueEntities']), (17, 35))
        logan_points = sum(venue['coordinates'] is not None for venue in logan['venues'])
        self.assertGreaterEqual(logan_points, 3)
        self.assertLessEqual(logan_points, 7)
        self.assertEqual(full_summary['mappedVenues'], 16 + logan_points)

    def test_real_counts_references_and_sources_preserved(self):
        output = combine.combine(self.pilots)
        p, s = output['pilot.json'], output['summary.json']
        self.assertEqual((s['associationCount'], s['clubCount'], s['confirmedRelationships'], s['mappedVenues'], s['mapMarkerCount']), (2, 16, 17, 14, 14))
        self.assertEqual((s['venueRecords'], s['venueEntities'], s['uniqueTrainingVenues']), (21, 21, 15))
        combine.validate(p)
        for group in combine.GROUPS:
            self.assertEqual({r['id'] for r in p[group]}, {r['id'] for source in self.pilots for r in source.get(group, [])})
            for source in self.pilots:
                for row in source.get(group, []):
                    self.assertIn(row, p[group])

    def test_unresolved_historical_and_not_investigated(self):
        output = combine.combine(self.pilots)
        p = output['pilot.json']
        mapped = {f['id'] for f in output['venues.geojson']['features']}
        nudgee = next(v for v in p['venues'] if v['name'] == 'Nudgee College')
        self.assertIsNone(nudgee['coordinates'])
        self.assertNotIn(nudgee['id'], mapped)
        self.assertTrue(any(combine.active(r) and r['venueId'] == nudgee['id'] for r in p['clubVenues']))
        for r in p['clubVenues']:
            if r['evidenceStatus'] == 'historical':
                self.assertNotIn(r['venueId'], mapped)
        self.assertEqual(sum(c.get('trainingInvestigationStatus') == 'not_investigated' for c in p['clubs']), 5)

    def test_public_minimization_licence_and_no_timetables(self):
        output = combine.combine(self.pilots)
        text = combine.encoded(output).decode()
        for forbidden in ('inputManifest', 'sourceFailures', 'pipelineSha256', 'contentHash', 'bodyHash', 'sourceRegistry', 'rawHtml', 'trainingDays', 'schedule', 'sessionTime', '@gmail', '@hotmail'):
            self.assertNotIn('"' + forbidden + '"', text)
        for f in output['venues.geojson']['features']:
            self.assertTrue(f['properties']['attribution'])
            self.assertTrue(f['properties']['licenceUrl'].startswith('https://'))

    def synthetic_pair(self):
        pilots = copy.deepcopy(self.pilots)
        a = next(v for v in pilots[0]['venues'] if v.get('coordinates'))
        b = next(v for v in pilots[1]['venues'] if v.get('coordinates'))
        return pilots, a, b

    def test_same_coordinate_is_not_physical_identity(self):
        pilots, a, b = self.synthetic_pair()
        b['coordinates'] = copy.deepcopy(a['coordinates'])
        output = combine.combine(pilots)
        self.assertEqual(output['summary.json']['venueEntities'], 21)
        self.assertEqual(output['summary.json']['mappedVenues'], 14)
        self.assertEqual(output['summary.json']['mapMarkerCount'], 13)

    def test_ambiguous_name_or_address_retained_and_reported(self):
        pilots, a, b = self.synthetic_pair()
        b['name'] = a['name']
        output = combine.combine(pilots)
        self.assertEqual(output['summary.json']['venueEntities'], 21)
        self.assertTrue(output['summary.json']['identityConflicts'])
        with self.assertRaises(ValueError):
            combine.combine(pilots, [{'canonicalVenueId': a['id'], 'aliasVenueId': b['id']}])

    def test_reviewed_exact_physical_match_only(self):
        pilots, a, b = self.synthetic_pair()
        b.update({k: copy.deepcopy(a[k]) for k in ('name', 'address', 'coordinates', 'addressSourceUrl')})
        match = {'canonicalVenueId': a['id'], 'aliasVenueId': b['id'], 'sourceUrl': a['addressSourceUrl'], 'checkedAt': '2026-11-16'}
        output = combine.combine(pilots, [match])
        self.assertEqual(output['summary.json']['venueEntities'], 20)
        self.assertEqual(output['summary.json']['confirmedRelationships'], 17)
        self.assertTrue(any(r['venueId'] == a['id'] and r['clubId'] in {c['id'] for c in pilots[1]['clubs']} for r in output['pilot.json']['clubVenues']))
        self.assertEqual(output['summary.json']['venueMatches'][0]['aliasVenue'], b)
        self.assertEqual(output['summary.json']['venueMatches'][0]['canonicalVenue'], a)
        with self.assertRaisesRegex(ValueError, 'metadata'):
            combine.combine(pilots, [{**match, 'rawHtml': 'private content'}])

    def test_collision_broken_reference_and_duplicate_relation_rejected(self):
        for mode in ('id', 'reference', 'relation', 'privacy', 'coordinates'):
            pilots = copy.deepcopy(self.pilots)
            if mode == 'id':
                pilots[1]['clubs'][0]['id'] = pilots[0]['clubs'][0]['id']
            elif mode == 'reference':
                pilots[1]['clubVenues'][0]['clubId'] = 'missing'
            elif mode == 'relation':
                row = copy.deepcopy(pilots[1]['clubVenues'][0]); row['id'] = 'new-duplicate'; pilots[1]['clubVenues'].append(row)
            elif mode == 'privacy':
                pilots[1]['clubs'][0]['email'] = 'private@example.com'
            else:
                next(v for v in pilots[1]['venues'] if v.get('coordinates'))['coordinates']['licence'] = ''
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                combine.combine(pilots)

    def test_deterministic_two_rebuilds_and_failure_retains_entire_output(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'output') as folder:
            path = Path(folder); out = path / 'combined'
            combine.generate(output=out)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            combine.generate(output=out)
            self.assertEqual(before, {p.name: p.read_bytes() for p in out.iterdir()})
            for fault in ('missing', 'checksum', 'identity', 'provenance'):
                config = copy.deepcopy(self.config)
                item = config['inputs'][1]
                if fault == 'missing': item['path'] = 'missing.json'
                if fault == 'checksum': item['sha256'] = 'bad'
                if fault == 'identity': item['associationId'] = 'wrong'
                if fault == 'provenance': item['provenanceSha256'] = 'bad'
                cfg = path / 'bad.json'; cfg.write_bytes(combine.encoded(config))
                with self.subTest(fault=fault), self.assertRaises((OSError, ValueError)):
                    combine.generate(cfg, out)
                self.assertEqual(before, {p.name: p.read_bytes() for p in out.iterdir()})

    def test_fresh_offline_checkout_needs_only_versioned_inputs(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'output') as folder:
            checkout = Path(folder)
            for item in self.config['inputs']:
                for key in ('path', 'provenancePath'):
                    if item.get(key):
                        target = checkout / item[key]; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes((ROOT / item[key]).read_bytes())
            config = checkout / 'associations.json'; config.write_bytes(combine.DEFAULT_CONFIG.read_bytes())
            with patch.object(combine, 'ROOT', checkout):
                combine.generate(config, checkout / 'combined')
            actual = {p.name: p.read_bytes() for p in (checkout / 'combined').iterdir()}
            expected = {name: combine.encoded(value) for name, value in combine.combine(self.all_pilots).items()}
            self.assertEqual(actual, expected)

    def test_unrelated_output_directory_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'output') as folder:
            out = Path(folder) / 'unrelated'; out.mkdir(); (out / 'important.txt').write_text('keep')
            with self.assertRaisesRegex(ValueError, 'unrelated'):
                combine.generate(output=out)
            self.assertEqual((out / 'important.txt').read_text(), 'keep')

    def test_recursive_projection_rejects_extra_fields_and_invalid_types(self):
        for fault in ('crs_key', 'crs_values', 'nested_summary', 'summary_values', 'bad_date'):
            pilot = copy.deepcopy(self.all_pilots[0])
            point = next(v['coordinates'] for v in pilot['venues'] if (v.get('coordinates') or {}).get('crsProvenance'))
            if fault == 'crs_key':
                point['crsProvenance']['unexpected'] = 'private'
            elif fault == 'crs_values':
                point['crsProvenance']['verificationSources'].append({'unexpected': 'private'})
            elif fault == 'nested_summary':
                next(iter(pilot['summary']['sourceCoverage'].values()))['unexpected'] = 1
            elif fault == 'summary_values':
                pilot['summary']['limitations'].append({'unexpected': 'private'})
            elif fault == 'bad_date':
                pilot['clubVenues'][0]['checkedAt'] = '2026-02-30T10:00:00+00:00'
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                combine.validate(pilot)

    def test_modified_snapshot_and_updated_pins_fail_closed(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'output') as folder:
            checkout = Path(folder)
            for item in self.config['inputs']:
                for key in ('path', 'provenancePath'):
                    if key in item:
                        target = checkout / item[key]
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes((ROOT / item[key]).read_bytes())
            approved = checkout / 'associations.json'
            approved.write_bytes(combine.DEFAULT_CONFIG.read_bytes())
            custom = checkout / 'custom.json'
            output = checkout / 'isolated'
            with patch.object(combine, 'ROOT', checkout):
                combine.generate(approved, output)
                before = {p.name: p.read_bytes() for p in output.iterdir()}
                config = copy.deepcopy(self.config)
                config['venueMatches'] = [{'canonicalVenueId': 'one', 'aliasVenueId': 'two'}]
                custom.write_bytes(combine.encoded(config))
                with self.assertRaisesRegex(ValueError, 'Unapproved combined configuration'):
                    combine.generate(custom, output)
                changed = self.config['inputs'][3]
                provenance = checkout / changed['provenancePath']
                original_provenance = provenance.read_bytes()
                provenance.write_bytes(original_provenance + b'\n')
                with self.assertRaisesRegex(ValueError, 'Snapshot provenance mismatch'):
                    combine.generate(approved, output)
                provenance.write_bytes(original_provenance)
                snapshot = checkout / changed['path']
                snapshot.write_bytes(snapshot.read_bytes() + b'\n')
                with self.assertRaisesRegex(ValueError, 'Input checksum mismatch'):
                    combine.generate(approved, output)
                config = copy.deepcopy(self.config)
                config['inputs'][3]['sha256'] = hashlib.sha256(snapshot.read_bytes()).hexdigest()
                custom.write_bytes(combine.encoded(config))
                with self.assertRaisesRegex(ValueError, 'Unapproved combined configuration'):
                    combine.generate(custom, output)
                self.assertEqual(before, {p.name: p.read_bytes() for p in output.iterdir()})

    def test_combined_outputs_equal_committed_fixtures(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'output') as folder:
            builds = [Path(folder) / name for name in ('first', 'second')]
            for output in builds:
                summary = combine.generate(output=output)
                for name in ('pilot.json', 'review.json', 'summary.json', 'venues.geojson'):
                    self.assertEqual((output / name).read_bytes(), (combine.OUTPUT / name).read_bytes())
                keys = ('associationCount', 'clubCount', 'relationshipCount', 'confirmedRelationships',
                        'uniqueTrainingVenues', 'mappedVenues', 'mapMarkerCount')
                mapped = 16 + sum(venue['coordinates'] is not None for venue in self.all_pilots[3]['venues'])
                self.assertEqual(tuple(summary[k] for k in keys), (4, 32, 53, 33, 26, mapped, mapped))

    def test_swap_failure_restores_previous_snapshot(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'output') as folder:
            out = Path(folder) / 'combined'; combine.generate(output=out)
            before = {p.name: p.read_bytes() for p in out.iterdir()}
            replace = combine.os.replace
            def fail_stage(source, dest):
                if Path(source).name.startswith('.combined-stage-'):
                    raise OSError('synthetic replacement failure')
                replace(source, dest)
            with patch.object(combine.os, 'replace', side_effect=fail_stage), self.assertRaises(OSError):
                combine.generate(output=out)
            self.assertEqual(before, {p.name: p.read_bytes() for p in out.iterdir()})


if __name__ == '__main__':
    unittest.main()
