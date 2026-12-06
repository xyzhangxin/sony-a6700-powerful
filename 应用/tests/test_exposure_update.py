"""Exposure revision 2 uses the common planner and synthetic sector bytes."""
from copy import deepcopy
import hashlib
import json
from importlib.resources import files
import unittest

from a6700_unlock.catalog import load_catalog
from a6700_unlock.device_profile import DeviceProfile, inspect_sectors, load_device_profile
from a6700_unlock.feature_updates import plan_update
from test_feature_updates import replace_edits


class ExposureUpdateTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.edits = [edit for edit in self.catalog.edits if edit.feature == 'exposure']
        self.delta = [edit for edit in self.edits if edit.id.startswith('exposure-keys-')]
        data = deepcopy(load_device_profile(self.catalog).data)
        for row in data['entries']:
            row['sha256' if row['role']=='guard' else 'unmanaged_sha256'] = hashlib.sha256(bytes(512)).hexdigest()
        data['hardware_validation'] = 'synthetic-exposure-regression'
        self.profile = DeviceProfile.from_dict(data, self.catalog)
        self.stock = replace_edits(self.profile, [bytes(512)]*len(data['entries']),
                                   {edit.id:edit.disabled for edit in self.catalog.edits})
        self.other = replace_edits(self.profile, self.stock,
            {edit.id:edit.enabled for edit in self.catalog.edits
             if edit.feature in self.catalog.available_features and edit.feature!='exposure'})
        self.old = replace_edits(self.profile, self.other,
            {edit.id:edit.enabled for edit in self.edits if edit not in self.delta})

    def test_scope_and_fl23_no_overlap(self):
        self.assertEqual((len(self.delta),sum(len(edit.enabled) for edit in self.edits)),(69,125))
        self.assertEqual(sum(edit.image=='app' for edit in self.delta),39)
        self.assertEqual(sum(edit.image=='wbi' for edit in self.delta),30)
        profile=load_device_profile(self.catalog)
        identifiers={edit.id for edit in self.delta}
        locations={(row['device'],row['device_offset']) for row in profile.entries
                   if identifiers.intersection(row.get('edit_ids',[]))}
        recipe=json.loads(files('a6700_unlock').joinpath('data/fl23/recipe.json').read_text())
        fl23={(row['device'],row['device_offset']) for kind in ('entries','guards') for row in recipe[kind]}
        self.assertEqual(len(locations),24)
        self.assertFalse(locations & fl23)
        self.assertTrue(all(row['index']>=367 for row in profile.entries
                            if (row['device'],row['device_offset']) in locations))

    def test_first_install_125_and_complete_close_preserve_unselected_features(self):
        plan, after = inspect_sectors(self.profile,self.other,'unlock',features=['exposure'])
        self.assertTrue(plan['compatible'],plan['issues'])
        self.assertEqual(plan['changed_bytes'],125)
        close, restored = inspect_sectors(self.profile,after,'close',features=['exposure'])
        self.assertTrue(close['compatible'],close['issues'])
        self.assertEqual(close['changed_bytes'],125)
        self.assertEqual(restored,self.other)

    def test_revision_one_upgrade_69_repeat_zero_and_partial_completion(self):
        plan, after = plan_update(self.profile,self.old,'exposure')
        self.assertTrue(plan['compatible'],plan['issues'])
        self.assertEqual((plan['from_revision'],plan['target_revision'],plan['changed_bytes']),(1,2,69))
        expected=replace_edits(self.profile,self.old,{edit.id:edit.enabled for edit in self.delta})
        self.assertEqual(after,expected)
        repeated, same=plan_update(self.profile,after,'exposure')
        self.assertEqual(repeated['changed_bytes'],0)
        self.assertEqual(same,after)
        partial=replace_edits(self.profile,self.old,{self.delta[0].id:self.delta[0].enabled})
        completed, current=plan_update(self.profile,partial,'exposure')
        self.assertEqual(completed['changed_bytes'],68)
        self.assertEqual(current,after)

    def test_missing_partial_or_unknown_base_and_unknown_delta_are_blocked(self):
        base=next(edit for edit in self.edits if edit not in self.delta)
        values=[self.other,
                replace_edits(self.profile,self.old,{base.id:base.disabled}),
                replace_edits(self.profile,self.old,{base.id:b'\x7f'*len(base.disabled)}),
                replace_edits(self.profile,self.old,{self.delta[0].id:b'\x7f'})]
        for before in values:
            with self.subTest(before=hashlib.sha256(b''.join(before)).hexdigest()):
                plan, after=plan_update(self.profile,before,'exposure')
                self.assertFalse(plan['compatible'])
                self.assertEqual(after,before)
                self.assertEqual(plan['changed_bytes'],0)

    def test_non_target_byte_and_new_structure_guard_drift_are_blocked(self):
        delta_ids={edit.id for edit in self.delta}
        target=next(row for row in self.profile.entries if delta_ids.intersection(row.get('edit_ids',[])))
        guard=next(row for row in self.profile.entries if row['role']=='guard' and row['index']>=367)
        mask=self.profile.masks()[target['index']]
        untouched=next(at for at in range(512) if not mask[at//8]&(1<<(at%8)))
        for row,at in ((target,untouched),(guard,0)):
            with self.subTest(index=row['index'],offset=at):
                before=list(self.old);raw=bytearray(before[row['index']]);raw[at]^=1
                before[row['index']]=bytes(raw)
                plan,after=plan_update(self.profile,before,'exposure')
                self.assertFalse(plan['compatible'])
                self.assertEqual(after,before)


if __name__=='__main__':unittest.main()
