"""Public FTP revision regression using synthetic sectors, never private dumps."""
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

from a6700_unlock.catalog import load_catalog
from a6700_unlock.device_profile import DeviceProfile,load_device_profile,inspect_sectors
from a6700_unlock.feature_updates import revision_status,plan_update
from a6700_unlock.desktop.controller import DesktopController
from a6700_unlock.desktop.protocol import capabilities
from a6700_unlock.preparation import STEP_IDS
from test_feature_updates import replace_edits


class FtpUpdateTests(unittest.TestCase):
    def setUp(self):
        self.catalog=load_catalog()
        self.feature=next(f for f in self.catalog.data['features'] if f['id']=='ftp')
        self.edits=[e for e in self.catalog.edits if e.feature=='ftp']
        self.enabled={e.id:'enabled' for e in self.edits}
        data=deepcopy(load_device_profile(self.catalog).data)
        zero=hashlib.sha256(bytes(512)).hexdigest()
        for row in data['entries']:
            row['sha256' if row['role']=='guard' else 'unmanaged_sha256']=zero
        data['hardware_validation']='synthetic-only'
        self.profile=DeviceProfile.from_dict(data,self.catalog)
        self.stock=replace_edits(self.profile,[bytes(512)]*len(self.profile.entries),
                                 {e.id:e.disabled for e in self.catalog.edits})

    def installed(self,revision):
        pending={i for u in self.feature['updates'] if u['revision']>revision for i in u['edit_ids']}
        return replace_edits(self.profile,self.stock,{e.id:e.enabled for e in self.catalog.edits
                             if (e.feature=='ftp' and e.id not in pending) or e.feature=='native_english'})

    def test_complete_capability_set_is_current_revision(self):
        row=revision_status(self.feature,self.catalog.edits,self.enabled)
        self.assertEqual((row['state'],row['installed_revision'],row['target_revision']),('enabled',3,3))
        self.assertEqual(row['update_state'],'current');self.assertFalse(row['update_available'])

    def test_both_registered_old_revisions_offer_exact_update(self):
        for revision,amount in ((1,135),(2,134)):
            with self.subTest(revision=revision):
                before=self.installed(revision);plan,after=plan_update(self.profile,before,'ftp')
                self.assertTrue(plan['compatible'],plan['issues'])
                self.assertEqual((plan['from_revision'],plan['target_revision'],plan['changed_bytes']),(revision,3,amount))
                self.assertEqual(after,self.installed(3))
                again,same=plan_update(self.profile,after,'ftp')
                self.assertEqual(again['changed_bytes'],0);self.assertEqual(same,after)

    def test_uninstalled_uses_normal_unlock_not_update(self):
        blocked,after=plan_update(self.profile,self.stock,'ftp')
        self.assertFalse(blocked['compatible']);self.assertEqual(after,self.stock)
        plan,after=inspect_sectors(self.profile,self.stock,'unlock',features=['ftp'])
        self.assertTrue(plan['compatible']);self.assertEqual(plan['changed_bytes'],375)
        states=inspect_sectors(self.profile,after)[0]['features']
        self.assertEqual(next(f for f in states if f['id']=='ftp')['installed_revision'],3)
        self.assertEqual(next(f for f in states if f['id']=='native_english')['state'],'disabled')

    def test_full_close_preserves_english_and_other_unselected_fields(self):
        before=self.installed(3);plan,after=inspect_sectors(self.profile,before,'close',features=['ftp'])
        self.assertTrue(plan['compatible']);self.assertEqual(plan['changed_bytes'],375)
        expected=replace_edits(self.profile,before,{e.id:e.disabled for e in self.edits})
        self.assertEqual(after,expected)
        states=inspect_sectors(self.profile,after)[0]['features']
        self.assertEqual(next(f for f in states if f['id']=='native_english')['state'],'enabled')

    def test_known_partial_matrix_completes_but_unknown_byte_rejects(self):
        edit=next(e for e in self.edits if e.id.startswith('ftp-ckm-'))
        old=self.installed(2);partial=replace_edits(self.profile,old,{edit.id:edit.enabled})
        plan,after=plan_update(self.profile,partial,'ftp')
        self.assertEqual(plan['changed_bytes'],133);self.assertEqual(after,self.installed(3))
        unknown=replace_edits(self.profile,old,{edit.id:bytes([0x7f])})
        blocked,after=plan_update(self.profile,unknown,'ftp')
        self.assertFalse(blocked['compatible']);self.assertEqual(after,unknown)

    def test_update_command_targets_only_ftp(self):
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(folder)
            controller.reset('enabled')
            controller.check_environment()
            controller.acknowledge_notice(True)
            controller.begin_preparation()
            for ident in STEP_IDS:
                controller.confirm(ident, True)
            controller.operate('inspect')
            row = next(row for row in controller.features if row['id'] == 'ftp')
            with self.assertRaises(ValueError):
                controller.reserve_ftp_update()
            row.update(update_available=True, installed_revision=1, target_revision=3)
            controller.select_features('all')
            controller.reserve_ftp_update()
            self.assertEqual(controller.selected_features, {'ftp'})
            self.assertEqual(controller.action, 'unlock')
            self.assertIn('update_ftp', capabilities('physical')['commands'])
            self.assertIn('update_ftp', capabilities('simulation')['commands'])


if __name__=="__main__":unittest.main()
