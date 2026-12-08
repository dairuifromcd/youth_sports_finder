import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'scripts/admin'), str(ROOT / 'scripts/v2')]
import combine
import overrides


def empty_snapshot():
    return {**{group: [] for group in combine.GROUPS}, 'summary': {'checkedAt': '2026-12-01'}}


def candidate(group, id_, **fields):
    return {'group': group, 'id': id_, 'action': 'upsert', 'value': fields}


class OverrideTests(unittest.TestCase):
    def setUp(self):
        self.baseline = empty_snapshot()
        self.operations = []

    def edit(self, group, id_, action='upsert', **fields):
        operation = overrides.change(self.baseline, self.operations, {
            'group': group, 'id': id_, 'action': action, 'value': fields,
            'reason': 'Private fixture verification detail', 'checkedAt': '2026-12-02',
        })
        self.operations.append(operation)
        return operation

    def test_owner_verified_data_maps_without_public_evidence_or_private_notes(self):
        self.edit('associations', 'a', name='Fixture Association')
        self.edit('clubs', 'c', associationId='a', name='Fixture Club', youthVerified=False)
        self.edit('venues', 'v', name='Fixture Courts', address='12 Example Street', coordinates={
            'longitude': 153, 'latitude': -27, 'precision': 'property',
        })
        with self.assertRaisesRegex(ValueError, 'youth eligibility'):
            self.edit('clubVenues', 'r', clubId='c', venueId='v')
        self.edit('clubs', 'c', youthVerified=True)
        self.edit('clubVenues', 'r', clubId='c', venueId='v')
        outputs = overrides.project(overrides.merge(self.baseline, self.operations)[0])
        self.assertEqual(outputs['summary.json']['mapMarkerCount'], 1)
        self.assertNotIn('Private fixture verification detail', repr(outputs))
        self.assertEqual(outputs['pilot.json']['clubVenues'][0]['ownerVerified']['type'], 'owner_verified')

    def test_tombstone_survives_alternate_id_and_keeps_shared_venue(self):
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('associations', 'a', name='Fixture Association', sourceUrl='https://example.org', checkedAt='2026-12-01'),
            candidate('clubs', 'c1', associationId='a', name='Fixture Club 1', sourceUrl='https://example.org/c1', checkedAt='2026-12-01'),
            candidate('clubs', 'c2', associationId='a', name='Fixture Club 2', sourceUrl='https://example.org/c2', checkedAt='2026-12-01'),
            candidate('venues', 'v', name='Fixture Courts', address='12 Example Street'),
            *[candidate('clubVenues', f'r{i}', clubId=f'c{i}', venueId='v', activityType='regular_team_training',
                        evidenceStatus='confirmed_regular', sourceUrl=f'https://example.org/c{i}', checkedAt='2026-12-01')
              for i in (1, 2)],
        ])
        deletion = self.edit('clubVenues', 'r1', action='delete')
        value = next(row for row in self.baseline['clubVenues'] if row['id'] == 'r1').copy()
        del value['id']
        self.baseline = overrides.apply_candidates(self.baseline, [candidate('clubVenues', 'alternate', **value)])
        effective, conflicts = overrides.merge(self.baseline, self.operations)
        self.assertEqual([row['id'] for row in effective['clubVenues']], ['r2'])
        self.assertEqual([venue['id'] for venue in effective['venues']], ['v'])
        self.assertTrue(conflicts)
        history = overrides.revise(self.operations, {'id': deletion['operation_id'], 'action': 'undo'})
        effective, _ = overrides.merge(self.baseline, history)
        self.assertEqual({row['id'] for row in effective['clubVenues']}, {'r1', 'r2'})
        self.assertEqual(history[0]['status'], 'undone')

    def test_release_restores_automated_field_but_keeps_other_protection(self):
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('associations', 'a', name='Fixture Association', sourceUrl='https://example.org', checkedAt='2026-12-01'),
            candidate('clubs', 'c', associationId='a', name='Initial name', sourceUrl='https://example.org/c', checkedAt='2026-12-01'),
        ])
        self.edit('clubs', 'c', name='Owner name', youthVerified=True)
        operation = self.edit('clubs', 'c', name='Revised owner name')
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('clubs', 'c', name='Automated name', trainingInvestigationStatus='updated')
        ])
        effective, conflicts = overrides.merge(self.baseline, self.operations)
        self.assertEqual(effective['clubs'][0]['name'], 'Revised owner name')
        self.assertEqual(effective['clubs'][0]['trainingInvestigationStatus'], 'updated')
        self.assertTrue(any(conflict['field'] == 'name' for conflict in conflicts))
        history = overrides.revise(self.operations, {'id': operation['operation_id'], 'action': 'release', 'fields': ['name']})
        club = overrides.merge(self.baseline, history)[0]['clubs'][0]
        self.assertEqual(club['name'], 'Automated name')
        self.assertTrue(club['youthVerified'])
        self.assertIn('name', history[0]['originalFields'])

    def test_manual_official_link_removal_keeps_unrelated_new_automated_links(self):
        existing = {'type': 'website', 'url': 'https://example.com/old'}
        unrelated = {'type': 'website', 'url': 'https://example.com/new'}
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('associations', 'a', name='Fixture Association', sourceUrl='https://example.org', checkedAt='2026-12-01'),
            candidate('clubs', 'c', associationId='a', name='Fixture Club', sourceUrl='https://example.org/c',
                      checkedAt='2026-12-01', officialEntries=[existing]),
        ])
        self.edit('clubs', 'c', officialEntries=[])
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('clubs', 'c', officialEntries=[existing, unrelated]),
        ])
        self.assertEqual(overrides.merge(self.baseline, self.operations)[0]['clubs'][0]['officialEntries'], [unrelated])

    def test_unknown_automated_youth_status_cannot_support_owner_training(self):
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('associations', 'a', name='Fixture Association', sourceUrl='https://example.org', checkedAt='2026-12-01'),
            candidate('clubs', 'c', associationId='a', name='Fixture Club', sourceUrl='https://example.org/c',
                      checkedAt='2026-12-01', eligibilityNote='Junior eligibility has not been verified'),
        ])
        self.edit('venues', 'v', name='Fixture Courts', address='12 Example Street')
        with self.assertRaisesRegex(ValueError, 'youth eligibility'):
            self.edit('clubVenues', 'r', clubId='c', venueId='v')

    def test_nested_contact_and_ambiguous_club_alias_are_rejected(self):
        self.baseline = overrides.apply_candidates(self.baseline, [
            candidate('associations', 'a', name='Fixture Association', sourceUrl='https://example.org', checkedAt='2026-12-01'),
            candidate('clubs', 'c', associationId='a', name='Fixture Club', sourceUrl='https://example.org/c',
                      website='https://club.example.org/', checkedAt='2026-12-01'),
        ])
        with self.assertRaisesRegex(ValueError, 'Personal contact'):
            self.edit('clubs', 'c', officialEntries=[
                {'type': 'website', 'url': 'https://example.org/?person=fixture%40example.org'}
            ])
        with self.assertRaisesRegex(ValueError, 'shared official URL'):
            overrides.apply_candidates(self.baseline, [
                candidate('clubs', 'another', associationId='a', name='Different Club', sourceUrl='https://example.org/another',
                          website='https://club.example.org/', checkedAt='2026-12-01'),
            ])
