"""Language/key observation identity, lifecycle and fail-closed checks."""
from contextlib import contextmanager
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from a6700_unlock import choice_state as choice
from a6700_unlock.close_state import read_close_state
from a6700_unlock.device_protocol import DeviceError


def reply(nonce,manifest,values=None):
    values=values or {};body=bytearray(choice.SIZE)
    struct.pack_into('<32Q',body,0,1,10,11,0x7000000000,2,len(manifest['fields']),len(manifest['guards']),*([0]*25))
    for i,f in enumerate(manifest['fields']):
        value=values.get(f['id'],25 if f['id']==0x5ea else 0)
        struct.pack_into('<4I',body,256+i*16,f['id'],4,value,value)
    return struct.pack('<4sI16sIIQI',b'A67B',1,bytes.fromhex(nonce),0,77,0,choice.SIZE)+body


class ChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets=choice.observer_assets();cls.manifest=cls.assets[1];cls.nonce='19'*16

    def test_fixed_request_and_source_bound_assets(self):
        self.assertEqual(len(choice.observer_request(self.nonce)),40)
        self.assertEqual(len(self.manifest['fields']),53)
        lang=next(f for f in self.manifest['fields'] if f['id']==0x5ea)
        self.assertEqual((lang['backup_key'],lang['snapshot_key']),(0x2cf0000,0x2cf0401))
        with self.assertRaises(DeviceError):choice.observer_request('bad')

    def test_reply_identity_length_and_reserved_data(self):
        good=reply(self.nonce,self.manifest)
        self.assertTrue(choice.parse_observer(good,self.nonce,self.manifest)['camera_idle'])
        for data in (good[:-1],good+b'\0',good[:8]+bytes(16)+good[24:],good[:-1]+b'\1'):
            with self.subTest(length=len(data)),self.assertRaises(DeviceError):choice.parse_observer(data,self.nonce,self.manifest)

    def test_native_rejection_drift_and_unknown_language(self):
        for offset,value in ((24,5),(300+2*16+4,1),(300+2*16+8,34),(44+4*8,1)):
            data=bytearray(reply(self.nonce,self.manifest));struct.pack_into('<I',data,offset,value)
            with self.subTest(offset=offset),self.assertRaises(DeviceError):choice.parse_observer(data,self.nonce,self.manifest)

    def test_adjacent_model_word_is_not_mistaken_for_saved_binding(self):
        data=bytearray(reply(self.nonce,self.manifest))
        struct.pack_into('<I',data,300+4*16+12,402)
        state=choice.parse_observer(data,self.nonce,self.manifest)
        self.assertEqual(state['values'][self.manifest['fields'][4]['id']],0)

    def test_native_confirmation_detects_change_during_saved_reads(self):
        calls=[]
        def invoke(_,cfg):
            calls.append(1)
            return reply(cfg[8:24].hex(),self.manifest,{0x5ea:25 if len(calls)==1 else 0})
        backend=SimpleNamespace(channel=SimpleNamespace(send=lambda *_:(0,b'\x19')))
        with tempfile.TemporaryDirectory() as tmp,self.assertRaises(DeviceError):
            choice.observe(backend,invoke,Path(tmp),['native_english'],self.nonce,self.assets)

    def observe(self,features,values=None,fault=None):
        values=values or {};calls=[]
        by_key={f['backup_key']:f for f in self.manifest['fields'] if 'backup_key' in f}
        def send(category,cfg):
            self.assertEqual(category,0x40)
            operation,count,key=struct.unpack('<HHI',cfg)
            self.assertEqual((operation,count),(0x603,1));calls.append(key)
            if fault=='transport':raise OSError('USB disconnected')
            f=by_key[key];v=values.get(f['id'],25 if f['id']==0x5ea else 0)
            if f['id']>0x5ea:v=self.manifest['enum_conversion']['backup_by_model'][v]
            if fault=='drift' and len(calls)%2==0:v+=1
            if fault=='persisted':v+=1
            if fault=='unknown':v=0xffffffff
            return 0,int(v).to_bytes(f['backup_width'],'little')+(b'\0' if fault=='width' else b'')
        backend=SimpleNamespace(channel=SimpleNamespace(send=send))
        with tempfile.TemporaryDirectory() as tmp:
            try:state=choice.observe(backend,lambda _,cfg:reply(cfg[8:24].hex(),self.manifest,values),Path(tmp),features,self.nonce,self.assets)
            except BaseException as exc:return exc,backend,calls
        return state,backend,calls

    def test_selected_language_reads_primary_not_snapshot(self):
        for value,label in ((25,'chinese'),(0,'english'),(1,'other')):
            state,_,calls=self.observe(['native_english'],{0x5ea:value})
            self.assertEqual(state['features']['native_english']['saved'],label)
            self.assertEqual(calls,[0x2cf0000]*2)

    def test_all_fifty_keys_are_checked_and_both_ftp_choices_block(self):
        state,_,calls=self.observe(['ftp'])
        self.assertTrue(state['custom_keys_released']);self.assertEqual(len(calls),100)
        self.assertEqual(len(set(calls)),50)
        for value in choice.FTP_CHOICES:
            state,_,_=self.observe(['ftp'],{0x631:value})
            self.assertFalse(state['custom_keys_released'])

    def test_native_enum_map_converts_saved_ftp_ids_and_rejects_unknown(self):
        table=self.manifest['enum_conversion']['backup_by_model']
        self.assertEqual((table[0x4a8],table[0x4c7],table[0x1a1]),(0x357,0x371,0x122))
        state,_,_=self.observe(['ftp'],{0x5f9:0x1a1})
        self.assertTrue(state['custom_keys_released'])
        error,_,_=self.observe(['ftp'],fault='unknown')
        self.assertIsInstance(error,DeviceError)
        self.assertEqual(error.close_observation['reason'],'saved_read_invalid')

    def test_unstable_width_or_transport_never_retries(self):
        for fault in ('transport','width','drift'):
            error,backend,calls=self.observe(['native_english'],fault=fault)
            self.assertIsInstance(error,OSError if fault=='transport' else DeviceError)
            self.assertEqual(len(calls),2 if fault=='drift' else 1)
            if fault=='transport':self.assertTrue(backend._fl23_transport_uncertain)

    def test_stable_saved_mismatch_remains_blocked_after_complete_fixed_observation(self):
        error,_,calls=self.observe(['ftp'],fault='persisted')
        self.assertIsInstance(error,DeviceError)
        self.assertEqual(error.close_observation['reason'],'model_saved_mismatch')
        self.assertEqual(len(calls),100)

    def test_english_only_uses_one_service_transaction_and_restores_before_return(self):
        events=[]
        @contextmanager
        def service(*_,**kwargs):
            events.append('open')
            try:yield lambda _,cfg:reply(cfg[8:24].hex(),self.manifest)
            finally:events.append('restore')
        def send(*_):events.append('saved-read');return 0,b'\x19'
        with tempfile.TemporaryDirectory() as tmp,patch('a6700_unlock.operations.default_state_dir',return_value=Path(tmp)),patch('a6700_unlock.fl23_package.service_files',service):
            state=read_close_state(SimpleNamespace(channel=SimpleNamespace(send=send)),['native_english'],self.nonce)
        self.assertTrue(state['features']['native_english']['verified'])
        self.assertEqual(events,['open','saved-read','saved-read','restore'])


if __name__=='__main__':unittest.main()
