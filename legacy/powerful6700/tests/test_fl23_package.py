"""FL23 field planning and actual file-transaction ELF, no physical device."""
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from a6700_unlock.fl23_package import PackageTrace, service_files,Session

from a6700_unlock.fl23_package import plan_blocks,Profile,Package
from a6700_unlock.device_protocol import DeviceError,request,response
import test_native as native

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('build_fl23',ROOT/'scripts/build_fl23.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
sha=lambda data:hashlib.sha256(data).hexdigest()


def synthetic():
    old=bytes(512);norm=sha(old)
    recipe=dict(schema=1,feature='fl23',model='ILCE-6700',firmware='2.00',names=False,
        devices=['/dev/nflasha15','/dev/nflasha5','/dev/nflasha8'],cp_units=[],guards=[],
        entries=[dict(index=0,device=0,device_offset=512,unmanaged_sha256=norm,
            edits=[dict(offset=4,disabled='00',enabled='01',legacy=['02'])])])
    recipe['profile_sha256']=sha(json.dumps(recipe,sort_keys=True,separators=(',',':')).encode())
    return recipe


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.package=SimpleNamespace(profile=Profile(synthetic()))
    def test_only_owned_byte_changes_and_exact_reverse(self):
        before=[bytes(512)];detail,after=plan_blocks(self.package,before,'unlock')
        self.assertEqual(detail['changed_bytes'],1);self.assertEqual(after[0][4],1)
        self.assertEqual(plan_blocks(self.package,after,'close')[1],before)
    def test_known_legacy_migrates_unknown_and_nonowned_refuse(self):
        data=bytearray(512);data[4]=2
        self.assertEqual(plan_blocks(self.package,[bytes(data)],'unlock')[1][0][4],1)
        data[4]=3
        with self.assertRaises(DeviceError):plan_blocks(self.package,[bytes(data)],'unlock')
        data[4]=0;data[5]=1
        with self.assertRaises(DeviceError):plan_blocks(self.package,[bytes(data)],'unlock')
    def test_exact_previous_cp_sector_upgrades_and_closes(self):
        zero=bytes(512)
        prior=b'\x10\x01'+zero[2:]
        current=b'\x10\x02'+zero[2:]
        entry=dict(device=2,index=0,device_offset=0,native_only=True,
                   unmanaged_sha256=sha(zero),edits=[dict(offset=0,disabled='0000',enabled='1002')],
                   sector_states={sha(zero):'disabled',sha(prior):'previous',sha(current):'enabled'})
        package=SimpleNamespace(profile=Profile(dict(profile_sha256=sha(zero),entries=[entry])))
        for initial in (zero,prior,current):
            with self.subTest(initial=initial[:2]):
                detail,after=plan_blocks(package,[initial],'unlock')
                self.assertEqual(after,[current])
                self.assertEqual(detail['cp_update_pending'],initial==prior)
                self.assertEqual(plan_blocks(package,[initial],'close')[1],[zero])
        for invalid in (b'\x00\x02'+zero[2:],current[:-1]+b'\x01'):
            with self.assertRaises(DeviceError):
                plan_blocks(package,[invalid],'unlock')
    def test_close_restores_cp_support_to_original(self):
        recipe=synthetic();recipe['entries'][0]['device']=2
        p=SimpleNamespace(profile=Profile(recipe));value=bytearray(512);value[4]=1
        self.assertEqual(plan_blocks(p,[bytes(value)],'close')[1],[bytes(512)])

    def test_legacy_gamma_with_native_edits_in_the_same_sector(self):
        recipe = synthetic()
        entry = recipe['entries'][0]
        entry.update(device=2, scope='cp_fl23')
        entry['edits'].append(dict(offset=8, disabled='00', enabled='03', native_only=True))
        package = SimpleNamespace(profile=Profile(recipe))
        previous = bytearray(512)
        previous[4] = 2
        detail, upgraded = plan_blocks(package, [bytes(previous)], 'unlock')
        self.assertTrue(detail['cp_legacy_gamma'])
        self.assertEqual(upgraded[0][4], 1)
        self.assertEqual(upgraded[0][8], 3)
        self.assertEqual(plan_blocks(package, [bytes(previous)], 'close')[1], [bytes(512)])
        self.assertFalse(plan_blocks(package, [bytes(512)], 'inspect')[0]['cp_legacy_gamma'])
        previous[8] = 3
        self.assertFalse(plan_blocks(package, [bytes(previous)], 'inspect')[0]['cp_legacy_gamma'])
        previous[8] = 4
        with self.assertRaises(DeviceError):
            plan_blocks(package, [bytes(previous)], 'inspect')


class ServiceTests(unittest.TestCase):
    class Wire:
        def __init__(self,fail=False,mount_reply=None):
            self.files={0:b'original configuration',2:b'original library'};self.calls=[];self.fail=fail;self.alias=False
            self.cleanup_warning=None;self.mount_reply=mount_reply
        def _command(self,code,data):
            self.calls.append((code,data))
            if code==0x4002:
                if data!=bytes(3):raise AssertionError('unexpected mount payload')
                return bytes(4) if self.mount_reply is None else self.mount_reply
            if code==0x4008:return bytes(4)+self.files[data[1]]
            if code==0x400f:
                if data!=b'\0/tmp/jiritsu/./libJit.so':raise AssertionError('unsafe alias')
                self.alias=True
            elif code==0x4010:
                ident=data[1]
                if ident==255:
                    if not self.alias:raise AssertionError('library restore without alias')
                    ident=2
                self.files[ident]=data[3:]
            elif code==0x4007:
                self.files[2]=data[3:];self.files[0]=b'new report'
                if self.fail:raise OSError('execution ACK lost')
            else:raise AssertionError('unknown command')
            return bytes(4)
    def test_both_service_files_restored_by_nonexecuting_alias(self):
        wire=self.Wire();original=dict(wire.files)
        with tempfile.TemporaryDirectory() as tmp:
            with service_files(wire,Path(tmp)) as invoke:self.assertEqual(invoke(b'new native',b'config'),b'new report')
        self.assertEqual(wire.files,original)
        self.assertEqual(wire.calls[0],(0x4002,bytes(3)))
        self.assertEqual(sum(code==0x4007 for code,_ in wire.calls),1)
        self.assertTrue(wire.alias)
    def test_unknown_execution_not_replayed_or_restored_blindly(self):
        wire=self.Wire(True)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OSError),service_files(wire,Path(tmp)) as invoke:invoke(b'new native',b'config')
        self.assertEqual(sum(code==0x4007 for code,_ in wire.calls),1)
        self.assertFalse(wire.alias);self.assertIsNotNone(wire.cleanup_warning)

    def test_timeout_remembers_which_transport_step_lost_its_reply(self):
        for command, stage in ((0x4010, 'configuration'), (0x4007, 'execute'), (0x4008, 'fetch_reply')):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as tmp:
                wire = self.Wire()
                original_command = wire._command
                def fail_during_exchange(code, data):
                    if code == command:
                        raise TimeoutError('synthetic timeout')
                    return original_command(code, data)

                trace = PackageTrace()
                package = SimpleNamespace(profile=SimpleNamespace(digest='a' * 64),
                                          payloads={'files': b'carrier executor'})
                with self.assertRaises(TimeoutError), service_files(wire, Path(tmp), trace=trace) as invoke:
                    session = Session(package, wire, invoke, Path(tmp))
                    session.trace = trace
                    trace.phase = 'startup_pause'
                    session.exchange_payload('writer', b'code writer', b'first request',
                                             lambda _: {'status': 0})
                    trace.phase = 'carrier_replace'
                    wire._command = fail_during_exchange
                    session.file(2, 65536, b'next chunk', flags=7)

                confirmed, unconfirmed = list(trace.steps)[-2:]
                self.assertEqual((confirmed['operation'], confirmed['reply']), ('writer', 'accepted'))
                self.assertEqual(unconfirmed, dict(sequence=3, local_sequence=2, phase='carrier_replace',
                    operation='carrier_chunk', request='attempted', reply='not_observed',
                    chunk_index=1, transport_stage=stage))
                self.assertTrue((Path(tmp) / '002-files.request').exists())
                self.assertFalse((Path(tmp) / '002-files.reply').exists())
                self.assertFalse(wire.alias)
    def test_unstable_backup_stops_before_upload(self):
        wire=self.Wire();wire.files[0]=b''
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DeviceError),service_files(wire,Path(tmp)):raise AssertionError('entered')
        self.assertEqual([code for code,_ in wire.calls],[0x4002,0x4008,0x4008])
    def test_service_files_uses_shared_mount_hook_and_stops_on_mount_error(self):
        for bad in (bytes.fromhex('04000010'),bytes(4)+b'\x01'):
            wire=self.Wire(mount_reply=bad)
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(DeviceError),service_files(wire,Path(tmp)):raise AssertionError('entered')
            self.assertEqual([code for code,_ in wire.calls],[0x4002])
        wire=self.Wire()
        mounts=[]
        wire.ensure_jiritsu_mount=lambda:mounts.append('ok')
        with tempfile.TemporaryDirectory() as tmp:
            with service_files(wire,Path(tmp)) as invoke:self.assertEqual(invoke(b'new native',b'config'),b'new report')
        self.assertEqual(mounts,['ok'])
        self.assertEqual(sum(code==0x4002 for code,_ in wire.calls),0)
    def test_cp_unit_rejection_reports_hashes_and_stops_at_first_bad_unit(self):
        original,enabled,other=b'original',b'enabled!',b'unknown!'
        spec=dict(bytes=8,before_sha256=sha(original),after_sha256=sha(enabled))
        session=Session(SimpleNamespace(recipe={'cp_units':[spec,spec]}),None,None,Path('.'))
        for first,second,reason in ((other,other,'unsupported-content'),(original,enabled,'unstable-read')):
            with self.subTest(reason=reason):
                session.cp_unit=mock.Mock(side_effect=[first,second])
                with self.assertRaises(DeviceError) as raised:session.units()
                self.assertEqual(session.cp_unit.call_count,2)
                detail=raised.exception.cp_unit_failure
                self.assertEqual(detail,dict(unit_index=0,unit_bytes=8,read_consistent=first==second,
                    reason=reason,actual_sha256=sha(first),second_sha256=sha(second),
                    expected_original_sha256=sha(original),expected_enabled_sha256=sha(enabled)))
                self.assertNotIn('unknown!',str(raised.exception))
        session.cp_unit=mock.Mock(side_effect=[original,original,enabled,enabled])
        self.assertEqual(session.units(),[original,enabled])

    def test_preservation_reads_exact_38_native_keys_and_rejects_short_reply(self):
        calls=[]
        def send(category,packet):
            self.assertEqual(category,0x40);kind,command,key=struct.unpack('<HHI',packet)
            self.assertEqual((kind,command),(0x603,1));calls.append(key)
            return 0,bytes(13 if key in (0x02cf0370,) or key in {base+2*i+1 for base in (0x02cf0ccc,0x02cf0fa9,0x02cf0fc9) for i in range(6)} else 1)
        session=Session(None,SimpleNamespace(channel=SimpleNamespace(send=send)),None,Path('.'))
        self.assertEqual(len(session.ap_values()),38);self.assertEqual(len(set(calls)),38)
        session.backend.channel.send=lambda *a:(0,b'')
        with self.assertRaises(DeviceError):session.ap_values()


class UninstallTests(unittest.TestCase):
    """Exercise the real host orchestration with separate code/parameter stores."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name);self.events=[];self.fail=None
        recipe=synthetic();recipe['entries'].append(dict(recipe['entries'][0],index=1,device=2))
        self.spec=dict(key=123,bytes=2,before_sha256=sha(b'\0\0'),after_sha256=sha(b'\1\0'),
                       edits=[dict(offset=0,disabled='00',enabled='01')])
        recipe['cp_units']=[self.spec]
        self.package=SimpleNamespace(recipe=recipe,profile=Profile(recipe),carrier=b'synthetic carrier')
        self.code=[bytes(512),bytes(512)];self.unit=b'\0\0';self.mask=0
        self.ap={hex(0x02cf036f):'00',hex(0x02cf0ccc):'00',hex(0x02cf0370):'00'*13}
        outer=self
        class Wire:
            def send(_,category,cfg):
                outer.events.append('save')
                if outer.fail=='save':raise OSError('SAVE reply lost')
                return 0,b''
        self.backend=SimpleNamespace(channel=Wire(),_fl23_transport_uncertain=False)
        class FakeSession:
            def __init__(_,package,backend,invoke,directory):
                _.package=package;_.backend=backend;_.directory=directory
            def blocks(_,before=None,after=None):
                if before is None:return list(outer.code)
                if before!=outer.code:raise DeviceError('stale code')
                if outer.fail=='code':raise DeviceError('code transaction failed')
                if before[1]!=after[1] and after[1][4]==0:
                    assert after[0][4]==0 and outer.unit==b'\0\0'
                    outer.events.append('cp-code-original')
                elif after[0][4]==0:outer.events.append('startup-original')
                outer.code=list(after);return []
            def units(_):return [outer.unit]
            def cp_unit(_,row,value=None):
                if value is None:return outer.unit
                if value==b'\0\0':
                    assert outer.code[0][4]==0
                    outer.events.append('cp-parameter-original')
                else:outer.events.append('cp-parameter-enabled')
                outer.unit=value
                return b''
            def selection(_):return int(outer.ap[hex(0x02cf036f)],16)
            def ap_values(_):return dict(outer.ap)
            def file(_,op=0,offset=0,data=b'',length=0):
                if outer.fail=='unknown-file' and op==5:raise DeviceError('unknown file')
                if op==1:outer.mask|=2;outer.upload=b''
                elif op==2:outer.upload+=data
                elif op==3:
                    assert outer.upload==outer.package.carrier;outer.mask=(outer.mask|1)&~2
                elif op==6:
                    assert all(c[4]==0 for c in outer.code) and outer.unit==b'\0\0'
                    outer.events.append('file-cleanup')
                    if outer.fail=='cleanup':raise DeviceError('unlink failed')
                    outer.mask=0
                return dict(present=bool(outer.mask&1),mask=outer.mask,
                            data=outer.package.carrier[offset:offset+length] if length else b'')
        self.fake_session=FakeSession
    def installed(self,startup=True,mask=1):
        self.code=[]
        for on in (startup,True):
            b=bytearray(512);b[4]=int(on);self.code.append(bytes(b))
        self.unit=b'\1\0';self.mask=mask
    def perform(self,action='close'):
        import contextlib
        import a6700_unlock.fl23_package as package
        @contextlib.contextmanager
        def files(*_, **_kwargs):yield None
        with mock.patch.object(package,'Package',return_value=self.package),mock.patch.object(package,'Session',self.fake_session),mock.patch.object(package,'service_files',files):
            return package.perform(self.backend,action,self.directory)
    def test_full_close_restores_startup_then_parameters_then_code_then_files(self):
        self.installed();ap=dict(self.ap);r=self.perform()
        self.assertEqual(r['status'],'completed');self.assertTrue(r['verified'])
        self.assertEqual(self.events,['startup-original','cp-parameter-original','save','cp-code-original','file-cleanup'])
        self.assertTrue(all(c==bytes(512) for c in self.code));self.assertEqual(self.unit,b'\0\0')
        self.assertEqual(self.mask,0);self.assertEqual(self.ap,ap)
        self.assertEqual(r['final_features'][0]['state'],'disabled')
    def test_old_retained_cp_and_off_file_are_not_reported_as_already_closed(self):
        self.installed(startup=False,mask=4);r=self.perform()
        self.assertEqual(r['status'],'completed');self.assertTrue(r['verified']);self.assertEqual(self.mask,0)
        self.assertIn('cp-code-original',self.events)
    def test_unknown_file_and_nonstock_custom_reference_stop_before_writes(self):
        for failure in ('unknown-file','custom-reference'):
            self.installed();self.events=[]
            self.fail=failure if failure=='unknown-file' else None
            self.ap[hex(0x02cf0ccc)]='11' if failure=='custom-reference' else '00'
            r=self.perform()
            self.assertEqual(r['status'],'error');self.assertFalse(r['write_attempted'])
            self.assertEqual(self.events,[]);self.assertEqual(self.unit,b'\1\0')
    def test_save_loss_leaves_cp_code_and_files_and_never_claims_success(self):
        self.installed();self.fail='save';r=self.perform()
        self.assertEqual(r['status'],'uncertain');self.assertFalse(r['verified'])
        self.assertEqual(self.events.count('save'),1)
        self.assertEqual(self.code[1][4],1);self.assertEqual(self.mask,1)
        self.assertTrue(self.backend._fl23_transport_uncertain)
    def test_cleanup_failure_is_not_reported_as_fully_removed(self):
        self.installed();self.fail='cleanup';r=self.perform()
        self.assertEqual(r['status'],'uncertain');self.assertFalse(r['verified'])
        self.assertEqual(self.mask,1);self.assertTrue(all(c==bytes(512) for c in self.code))
    def test_complete_install_close_roundtrip_and_idempotence(self):
        self.assertEqual(self.perform('unlock')['status'],'completed')
        self.assertEqual(self.perform()['status'],'completed')
        self.events=[];r=self.perform()
        self.assertEqual(r['status'],'no-op');self.assertFalse(r['write_attempted'])
        self.assertEqual(self.events,[])
    def test_new_options_keep_full_cleanup_of_old_retained_cp_and_off_file(self):
        from a6700_unlock.fl23_package import perform_options
        import contextlib
        import a6700_unlock.fl23_package as module
        import contextlib
        self.package.carriers={1:self.package.carrier,2:b'names',3:b'both'}
        self.installed(startup=False,mask=4)
        @contextlib.contextmanager
        def files(*_, **_kwargs):yield None
        with mock.patch.object(module,'Session',self.fake_session),mock.patch.object(module,'service_files',files):
            result=perform_options(self.package,self.backend,'close',self.directory,lambda _:None,['fl23'])
        self.assertTrue(result['verified'],result);self.assertEqual(self.mask,0)
        self.assertEqual(self.unit,b'\0\0');self.assertTrue(all(c==bytes(512) for c in self.code))


class InspectionCombinationTests(unittest.TestCase):
    def test_registered_carrier_combinations_and_original_cp_parameters(self):
        from a6700_unlock.fl23_package import inspect

        manifest = json.loads((ROOT / 'src/a6700_unlock/data/fl23/manifest.json').read_text())
        combinations = [(item['flags'], item['revision']) for item in manifest['legacy_carriers'].values()]
        combinations.extend((flags, manifest['carrier_revision']) for flags in range(1, 8))
        spec = dict(before_sha256=sha(b'original'), after_sha256=sha(b'active'))
        session = mock.Mock()
        session.package = SimpleNamespace(recipe={'cp_units': [spec, spec]}, carriers=dict.fromkeys(range(1, 8)),
                                          manifest=manifest, menu_ui=None)
        for flags, revision in [(0, None), *combinations]:
            with self.subTest(flags=flags, revision=revision):
                state = 'enabled' if flags & 1 else 'disabled'
                detail = dict(startup='enabled' if flags else 'disabled', cp=state,
                              native_fl23=state, cp_update_pending=False)
                session.file.side_effect = lambda *args: dict(mask=int(bool(flags)), present=bool(flags),
                                                              flags=flags, revision=revision)
                session.units.return_value = [b'active' if flags & 1 else b'original'] * 2
                with mock.patch('a6700_unlock.fl23_package.plan_blocks', return_value=(detail, [])):
                    row, observed, *_ = inspect(session)
                    self.assertEqual(row['state'], state)
                    self.assertEqual(observed.get('observed_carrier_revision'), revision)
                    self.assertEqual(observed['names_state'], 'enabled' if flags & 2 else 'disabled')
                    self.assertEqual(observed['custom_sound_state'], 'enabled' if flags & 4 else 'disabled')
                    if flags & 1:
                        session.units.return_value = [b'original'] * 2
                        partial, *_ = inspect(session)
                        self.assertEqual(partial['state'], 'partial')
                        self.assertTrue(partial['reinstallable'])


class IndependentOptionsTests(unittest.TestCase):
    def test_every_independent_transition_preserves_other_flag_and_cp(self):
        import contextlib
        import contextlib
        import a6700_unlock.fl23_package as module
        import itertools
        for flags,feature,action in itertools.product(range(4),('fl23','creative_look_names'),('unlock','close')):
            with self.subTest(flags=flags,feature=feature,action=action),tempfile.TemporaryDirectory() as tmp:
                recipe=synthetic();recipe['entries'].append(dict(recipe['entries'][0],index=1,device=2))
                spec=dict(key=123,bytes=2,before_sha256=sha(b'\0\0'),after_sha256=sha(b'\1\0'),
                          edits=[dict(offset=0,disabled='00',enabled='01')]);recipe['cp_units']=[spec]
                package=SimpleNamespace(recipe=recipe,profile=Profile(recipe),
                    carriers={i:bytes([i])*1100 for i in (1,2,3)})
                bit=1 if feature=='fl23' else 2
                wanted=flags|bit if action=='unlock' else flags&~bit
                state=dict(flags=flags,startup=bool(flags),cp=bool(flags&1),unit=bytes([int(bool(flags&1)),0]),events=[])
                class Channel:
                    def send(self,*_):state['events'].append('save');return 0,b''
                backend=SimpleNamespace(channel=Channel())
                class Fake:
                    def __init__(self,p,b,i,d):self.package=p;self.backend=b;self.directory=Path(d)
                    def blocks(self,before=None,after=None):
                        actual=[]
                        for on in (state['startup'],state['cp']):
                            v=bytearray(512);v[4]=int(on);actual.append(bytes(v))
                        if before is None:return actual
                        if before!=actual:raise DeviceError('stale preimage')
                        if after[1][4]!=actual[1][4]:
                            if state['startup']:raise AssertionError('CP changed with active startup')
                            state['events'].append('cp-code')
                        state['startup']=bool(after[0][4]);state['cp']=bool(after[1][4]);return []
                    def units(self):return [state['unit']]
                    def cp_unit(self,row,value=None):
                        if value is None:return state['unit']
                        if state['startup']:raise AssertionError('CP parameters changed before startup disabled')
                        state['events'].append('cp-unit');state['unit']=value;return b''
                    def selection(self):return 0
                    def ap_values(self):return {hex(0x02cf036f):'00',hex(0x02cf0ccc):'00',hex(0x02cf0370):'00'*13}
                    def file(self,op=0,offset=0,data=b'',length=0,flags=1):
                        if op in (1,2,3,6) and state['startup']:raise AssertionError('carrier changed with active startup')
                        if op==1:state['upload']=b''
                        elif op==2:state['upload']+=data
                        elif op==3:
                            if state['upload']!=package.carriers[flags]:raise AssertionError('wrong variant')
                            state['flags']=flags
                        elif op==6:
                            if state['cp'] or state['unit']!=b'\0\0':raise AssertionError('cleanup before complete CP removal')
                            state['flags']=0
                        actual=state['flags']
                        return dict(present=bool(actual),mask=int(bool(actual)),flags=actual,
                            data=package.carriers[actual][offset:offset+length] if actual and length else b'')
                @contextlib.contextmanager
                def files(*_, **_kwargs):yield None
                with mock.patch.object(module,'Session',Fake),mock.patch.object(module,'service_files',files):
                    result=module.perform_options(package,backend,action,Path(tmp),lambda _:None,[feature])
                self.assertTrue(result['verified'],result);self.assertEqual(state['flags'],wanted)
                self.assertEqual(result['status'],'no-op' if wanted==flags else 'completed')
                self.assertEqual(result['write_attempted'],wanted!=flags)
                self.assertEqual(state['startup'],bool(wanted));self.assertEqual(state['cp'],bool(wanted&1))
                self.assertEqual(state['unit'],bytes([int(bool(wanted&1)),0]))
                if feature=='creative_look_names':self.assertEqual(state['events'],[])
                self.assertEqual({r['id']:r['state'] for r in result['final_features']},dict(
                    fl23='enabled' if wanted&1 else 'disabled',creative_look_names='enabled' if wanted&2 else 'disabled'))


class FileMachine(native.Machine):
    def __init__(self,binary,config,filesystem,fail=None):
        super().__init__(SimpleNamespace(entries=[]),binary,config,[])
        self.fs=filesystem;self.fail=fail;self.written=[];self.renamed=[];self.unlinked=[]
    def syscall(self,u,number,data):
        nr=u.reg_read(native.UC_ARM64_REG_X8);a,b,c,d=[u.reg_read(r) for r in (native.UC_ARM64_REG_X0,native.UC_ARM64_REG_X1,native.UC_ARM64_REG_X2,native.UC_ARM64_REG_X3)]
        rc=0
        if nr==56:
            path=self.cstring(b);signed=a if a<1<<63 else a-(1<<64)
            if signed!=-100:raise AssertionError('foreign directory')
            if path=='/tmp/jiritsu/tmmc.jit':
                if c&0x200:self.file=bytearray()
            elif path=='/setting':
                if c!=0x84000:raise AssertionError('wrong directory UAPI')
            elif path in ('/setting/fl23','/setting/fl23.new','/setting/fl23.off','/setting/fl23gen'):
                if c&0x88000!=0x88000:raise AssertionError('missing AArch64 NOFOLLOW/CLOEXEC')
                if c&0x80 and path in self.fs:self.ret(-17);return
                if path not in self.fs:
                    if c&0x40:self.fs[path]=bytearray()
                    else:self.ret(-2);return
            else:raise AssertionError('arbitrary path '+path)
            fd=self.next_fd;self.next_fd+=1;self.fds[fd]=[path,0];self.ret(fd);return
        if nr==57:
            if a not in self.fds:raise AssertionError('double close')
            del self.fds[a]
        elif nr==35:
            path=self.cstring(b)
            if a!=(1<<64)-100 or c or path not in ('/setting/fl23','/setting/fl23.new','/setting/fl23.off','/setting/fl23gen'):
                raise AssertionError('unbounded unlink')
            if self.fail=='unlink':rc=-5
            elif path not in self.fs:rc=-2
            else:del self.fs[path];self.unlinked.append(path)
        elif nr==38:
            source=self.cstring(b);dest=self.cstring(d)
            if (source,dest) not in (('/setting/fl23.new','/setting/fl23'),('/setting/fl23','/setting/fl23.off')):
                raise AssertionError('arbitrary rename')
            self.fs[dest]=self.fs.pop(source);self.renamed.append((source,dest))
        elif nr in (62,63,64,67,68,82):
            if a not in self.fds:raise AssertionError('foreign fd')
            path,position=self.fds[a];content=self.file if path=='/tmp/jiritsu/tmmc.jit' else self.fs.get(path,bytearray())
            if nr==82:
                if self.fail=='sync' and path!='/tmp/jiritsu/tmmc.jit':rc=-5
            elif nr==62:
                if c!=2 or b:raise AssertionError('unbounded seek')
                rc=len(content)
            elif nr in (63,67):
                at=position if nr==63 else d;data=bytes(content[at:at+c]);u.mem_write(b,data);rc=len(data)
                if nr==63:self.fds[a][1]+=rc
            else:
                at=position if nr==64 else d
                if path not in ('/tmp/jiritsu/tmmc.jit','/setting/fl23.new','/setting/fl23gen'):raise AssertionError('non-staging file write')
                if len(content)<at+c:content.extend(bytes(at+c-len(content)))
                content[at:at+c]=u.mem_read(b,c);rc=c
                if nr==64:self.fds[a][1]+=rc
                self.written.append(path)
        else:raise AssertionError('Unexpected file transaction syscall '+str(nr))
        self.ret(rc)
    def run(self):
        self.uc.emu_start(self.entry,self.stop,count=10000000)
        if self.uc.reg_read(native.UC_ARM64_REG_PC)!=self.stop:raise AssertionError('native execution bound')
        if self.fds:raise AssertionError('leaked descriptor')
        return bytes(self.file)


@unittest.skipUnless(native.AVAILABLE,'native emulator unavailable')
class FileNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();p=Path(cls.temp.name);recipe=synthetic();cls.recipe=recipe
        cls.carrier=b'FL23 synthetic file '+bytes(range(256))*4
        (p/'recipe.json').write_text(json.dumps(recipe), encoding='utf-8');(p/'carrier.bin').write_bytes(cls.carrier)
        cls.out=p/'out'
        builder.build(p/'recipe.json',p/'carrier.bin',ROOT/'src/a6700_unlock/native/fl23_sha256.h',destination=cls.out)
        cls.binary=(cls.out/'files.elf').read_bytes();cls.profile=Profile(recipe)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def run_job(self,fs,op=0,offset=0,data=b'',length=0,fail=None,flags=0):
        nonce=bytes(range(16));config=struct.pack('<4sI16s32s4I',b'A67F',1,nonce,bytes.fromhex(self.recipe['profile_sha256']),op,offset,len(data) if op==2 else length,flags)+data
        vm=FileMachine(self.binary,config,fs,fail);raw=vm.run()
        h=struct.unpack_from('<4sI16s5I',raw)
        self.assertEqual(h[:3],(b'A67F',1,nonce));self.assertEqual(len(raw),44+h[4])
        return h[3],h[5],raw[44:],vm
    def test_full_upload_atomic_commit_independent_read_and_close(self):
        fs={};self.assertEqual(self.run_job(fs)[0:2],(0,0))
        self.assertEqual(self.run_job(fs,1)[0],0)
        self.assertEqual(self.run_job(fs,2,data=self.carrier)[0],0)
        self.assertNotIn('/setting/fl23',fs)
        self.assertEqual(self.run_job(fs,3)[0],0)
        status,present,data,vm=self.run_job(fs,length=len(self.carrier))
        self.assertEqual((status,present,data),(0,1,self.carrier))
        self.assertEqual(self.run_job(fs,4)[0],0);self.assertNotIn('/setting/fl23',fs)
        self.assertEqual(bytes(fs['/setting/fl23.off']),self.carrier)
    def test_complete_cleanup_removes_only_three_verified_fixed_paths(self):
        paths=('/setting/fl23','/setting/fl23.new','/setting/fl23.off')
        fs={p:bytearray(self.carrier) for p in paths};fs['/setting/unrelated']=bytearray(b'keep')
        self.assertEqual(self.run_job(fs,5)[:2],(0,7))
        status,mask,_,vm=self.run_job(fs,6)
        self.assertEqual((status,mask),(0,0));self.assertEqual(vm.unlinked,list(paths))
        self.assertEqual(fs,{'/setting/unrelated':bytearray(b'keep')})
        self.assertEqual(self.run_job(fs,6)[:2],(0,0))
    def test_unknown_or_partial_file_blocks_cleanup_before_any_unlink(self):
        for bad in ('/setting/fl23','/setting/fl23.new','/setting/fl23.off'):
            fs={p:bytearray(self.carrier) for p in ('/setting/fl23','/setting/fl23.new','/setting/fl23.off')}
            fs[bad]=bytearray(b'unknown or partial');before={k:bytes(v) for k,v in fs.items()}
            self.assertNotEqual(self.run_job(fs,5)[0],0)
            status,_,_,vm=self.run_job(fs,6)
            self.assertNotEqual(status,0);self.assertEqual(vm.unlinked,[])
            self.assertEqual({k:bytes(v) for k,v in fs.items()},before)
    def test_unlink_and_directory_sync_errors_are_reported(self):
        fs={'/setting/fl23':bytearray(self.carrier)}
        self.assertNotEqual(self.run_job(fs,6,fail='unlink')[0],0)
        self.assertIn('/setting/fl23',fs)
        self.assertNotEqual(self.run_job(fs,6,fail='sync')[0],0)
    def test_wrong_append_offset_never_mutates_existing_staging(self):
        fs={'/setting/fl23.new':bytearray(b'old')};before=bytes(fs['/setting/fl23.new'])
        self.assertEqual(self.run_job(fs,2,data=b'other')[0],1);self.assertEqual(bytes(fs['/setting/fl23.new']),before)
    def test_partial_or_corrupt_body_never_commits(self):
        for value in (self.carrier[:-1],b'X'+self.carrier[1:],self.carrier+b'X'):
            fs={'/setting/fl23.new':bytearray(value)}
            self.assertEqual(self.run_job(fs,3)[0],1);self.assertNotIn('/setting/fl23',fs)
    def test_unknown_live_or_closed_file_is_preserved(self):
        for op in (1,4):
            fs={'/setting/fl23':bytearray(b'unknown')}
            self.assertEqual(self.run_job(fs,op)[0],1);self.assertEqual(fs['/setting/fl23'],b'unknown')
        fs={'/setting/fl23':bytearray(self.carrier),'/setting/fl23.off':bytearray(b'unknown')}
        self.assertEqual(self.run_job(fs,4)[0],1);self.assertIn('/setting/fl23',fs)
    def test_existing_staging_is_not_truncated(self):
        fs={'/setting/fl23.new':bytearray(b'partial')}
        self.assertEqual(self.run_job(fs,1)[0],3);self.assertEqual(fs['/setting/fl23.new'],b'partial')
    def test_package_assets_detect_source_and_carrier_tampering(self):
        p=Package(self.out);self.assertEqual(p.carrier,self.carrier)
        path=self.out/'carrier.bin';before=path.read_bytes()
        try:
            path.write_bytes(b'X'+before[1:])
            with self.assertRaises(DeviceError):Package(self.out)
        finally:path.write_bytes(before)


@unittest.skipUnless(native.AVAILABLE,'native emulator unavailable')
class FileVariantNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();p=Path(cls.temp.name);cls.recipe=synthetic()
        cls.carriers={f:bytes([f])*n for f,n in ((1,1100),(2,1300),(3,1500),(4,1200),(5,1400),(6,1600),(7,1800))}
        (p/'recipe.json').write_text(json.dumps(cls.recipe), encoding='utf-8');(p/'carrier.bin').write_bytes(cls.carriers[1])
        cls.out=p/'out';variants=cls.out/'variants'
        for f in range(2,8):
            folder=variants/str(f);(folder/'runtime').mkdir(parents=True)
            (folder/'carrier.bin').write_bytes(cls.carriers[f]);(folder/'runtime/manifest.json').write_text('{"files":{}}', encoding='utf-8')
        builder.build(p/'recipe.json',p/'carrier.bin',ROOT/'src/a6700_unlock/native/fl23_sha256.h',destination=cls.out,variants_path=variants)
        cls.binary=(cls.out/'files.elf').read_bytes()
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    run_job=FileNativeTests.run_job
    def test_all_variants_are_identified_and_atomic_switch_preserves_live_until_commit(self):
        for old in (1,2,3,4,7):
            for new in (1,2,3,4,7):
                fs={'/setting/fl23':bytearray(self.carriers[old])}
                status,detail,data,_=self.run_job(fs,length=len(self.carriers[old]))
                self.assertEqual((status,detail>>8,data),(0,old,self.carriers[old]))
                self.assertEqual(self.run_job(fs,1,flags=new)[0],0)
                self.assertEqual(self.run_job(fs,2,data=self.carriers[new],flags=new)[0],0)
                self.assertEqual(bytes(fs['/setting/fl23']),self.carriers[old])
                self.assertEqual(self.run_job(fs,3,flags=new)[0],0)
                self.assertEqual(bytes(fs['/setting/fl23']),self.carriers[new])
    def test_wrong_requested_variant_and_unknown_content_cannot_commit(self):
        fs={'/setting/fl23':bytearray(self.carriers[1]),'/setting/fl23.new':bytearray(self.carriers[2])}
        status,_,_,vm=self.run_job(fs,3,flags=3)
        self.assertEqual(status,1);self.assertEqual(vm.renamed,[])
        self.assertEqual(fs['/setting/fl23'],self.carriers[1])
        fs['/setting/fl23']=bytearray(b'unknown')
        self.assertEqual(self.run_job(fs,3,flags=2)[0],1)
    def test_cleanup_accepts_known_mixed_variants_but_preserves_unknown_before_unlink(self):
        fs={path:bytearray(self.carriers[f]) for path,f in zip(('/setting/fl23','/setting/fl23.new','/setting/fl23.off'),(1,2,7))}
        self.assertEqual(self.run_job(fs,5)[:2],(0,7))
        fs['/setting/fl23.off'][0]=99
        status,_,_,vm=self.run_job(fs,6)
        self.assertEqual(status,1);self.assertFalse(vm.unlinked);self.assertEqual(len(fs),3)
        fs['/setting/fl23.off']=bytearray(self.carriers[7])
        self.assertEqual(self.run_job(fs,6)[:2],(0,0));self.assertEqual(fs,{})
    def test_read_and_append_bounds_follow_actual_and_requested_variant(self):
        fs={'/setting/fl23':bytearray(self.carriers[1])}
        self.assertEqual(self.run_job(fs,offset=1099,length=2)[0],2)
        self.assertEqual(self.run_job(fs,1,flags=2)[0],0)
        self.assertEqual(self.run_job(fs,2,offset=1300,data=b'x',flags=2)[0],2)
        self.assertEqual(self.run_job(fs,1,flags=8)[0],2)


@unittest.skipUnless(native.AVAILABLE,'native emulator unavailable')
class FileRevisionNativeTests(unittest.TestCase):
    LEGACY_SPECS=((257,1,1,1150),(259,3,1,1250),(513,1,2,1350),(514,2,2,1450),(515,3,2,1550),
                  (772,4,3,1650),(773,5,3,1750),(774,6,3,1850),(775,7,3,1950),
                  (1028,4,4,2050),(1029,5,4,2150),(1030,6,4,2250),(1031,7,4,2350),
                  (1284,4,5,2450),(1285,5,5,2550),(1286,6,5,2650),(1287,7,5,2750),
                  (1537,1,6,2850),(1539,3,6,2950),(1541,5,6,3050),(1543,7,6,3150))
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();p=Path(cls.temp.name);cls.recipe=synthetic()
        cls.carriers={f:bytes([f])*(1100+200*f) for f in range(1,8)}
        cls.carriers.update({ident:bytes([(ident&0xff)^0x40])*size for ident,_,_,size in cls.LEGACY_SPECS})
        (p/'recipe.json').write_text(json.dumps(cls.recipe), encoding='utf-8');(p/'carrier.bin').write_bytes(cls.carriers[1])
        cls.out=p/'out';variants=cls.out/'variants'
        for f in range(2,8):
            folder=variants/str(f);(folder/'runtime').mkdir(parents=True)
            (folder/'carrier.bin').write_bytes(cls.carriers[f]);(folder/'runtime/manifest.json').write_text('{"files":{}}', encoding='utf-8')
        legacy={str(ident):dict(flags=flags,revision=rev,bytes=len(cls.carriers[ident]),sha256=sha(cls.carriers[ident]))
                for ident,flags,rev,_ in cls.LEGACY_SPECS}
        (p/'legacy.json').write_text(json.dumps(legacy), encoding='utf-8')
        builder.build(p/'recipe.json',p/'carrier.bin',ROOT/'src/a6700_unlock/native/fl23_sha256.h',
            destination=cls.out,variants_path=variants,legacy_path=p/'legacy.json')
        cls.binary=(cls.out/'files.elf').read_bytes()
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    run_job=FileNativeTests.run_job
    def test_actual_legacy_files_are_identified_and_atomically_upgraded(self):
        for ident,flags,_,_ in self.LEGACY_SPECS:
            fs={'/setting/fl23':bytearray(self.carriers[ident])}
            status,detail,data,_=self.run_job(fs,length=len(self.carriers[ident]))
            self.assertEqual((status,detail>>8,data),(0,ident,self.carriers[ident]))
            self.assertEqual(self.run_job(fs,1,flags=flags)[0],0)
            self.assertEqual(self.run_job(fs,2,flags=flags,data=self.carriers[flags])[0],0)
            self.assertEqual(fs['/setting/fl23'],self.carriers[ident])
            self.assertEqual(self.run_job(fs,3,flags=flags)[0],0)
            self.assertEqual(self.run_job(fs,length=len(self.carriers[flags]))[:3],(0,1|(flags<<8),self.carriers[flags]))
    def test_legacy_and_current_files_can_be_fully_removed_but_unknown_files_remain(self):
        for ident,flags,_,_ in self.LEGACY_SPECS:
            fs={'/setting/fl23':bytearray(self.carriers[ident]),'/setting/fl23.off':bytearray(self.carriers[flags])}
            self.assertEqual(self.run_job(fs,6)[0],0);self.assertEqual(fs,{})
            fs={'/setting/fl23':bytearray(self.carriers[ident]),'/setting/fl23.off':bytearray(b'unknown')}
            self.assertEqual(self.run_job(fs,6)[0],1);self.assertEqual(len(fs),2)
    def test_old_file_ids_are_not_exposed_as_feature_bits(self):
        p=Package(self.out)
        for ident,flags,rev,_ in self.LEGACY_SPECS:
            self.assertEqual(p.file_specs[ident]['flags'],flags)
            self.assertEqual(p.file_specs[ident]['revision'],rev)
        for f in range(1,8):
            self.assertEqual(p.file_specs[f]['flags'],f)
            self.assertEqual(p.file_specs[f]['revision'],7)
        backend=SimpleNamespace()
        def invoke(binary,cfg):
            return struct.pack('<4sI16s5I',b'A67F',1,cfg[8:24],0,0,1|(515<<8),0,0)
        with tempfile.TemporaryDirectory() as directory:
            result=Session(p,backend,invoke,Path(directory)).file()
        self.assertEqual((result['flags'],result['file_id'],result['revision']),(3,515,2))
    def test_real_bundled_package_loads_all_seven_variants_and_menu_ui(self):
        from a6700_unlock.fl23_package import availability, custom_sound_availability, cine_ei_availability
        self.assertEqual(availability(),(True,True))
        self.assertTrue(custom_sound_availability())
        self.assertTrue(cine_ei_availability())
        p=Package()
        self.assertEqual(set(p.carriers),set(range(1,16)))
        self.assertEqual(p.manifest['carrier_revision'],13)
        self.assertEqual(len(p.recipe['entries']),68)
        self.assertIsNotNone(p.menu_ui)
        self.assertEqual(p.menu_ui['manifest']['sector_count'],23)
    def test_fl23gen_ensure_preserve_corrupt_and_clear(self):
        # 1. op=7 creates valid 49152B /setting/fl23gen when absent (detail=3)
        fs={}
        status,detail,_,_=self.run_job(fs,7)
        self.assertEqual((status,detail),(0,3))
        self.assertIn('/setting/fl23gen',fs)
        self.assertEqual(len(fs['/setting/fl23gen']),49152)
        tag,slot0,gen0,inv0=struct.unpack_from('<4Q',fs['/setting/fl23gen'],0)
        self.assertEqual((tag,slot0,gen0,inv0),(0x314e454733324c46,0,7,(~7)&0xffffffffffffffff))
        # 2. op=7 preserves existing higher generation (gen=62) without rewinding (detail=1)
        high=bytearray(49152)
        for s in range(3):
            struct.pack_into('<2Q',high,s*16384,0x314e454733324c46,s)
            for off in range(16,4096,16):
                struct.pack_into('<2Q',high,s*16384+off,62,(~62)&0xffffffffffffffff)
        fs={'/setting/fl23gen':bytearray(high)}
        status,detail,_,_=self.run_job(fs,7)
        self.assertEqual((status,detail),(0,1))
        self.assertEqual(bytes(fs['/setting/fl23gen']),bytes(high))
        # 3. op=8 cleanly removes valid /setting/fl23gen and is idempotent when absent
        status,detail,_,_=self.run_job(fs,8)
        self.assertEqual((status,detail),(0,0))
        self.assertNotIn('/setting/fl23gen',fs)
        self.assertEqual(self.run_job(fs,8)[:2],(0,0))
        # 4. Unknown/corrupt /setting/fl23gen is strictly refused by both op=7 and op=8
        bad={' /setting/fl23gen'.strip():bytearray(b'unknown-gen-data')}
        self.assertEqual(self.run_job(bad,7)[0],1)
        self.assertEqual(self.run_job(bad,8)[0],1)
        self.assertEqual(bytes(bad['/setting/fl23gen']),b'unknown-gen-data')


class RevisionUpdateTests(unittest.TestCase):
    def run_update(self,file_id,*,fail=None,progress=lambda _:None):
        import contextlib
        import contextlib
        import a6700_unlock.fl23_package as module
        recipe=synthetic();entries=[]
        for index,device in enumerate((0,1,0,2)):
            entry=dict(index=index,device=device,device_offset=512*(index+1),unmanaged_sha256=sha(bytes(512)),
                edits=[dict(offset=4,disabled='00000000',enabled='01010101')])
            if index<2:entry['boot_entry']=True
            entries.append(entry)
        recipe['entries']=entries
        spec=dict(key=123,bytes=2,before_sha256=sha(b'\0\0'),after_sha256=sha(b'\1\0'),edits=[])
        recipe['cp_units']=[spec]
        package=SimpleNamespace(recipe=recipe,profile=Profile(recipe),manifest=dict(carrier_revision=2),
            carriers={i:bytes([i])*1100 for i in (1,2,3)})
        before=[]
        for _ in entries:
            raw=bytearray(512);raw[4:8]=b'\1'*4;before.append(bytes(raw))
        state=dict(file_id=file_id,blocks=list(before),events=[],upload=b'',unit=b'\1\0')
        class Channel:
            def send(self,*_):raise AssertionError('CP SAVE must not be sent for a repair update')
        backend=SimpleNamespace(channel=Channel())
        class Fake:
            def __init__(self,p,b,i,d):self.package=p;self.backend=b;self.directory=Path(d)
            def blocks(self,old=None,new=None):
                if old is None:return list(state['blocks'])
                if old!=state['blocks']:raise DeviceError('stale preimage')
                changed=[i for i,(a,b) in enumerate(zip(old,new)) if a!=b]
                if changed!=[0,1]:raise AssertionError('Repair changed CP or resident code')
                state['events'].append(('branches',new[0][4]));state['blocks']=list(new);return []
            def units(self):return [state['unit']]
            def selection(self):return 0
            def file(self,op=0,offset=0,data=b'',length=0,flags=1):
                if op in (1,2,3):
                    if state['blocks'][0][4] or state['blocks'][1][4]:raise AssertionError('Startup active during update')
                    state['events'].append(('file',op))
                if op==1:state['upload']=b''
                elif op==2:state['upload']+=data
                elif op==3:
                    if fail=='commit':raise DeviceError('atomic commit failed')
                    if state['upload']!=package.carriers[flags]:raise AssertionError('wrong replacement')
                    state['file_id']=flags
                ident=state['file_id'];actual=ident&3
                return dict(present=True,flags=actual,file_id=ident,revision=1 if ident&4 else 2,
                    mask=1,owned_mask=1,data=package.carriers[actual][offset:offset+length] if length else b'')
        @contextlib.contextmanager
        def files(*_, **_kwargs):yield None
        with tempfile.TemporaryDirectory() as tmp,mock.patch.object(module,'Session',Fake),mock.patch.object(module,'service_files',files):
            result=module.perform_options(package,backend,'unlock',Path(tmp),progress,['fl23'])
        return result,state,before
    def test_repair_updates_preserve_names_cp_resident_and_restore_branches(self):
        for ident in (5,7):
            result,state,before=self.run_update(ident)
            self.assertEqual(result['status'],'completed',result)
            self.assertTrue(result['package_updated']);self.assertTrue(result['verified'])
            self.assertEqual(state['file_id'],ident&3);self.assertEqual(state['blocks'],before)
            self.assertEqual(state['unit'],b'\1\0')
            self.assertEqual(state['events'][0],('branches',0));self.assertEqual(state['events'][-1],('branches',1))
            self.assertFalse(result['final_features'][0]['update_available'])
            self.assertEqual(result['final_features'][1]['state'],'enabled' if ident==7 else 'disabled')
    def test_cancel_after_startup_pause_finishes_commit_and_readback(self):
        def cancel_on_upload(message):
            if '正在更新共享常驻功能载体' in message or '正在安装所选共享常驻' in message:
                raise KeyboardInterrupt()
        result, state, before = self.run_update(7, progress=cancel_on_upload)
        self.assertEqual(result['status'], 'completed', result)
        self.assertTrue(result['cancellation_deferred'])
        self.assertTrue(result['verified'])
        self.assertEqual(state['file_id'], 3)
        self.assertEqual(state['blocks'], before)

    def test_cancel_before_first_write_sends_no_mutation(self):
        def cancel(_): raise KeyboardInterrupt()
        result, state, _ = self.run_update(7, progress=cancel)
        self.assertFalse(result['write_attempted'])
        self.assertFalse(result['verified'])
        self.assertEqual(state['events'], [])

    def test_current_revision_is_a_true_noop(self):
        for ident in (1,3):
            result,state,_=self.run_update(ident)
            self.assertEqual(result['status'],'no-op');self.assertFalse(result['write_attempted']);self.assertEqual(state['events'],[])
    def test_failed_update_does_not_reactivate_startup_or_claim_completion(self):
        result,state,before=self.run_update(7,fail='commit')
        self.assertEqual(result['status'],'uncertain');self.assertFalse(result['verified'])
        self.assertEqual(state['file_id'],7);self.assertEqual(state['blocks'][0][4],0)
        self.assertEqual(state['blocks'][2:],before[2:])
        self.assertEqual(result['transaction_phase'], 'carrier_replace')
        self.assertEqual(result['write_intent']['before_flags'], 3)
        self.assertEqual(result['write_intent']['after_flags'], 3)


class CustomSoundPackageOptionsTests(unittest.TestCase):
    def run_flow(self, *, check_conflicts=False, partial_mode=None):
        import contextlib
        import contextlib
        import a6700_unlock.fl23_package as module
        from a6700_unlock.custom_sound_capability_package import load_custom_sound_menu_ui_assets
        recipe=synthetic();entries=[]
        for index,device in enumerate((0,1,0,2,0,0)):
            entry=dict(index=index,device=device,device_offset=512*(index+1),unmanaged_sha256=sha(bytes(512)),
                edits=[dict(offset=4,disabled='00000000',enabled='01010101')])
            if index<2:entry['boot_entry']=True
            if index>=4:entry['scope']='native_fl23'
            if index==3:entry['edits'].append(dict(offset=8,disabled='00000000',enabled='02020202'))
            entries.append(entry)
        recipe['entries']=entries
        spec=dict(key=123,bytes=2,before_sha256=sha(b'\0\0'),after_sha256=sha(b'\1\0'),
                  edits=[dict(offset=0,disabled='00',enabled='01')])
        recipe['cp_units']=[spec]
        real_menu=load_custom_sound_menu_ui_assets()
        package=SimpleNamespace(recipe=recipe,profile=Profile(recipe),manifest=dict(carrier_revision=3),
            carriers={i:bytes([i])*1100 for i in range(1,8)},menu_ui=real_menu)
        before_blocks=[]
        for _ in entries:
            raw=bytearray(512);before_blocks.append(bytes(raw))
        state=dict(
            file_id=0,present=False,mask=0,blocks=list(before_blocks),unit=b'\0\0',
            menu_state='disabled',menu_calls=[],wipes=0,events=[],upload=b'',upload_flags=0,
        )
        class Channel:
            def __init__(self):self.calls=[]
            def send(self,cmd,data):
                self.calls.append((cmd,data))
                if data==struct.pack('<HHH',0x603,3,0x2a4):
                    return (0,b'')
                raise AssertionError('unexpected channel command: '+data.hex())
        backend=SimpleNamespace(channel=Channel())
        class Fake:
            def __init__(self,p,b,i,d):self.package=p;self.backend=b;self.directory=Path(d)
            def blocks(self,old=None,new=None):
                if old is None:return list(state['blocks'])
                if old!=state['blocks']:raise DeviceError('stale preimage')
                state['blocks']=list(new);return []
            def cp_unit(self,row,value=None):
                if value is not None:state['unit']=bytes(value);return b''
                return state['unit']
            def units(self):return [state['unit']]
            def selection(self):return 0
            def ap_values(self):return {}
            def file(self,op=0,offset=0,data=b'',length=0,flags=1):
                if op==5:return dict(present=state['present'],mask=state['mask'],flags=state['file_id'],file_id=state['file_id'],revision=3,data=b'')
                if op==6:
                    state.update(file_id=0,present=False,mask=0);state['events'].append(('file-clear',));return dict(present=False,mask=0,flags=0,file_id=0,revision=3,data=b'')
                if op==1:state['upload']=b'';state['upload_flags']=flags or 1
                elif op==2:state['upload']+=data
                elif op==3:
                    expected_flags=flags or state['upload_flags']
                    assert state['upload']==package.carriers[expected_flags]
                    state.update(file_id=expected_flags,present=True,mask=1)
                    state['events'].append(('file-commit',expected_flags))
                ident=state['file_id']
                return dict(present=state['present'],flags=ident,file_id=ident,revision=3,
                    mask=state['mask'],owned_mask=state['mask'],
                    data=package.carriers[ident][offset:offset+length] if length and ident else b'')
            def inspect_menu_ui(self):
                return dict(state=state['menu_state'],parts=[])
            def apply_menu_ui(self,action,progress=lambda _:None):
                state['menu_calls'].append(action)
                state['menu_state']='enabled' if action=='unlock' else 'disabled'
                return 23
            def wipe_csnd(self):
                state['wipes']+=1
                state['events'].append(('csnd-wipe',))
                return dict(status=0)
        @contextlib.contextmanager
        def files(*_, **_kwargs):yield None
        with tempfile.TemporaryDirectory() as tmp,mock.patch.object(module,'Session',Fake),mock.patch.object(module,'service_files',files):
            blocked_carriers = {flags: sha(package.carriers[flags]) for flags in (5, 7)}
            r1=module.perform_options(package,backend,'unlock',Path(tmp),lambda _:None,['fl23','creative_look_names'])
            self.assertEqual(r1['status'],'completed');self.assertEqual(state['file_id'],3);self.assertEqual(state['wipes'],0)
            if check_conflicts:
                events_before = list(state['events'])
                with mock.patch.object(module, '_INCOMPATIBLE_MENU_CARRIERS', blocked_carriers):
                    for action, preflight in (('unlock', {}), ('inspect', {'validate_unlock': True})):
                        result=module.perform_options(package,backend,action,Path(tmp),lambda _:None,
                                                      ['custom_shutter_sound'],**preflight)
                        self.assertEqual(result['status'],'error')
                        self.assertEqual(result['after_flags'],7)
                        self.assertFalse(result['write_attempted'])
                        self.assertTrue(result['service_restore_verified'])
                        self.assertEqual(state['file_id'],3)
                        self.assertEqual(state['events'],events_before)
                        self.assertEqual(state['menu_state'],'disabled')
            # Seed the previously installed flags=7 state using the synthetic
            # package, then reject reusing that carrier while testing closure.
            r2=module.perform_options(package,backend,'unlock',Path(tmp),lambda _:None,['custom_shutter_sound'])
            self.assertEqual(r2['status'],'completed');self.assertEqual(state['file_id'],7)
            self.assertEqual(state['menu_calls'],['unlock']);self.assertEqual(state['menu_state'],'enabled')
            if partial_mode is not None:
                all_ids=['fl23','creative_look_names','custom_shutter_sound']
                if partial_mode in ('boot-mixed','startup-off','pending','unknown-menu','legacy-sound-present'):
                    state['blocks']=[before_blocks[i] if (partial_mode in ('startup-off','legacy-sound-present') and e['device']!=2)
                                     or (e.get('boot_entry') and (partial_mode!='boot-mixed' or i==0)) else b
                                     for i,(e,b) in enumerate(zip(entries,state['blocks']))]
                if partial_mode=='cp-original':state['unit']=b'\0\0'
                if partial_mode in ('native-partial','native-fl23-only'):state['blocks'][4]=before_blocks[4]
                if partial_mode=='native-fl23-only':
                    state.update(file_id=1,menu_state='disabled');all_ids=['fl23']
                if partial_mode=='cp-code-partial':
                    raw=bytearray(state['blocks'][3]);raw[4:8]=bytes(4);state['blocks'][3]=bytes(raw)
                if partial_mode=='menu-partial':state['menu_state']='partial'
                if partial_mode=='unknown-menu':state['menu_state']='unknown'
                if partial_mode=='pending':state['mask']=3
                if partial_mode=='unknown-bytes':
                    raw=bytearray(state['blocks'][0]);raw[500]=99;state['blocks'][0]=bytes(raw)
                if partial_mode in ('no-file','legacy-sound-present'):state.update(file_id=0,present=False,mask=0)
                before_events=list(state['events']);before_wipes=state['wipes']
                # Read-only close preflight must neither wipe nor normalize.
                pre=module.perform_options(package,backend,'inspect',Path(tmp),lambda _:None,all_ids,validate_close=True)
                blocked=partial_mode in ('pending','unknown-menu','unknown-bytes')
                self.assertEqual(pre['status'],'error' if blocked else 'inspected',pre)
                self.assertFalse(pre['write_attempted']);self.assertEqual(state['events'],before_events)
                if blocked:
                    result=module.perform_options(package,backend,'close',Path(tmp),lambda _:None,all_ids)
                    self.assertEqual(result['status'],'error');self.assertFalse(result['write_attempted'])
                    self.assertEqual(state['wipes'],before_wipes)
                    return
                self.assertTrue(pre['close_ready']);self.assertTrue(pre['package_observation']['whole_close_ready'])
                if partial_mode not in ('cp-original','menu-partial','native-fl23-only'):
                    # Unselected shared options must never be guessed or erased.
                    for action,opts in (('close',{}),('inspect',{'validate_close':True}),
                                        ('unlock',{}),('inspect',{'validate_unlock':True})):
                        refused=module.perform_options(package,backend,action,Path(tmp),lambda _:None,['fl23'],**opts)
                        self.assertEqual(refused['status'],'error',refused)
                        self.assertFalse(refused['write_attempted']);self.assertEqual(state['events'],before_events)
                result=module.perform_options(package,backend,'close',Path(tmp),lambda _:None,all_ids)
                self.assertEqual(result['status'],'completed',result);self.assertTrue(result['verified'])
                self.assertTrue(result['service_restore_verified'])
                self.assertTrue(all(r['state']=='disabled' for r in result['final_features']))
                self.assertEqual(state['unit'],b'\0\0');self.assertEqual(state['blocks'],before_blocks)
                self.assertFalse(state['present']);self.assertEqual(state['wipes'],before_wipes+int('custom_shutter_sound' in all_ids))
                self.assertEqual(state['menu_state'],'disabled')
                return
            with mock.patch.object(module, '_INCOMPATIBLE_MENU_CARRIERS', blocked_carriers if check_conflicts else {}):
                if check_conflicts:
                    observed=module.perform_options(package,backend,'inspect',Path(tmp),lambda _:None)
                    self.assertEqual(observed['status'],'inspected')
                    for action, preflight in (('close', {}), ('inspect', {'validate_close': True})):
                        result=module.perform_options(package,backend,action,Path(tmp),lambda _:None,
                                                      ['creative_look_names'],**preflight)
                        self.assertEqual(result['status'],'error')
                        self.assertEqual(result['after_flags'],5)
                        self.assertFalse(result['write_attempted'])
                        self.assertEqual(state['file_id'],7)
                        self.assertEqual(state['wipes'],0)
                r3=module.perform_options(package,backend,'close',Path(tmp),lambda _:None,['custom_shutter_sound'])
            self.assertEqual(r3['status'],'completed');self.assertEqual(state['file_id'],3)
            self.assertEqual(state['menu_calls'],['unlock','close']);self.assertEqual(state['wipes'],1)
            self.assertEqual({f['id']:f['state'] for f in r3['final_features']},
                             {'fl23':'enabled','creative_look_names':'enabled','custom_shutter_sound':'disabled'})
            r4=module.perform_options(package,backend,'close',Path(tmp),lambda _:None,['fl23','creative_look_names'])
            self.assertEqual(r4['status'],'completed');self.assertEqual(state['file_id'],0);self.assertFalse(state['present'])
            self.assertEqual(state['wipes'],1)
    def test_unified_custom_sound_lifecycle_preserves_fl23_names_and_wipes_csnd_on_close(self):
        self.run_flow()

    def test_known_partial_states_support_explicit_complete_close_only(self):
        for mode in ('boot-mixed','startup-off','cp-original','native-partial','native-fl23-only','cp-code-partial','menu-partial','no-file','legacy-sound-present'):
            with self.subTest(mode=mode):self.run_flow(partial_mode=mode)

    def test_pending_upload_and_unknown_menu_do_not_enter_partial_cleanup(self):
        for mode in ('pending','unknown-menu','unknown-bytes'):
            with self.subTest(mode=mode):self.run_flow(partial_mode=mode)

    def test_known_incompatible_carriers_block_writes_but_allow_closing_custom_sound(self):
        self.run_flow(check_conflicts=True)

    def test_lossless_custom_sound_recovery_preserves_menu_cp_and_slots(self):
        import contextlib
        import contextlib
        import a6700_unlock.fl23_package as module
        from a6700_unlock.custom_sound_capability_package import load_custom_sound_menu_ui_assets
        recipe = synthetic()
        entries = []
        for index, device in enumerate((0, 1, 0, 2)):
            entry = dict(index=index, device=device, device_offset=512 * (index + 1),
                         unmanaged_sha256=sha(bytes(512)),
                         edits=[dict(offset=4, disabled='00000000', enabled='01010101')])
            if index < 2:
                entry['boot_entry'] = True
            entries.append(entry)
        recipe['entries'] = entries
        recipe['cp_units'] = [dict(key=123, bytes=2, before_sha256=sha(b'\0\0'),
                                   after_sha256=sha(b'\1\0'),
                                   edits=[dict(offset=0, disabled='00', enabled='01')])]
        real_menu = load_custom_sound_menu_ui_assets()
        package = SimpleNamespace(recipe=recipe, profile=Profile(recipe), manifest=dict(carrier_revision=6),
                                  carriers={i: bytes([i]) * 1100 for i in range(1, 8)}, menu_ui=real_menu)
        enabled_blocks = [bytes([0, 0, 0, 0, 1, 1, 1, 1]) + bytes(504) for _ in entries]
        state = dict(file_id=(5 << 8) | 7, present=True, mask=1, blocks=list(enabled_blocks),
                     unit=b'\1\0', menu_state='enabled', menu_calls=[], wipes=0, clear_pending=0,
                     events=[], upload=b'', upload_flags=0)

        class Channel:
            def send(self, *args):
                raise AssertionError(f'CP SAVE must not run during lossless recovery: {args}')

        backend = SimpleNamespace(channel=Channel())

        class Fake:
            def __init__(self, p, b, i, d):
                self.package = p
                self.backend = b
                self.directory = Path(d)

            def blocks(self, old=None, new=None):
                if old is None:
                    return list(state['blocks'])
                if old != state['blocks']:
                    raise DeviceError('stale preimage')
                changed = [i for i, (a, b) in enumerate(zip(old, new)) if a != b]
                if changed != [0, 1]:
                    raise AssertionError('Lossless recovery touched CP/code blocks')
                state['events'].append(('branches', new[0][4]))
                state['blocks'] = list(new)
                return []

            def units(self):
                return [state['unit']]

            def selection(self):
                return 0

            def file(self, op=0, offset=0, data=b'', length=0, flags=1):
                if op in (1, 2, 3):
                    if state['blocks'][0][4] or state['blocks'][1][4]:
                        raise AssertionError('Startup branches still active during upload')
                    state['events'].append(('file', op))
                if op == 1:
                    state['upload'] = b''
                    state['upload_flags'] = flags or 1
                elif op == 2:
                    state['upload'] += data
                elif op == 3:
                    expected_flags = flags or state['upload_flags']
                    assert state['upload'] == package.carriers[expected_flags]
                    state.update(file_id=expected_flags, present=True, mask=1)
                    state['events'].append(('file-commit', expected_flags))
                ident = state['file_id']
                actual = ident & 7
                rev = ident >> 8 or package.manifest['carrier_revision']
                return dict(present=state['present'], flags=actual, file_id=ident, revision=rev,
                            mask=state['mask'], owned_mask=state['mask'],
                            data=package.carriers[actual][offset:offset + length] if length and actual else b'')

            def inspect_menu_ui(self):
                return dict(state=state['menu_state'], parts=[])

            def apply_menu_ui(self, *args):
                raise AssertionError('Menu UI sectors must not be modified during lossless recovery')

            def wipe_csnd(self):
                raise AssertionError('wipe_csnd must NEVER run during lossless recovery')

            def clear_pending_autoload(self):
                state['clear_pending'] += 1
                state['events'].append(('clear-pending',))
                return dict(status=0, markers_cleared=True)

        @contextlib.contextmanager
        def files(*_, **_kwargs):
            yield None

        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(module, 'Session', Fake), \
             mock.patch.object(module, 'service_files', files):
            # Case 1: Legacy rev-5 -> upgrades carrier to rev 6 and clears pending markers only
            res1 = module.perform_options(package, backend, 'recover-custom-sound', Path(tmp), lambda _: None)
            self.assertEqual(res1['status'], 'completed', res1)
            self.assertTrue(res1['verified'])
            self.assertTrue(res1['package_updated'])
            self.assertTrue(res1['custom_sound_recovered'])
            self.assertTrue(res1['markers_cleared'])
            self.assertEqual(state['clear_pending'], 1)
            self.assertEqual(state['wipes'], 0)
            self.assertEqual(state['file_id'], 7)
            self.assertEqual(state['blocks'], enabled_blocks)
            self.assertEqual(state['events'][0], ('branches', 0))
            self.assertIn(('file-commit', 7), state['events'])
            self.assertEqual(state['events'][-2:], [('branches', 1), ('clear-pending',)])

            # Case 2: Already on rev 6 -> skips carrier write, only clears lock markers
            state['events'].clear()
            res2 = module.perform_options(package, backend, 'recover-custom-sound', Path(tmp), lambda _: None)
            self.assertEqual(res2['status'], 'completed', res2)
            self.assertFalse(res2['package_updated'])
            self.assertEqual(state['clear_pending'], 2)
            self.assertEqual(state['events'], [('clear-pending',)])

            # Case 3: Partial / incomplete menu state refuses without writing
            state['menu_state'] = 'disabled'
            state['events'].clear()
            res3 = module.perform_options(package, backend, 'recover-custom-sound', Path(tmp), lambda _: None)
            self.assertEqual(res3['status'], 'error')
            self.assertFalse(res3['write_attempted'])
            self.assertEqual(state['clear_pending'], 2)
            self.assertEqual(state['events'], [])


class NativeJointLifecycleTests(unittest.TestCase):
    """End-to-end 68-sector lifecycle: v0.5.2 (rev=6) -> rev=7 upgrade, close FL23 keeping sound/names, lossless recovery."""

    @staticmethod
    def _build_68_synthetic_recipe():
        recipe = synthetic()
        entries = []
        idx = 0
        # 42 cp_fl23 entries: 24 Gamma identical, 3 Gamma with legacy bytes, 15 native_only
        for i in range(42):
            edit = dict(offset=4, disabled='00000000', enabled='02020202')
            if 24 <= i < 27:
                edit['legacy'] = ['01010101']
            entries.append(dict(
                index=idx, device=2, device_offset=512 * (idx + 1),
                scope='cp_fl23', native_only=(i >= 27),
                unmanaged_sha256=sha(bytes(512)), edits=[edit],
            ))
            idx += 1
        # 13 native_fl23 entries (8 app + 5 wbi)
        for i in range(13):
            entries.append(dict(
                index=idx, device=0 if i < 8 else 1, device_offset=512 * (idx + 1),
                scope='native_fl23', unmanaged_sha256=sha(bytes(512)),
                edits=[dict(offset=4, disabled='00000000', enabled='03030303')],
            ))
            idx += 1
        # 11 resident entries + 2 boot_entry entries last
        for i in range(11):
            entries.append(dict(
                index=idx, device=0, device_offset=512 * (idx + 1),
                scope='resident', unmanaged_sha256=sha(bytes(512)),
                edits=[dict(offset=4, disabled='00000000', enabled='04040404')],
            ))
            idx += 1
        for dev in (0, 1):
            entries.append(dict(
                index=idx, device=dev, device_offset=512 * (idx + 1),
                scope='resident', boot_entry=True, unmanaged_sha256=sha(bytes(512)),
                edits=[dict(offset=4, disabled='00000000', enabled='05050505')],
            ))
            idx += 1
        assert len(entries) == 68
        recipe['entries'] = entries
        recipe['cp_units'] = [dict(
            key=123, bytes=2, before_sha256=sha(b'\0\0'), after_sha256=sha(b'\1\0'),
            edits=[dict(offset=0, disabled='00', enabled='01')],
        )]
        return recipe

    @staticmethod
    def _sector_for(entry, mode):
        buf = bytearray(512)
        edit = entry['edits'][0]
        if mode == 'enabled':
            val = bytes.fromhex(edit['enabled'])
        elif mode == 'legacy':
            val = bytes.fromhex(edit.get('legacy', [edit['enabled']])[0])
        else:
            val = bytes.fromhex(edit['disabled'])
        buf[edit['offset']:edit['offset'] + len(val)] = val
        return bytes(buf)

    def test_v052_upgrade_to_rev7_and_complete_fl23_close_preserving_sound_and_names(self):
        import contextlib
        import contextlib
        import a6700_unlock.fl23_package as module
        from a6700_unlock.custom_sound_capability_package import load_custom_sound_menu_ui_assets

        recipe = self._build_68_synthetic_recipe()
        real_menu = load_custom_sound_menu_ui_assets()
        package = SimpleNamespace(
            recipe=recipe, profile=Profile(recipe),
            manifest=dict(carrier_revision=7),
            carriers={i: bytes([i]) * 1100 for i in range(1, 8)},
            menu_ui=real_menu,
        )
        # Seed exact v0.5.2 (rev=6, flags=7) camera state:
        # 24 Gamma enabled + 3 Gamma legacy + 15 native_only stock + 13 native_fl23 stock + 13 resident enabled
        v052_blocks = []
        for entry in recipe['entries']:
            scope = entry['scope']
            if scope == 'cp_fl23':
                if entry['native_only']:
                    v052_blocks.append(self._sector_for(entry, 'disabled'))
                elif 'legacy' in entry['edits'][0]:
                    v052_blocks.append(self._sector_for(entry, 'legacy'))
                else:
                    v052_blocks.append(self._sector_for(entry, 'enabled'))
            elif scope == 'native_fl23':
                v052_blocks.append(self._sector_for(entry, 'disabled'))
            else:
                v052_blocks.append(self._sector_for(entry, 'enabled'))

        state = dict(
            file_id=(6 << 8) | 7, present=True, mask=1, blocks=list(v052_blocks),
            unit=b'\1\0', menu_state='enabled', gen_present=False,
            events=[], upload=b'', upload_flags=0, wipes=0, clear_pending=0,
        )

        class Channel:
            def __init__(self): self.calls = []
            def send(self, cmd, data):
                self.calls.append((cmd, data))
                if data == struct.pack('<HHH', 0x603, 3, 0x2a4):
                    return (0, b'')
                raise AssertionError('unexpected channel cmd')

        backend = SimpleNamespace(channel=Channel())

        class Fake:
            def __init__(self, p, b, i, d):
                self.package, self.backend, self.directory = p, b, Path(d)
            def blocks(self, old=None, new=None):
                if old is None: return list(state['blocks'])
                if old != state['blocks']: raise DeviceError('stale preimage')
                changed = [i for i, (a, b) in enumerate(zip(old, new)) if a != b]
                state['events'].append(('blocks', len(changed)))
                state['blocks'] = list(new)
                return []
            def cp_unit(self, row, value=None):
                if value is not None: state['unit'] = bytes(value); return b''
                return state['unit']
            def units(self): return [state['unit']]
            def selection(self): return 0
            def ap_values(self): return {}
            def file(self, op=0, offset=0, data=b'', length=0, flags=1):
                if op == 7:
                    state['gen_present'] = True; state['events'].append(('gen-ensure',))
                    return dict(present=True, created=True, mask=3, file_id=0, flags=0, revision=0, data=b'')
                if op == 8:
                    state['gen_present'] = False; state['events'].append(('gen-clear',))
                    return dict(present=False, created=False, mask=0, file_id=0, flags=0, revision=0, data=b'')
                if op == 5:
                    return dict(present=state['present'], mask=state['mask'], flags=state['file_id'] & 7,
                                file_id=state['file_id'], revision=state['file_id'] >> 8 or 7, data=b'')
                if op == 1:
                    state['upload'] = b''; state['upload_flags'] = flags or 1
                elif op == 2:
                    state['upload'] += data
                elif op == 3:
                    ef = flags or state['upload_flags']
                    assert state['upload'] == package.carriers[ef]
                    state.update(file_id=ef, present=True, mask=1)
                    state['events'].append(('file-commit', ef))
                ident = state['file_id']
                actual = ident & 7
                rev = ident >> 8 or 7
                return dict(present=state['present'], flags=actual, file_id=ident, revision=rev,
                            mask=state['mask'], owned_mask=state['mask'],
                            data=package.carriers[actual][offset:offset + length] if length and actual else b'')
            def inspect_menu_ui(self): return dict(state=state['menu_state'], parts=[])
            def apply_menu_ui(self, *args): raise AssertionError('menu_ui must not change during FL23 upgrade/close')
            def wipe_csnd(self): raise AssertionError('wipe_csnd must not run while custom_shutter_sound stays enabled')
            def clear_pending_autoload(self):
                state['clear_pending'] += 1; state['events'].append(('clear-pending',))
                return dict(status=0, markers_cleared=True)

        @contextlib.contextmanager
        def files(*_, **_kwargs): yield None

        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(module, 'Session', Fake), \
             mock.patch.object(module, 'service_files', files):
            # 1. Inspect recognizes v0.5.2 (rev=6) as enabled + update_available=True
            ins = module.perform_options(package, backend, 'inspect', Path(tmp), lambda _: None)
            self.assertEqual(ins['status'], 'inspected')
            fl23_row = next(r for r in ins['plan']['features'] if r['id'] == 'fl23')
            self.assertEqual(fl23_row['state'], 'enabled')
            self.assertEqual(fl23_row['installed_revision'], 6)
            self.assertEqual(fl23_row['target_revision'], 7)
            self.assertTrue(fl23_row['update_available'])

            # 2. Upgrade v0.5.2 -> rev=7 via unlock ['fl23'] (preserves cp_units, creates fl23gen, updates 18 CP + 13 native + 2 boot)
            up = module.perform_options(package, backend, 'unlock', Path(tmp), lambda _: None, ['fl23'])
            self.assertEqual(up['status'], 'completed', up)
            self.assertTrue(up['package_updated'])
            self.assertTrue(state['gen_present'])
            self.assertEqual(state['file_id'], 7)
            self.assertEqual(backend.channel.calls, [])
            # Every single one of the 68 entries must now be enabled!
            for idx, entry in enumerate(recipe['entries']):
                self.assertEqual(state['blocks'][idx], self._sector_for(entry, 'enabled'))
            self.assertIn(('gen-ensure',), state['events'])
            self.assertIn(('blocks', 33), state['events'])  # 3 legacy CP + 15 new CP + 13 native + 2 boot_entry

            # 3. Close ONLY fl23 on rev=7 -> withdraws ALL 42 CP + 13 native_fl23 + /setting/fl23gen, keeps names + sound!
            state['events'].clear()
            cl = module.perform_options(package, backend, 'close', Path(tmp), lambda _: None, ['fl23'])
            self.assertEqual(cl['status'], 'completed', cl)
            self.assertFalse(state['gen_present'])
            self.assertEqual(state['file_id'], 6)
            self.assertEqual(state['unit'], b'\0\0')
            self.assertIn(('gen-clear',), state['events'])
            for idx, entry in enumerate(recipe['entries']):
                expected_mode = 'disabled' if entry['scope'] in ('cp_fl23', 'native_fl23') else 'enabled'
                self.assertEqual(state['blocks'][idx], self._sector_for(entry, expected_mode))
            self.assertEqual({r['id']: r['state'] for r in cl['final_features']},
                             {'fl23': 'disabled', 'creative_look_names': 'enabled', 'custom_shutter_sound': 'enabled'})

            # 4. Lossless recovery on v0.5.2 (rev=6, flags=7) upgrades to rev=7 + ensures fl23gen + clears lock, 0 menu/wipe/cp_unit writes
            state.update(file_id=(6 << 8) | 7, blocks=list(v052_blocks), unit=b'\1\0', gen_present=False, events=[])
            backend.channel.calls.clear()
            rec = module.perform_options(package, backend, 'recover-custom-sound', Path(tmp), lambda _: None)
            self.assertEqual(rec['status'], 'completed', rec)
            self.assertTrue(rec['package_updated'])
            self.assertTrue(rec['markers_cleared'])
            self.assertTrue(state['gen_present'])
            self.assertEqual(state['file_id'], 7)
            self.assertEqual(backend.channel.calls, [])
            for idx, entry in enumerate(recipe['entries']):
                self.assertEqual(state['blocks'][idx], self._sector_for(entry, 'enabled'))


if __name__=='__main__':unittest.main()


class RejectionPresentationTests(unittest.TestCase):
    def test_rev12_to_rev13_custom_sound_in_place_upgrade_all_combinations(self):
        """All 8 rev=12 custom-sound combinations upgrade in-place without wiping audio or requiring close+reinstall; rev<12 keeps reinstall_required."""
        import contextlib
        import a6700_unlock.fl23_package as module
        from a6700_unlock.reinstallation import plan_reinstallation

        package = module.Package()
        self.assertEqual(package.manifest['carrier_revision'], 13)
        masks = list(package.profile.masks())
        orig_sha = module.sha

        # Construct distinct deterministic sectors per entry & map their digests to recipe hashes
        sector_by_mode = {}
        digest_override = {}
        for idx, (entry, mask) in enumerate(zip(package.profile.entries, masks)):
            # Unique unmanaged tag outside edits so normalized bytes never collide across entries
            base = bytearray(512)
            for pos in range(512):
                if not (mask[pos // 8] & (1 << (pos % 8))):
                    base[pos] = (idx + 1) & 0xFF
                    break
            norm = bytes(0 if mask[i // 8] & (1 << (i % 8)) else v for i, v in enumerate(base))
            digest_override[norm] = entry['unmanaged_sha256']
            for mode in ('disabled', 'enabled'):
                raw = bytearray(base)
                for edit in entry['edits']:
                    val = bytes.fromhex(edit[mode])
                    raw[edit['offset']:edit['offset'] + len(val)] = val
                sector_by_mode[(idx, mode)] = bytes(raw)
                if 'sector_states' in entry:
                    target_hash = next(h for h, st in entry['sector_states'].items() if st == mode)
                    digest_override[bytes(raw)] = target_hash
            if 'sector_states' in entry:
                prev_hash = next(h for h, st in entry['sector_states'].items() if st == 'previous')
                raw_prev = bytearray(base)
                for edit in entry['edits']:
                    n = len(bytes.fromhex(edit['enabled']))
                    raw_prev[edit['offset']:edit['offset'] + n] = bytes([0x5A]) * n
                sector_by_mode[(idx, 'previous')] = bytes(raw_prev)
                digest_override[bytes(raw_prev)] = prev_hash

        def build_blocks(flags, rev):
            out = []
            for idx, entry in enumerate(package.profile.entries):
                scope = module._entry_scope(entry)
                if scope in ('cp_fl23', 'native_fl23'):
                    if not (flags & 1):
                        mode = 'disabled'
                    elif rev == 12 and 'sector_states' in entry and any(
                        h in module._REV12_CUSTOM_SOUND_CP_PREVIOUS_DIGESTS
                        for h, st in entry['sector_states'].items() if st == 'previous'
                    ):
                        mode = 'previous'
                    elif rev < 12 and 'sector_states' in entry:
                        mode = 'previous'
                    else:
                        mode = 'enabled'
                else:
                    mode = 'enabled' if flags else 'disabled'
                out.append(sector_by_mode[(idx, mode)])
            return out

        def run_case(flags, rev, *, allow_writes=False):
            if flags == 0:
                initial_file_id = 0
            elif rev == 12 and not (flags & 4):
                # v0.5.5 non-sound carriers (1,2,3,8,9,10,11) are bit-for-bit identical to rev=13
                initial_file_id = flags
            elif rev == 13:
                initial_file_id = flags
            else:
                initial_file_id = (rev << 8) | flags
            if initial_file_id:
                self.assertIn(initial_file_id, package.file_specs)
            unit_specs = package.recipe['cp_units']
            unit_map = {}
            units = []
            for i, spec in enumerate(unit_specs):
                size = max((e['offset'] + len(bytes.fromhex(e['disabled'])) for e in spec['edits']), default=16)
                buf_dis = bytearray(size)
                buf_en = bytearray(size)
                for e in spec['edits']:
                    d = bytes.fromhex(e['disabled'])
                    en = bytes.fromhex(e['enabled'])
                    buf_dis[e['offset']:e['offset'] + len(d)] = d
                    buf_en[e['offset']:e['offset'] + len(en)] = en
                b_dis, b_en = bytes(buf_dis), bytes(buf_en)
                unit_map[b_dis] = spec['before_sha256']
                unit_map[b_en] = spec['after_sha256']
                units.append(b_en if (flags & 1) else b_dis)
            state = dict(
                file_id=initial_file_id,
                blocks=build_blocks(flags, rev),
                units=units,
                gen_present=bool(flags & 1),
                menu_state='enabled' if (flags & 4) else 'disabled',
                uploaded=[],
            )

            def fake_sha(data):
                key = bytes(data)
                if key in unit_map:
                    return unit_map[key]
                if key in digest_override:
                    return digest_override[key]
                return orig_sha(data)

            class FakeSession:
                def __init__(self, pkg, _backend, _invoke, _run):
                    self.package = pkg
                    self.directory = _run
                    self.backend = SimpleNamespace(channel=SimpleNamespace(send=lambda *a: (0, b'')))
                def blocks(self, before=None, after=None):
                    if before is not None:
                        assert state['blocks'] == before
                        state['blocks'] = list(after)
                    return list(state['blocks'])
                def units(self): return list(state['units'])
                def selection(self): return dict(current=0, mr=[0, 0, 0])
                def cp_unit(self, spec, new_val=None):
                    idx = unit_specs.index(spec)
                    if new_val is not None:
                        state['units'][idx] = new_val
                    return state['units'][idx]
                def ap_values(self): return {}
                def cine_ei_values(self): return dict(log_shooting=0, movie_keys={})
                def file(self, op=4, offset=0, data=b'', *, length=0, flags=0):
                    if op == 5:
                        return dict(mask=1 if state['file_id'] else 0)
                    if op in (7, 8):
                        state['gen_present'] = (op == 7)
                        return dict(status=0)
                    if op == 4:
                        if not state['file_id']:
                            return dict(present=False, flags=0, revision=0, owned_mask=0)
                        spec = package.file_specs[state['file_id']]
                        return dict(present=True, flags=spec['flags'],
                                    revision=spec['revision'], owned_mask=1)
                    if op == 1:
                        state['uploaded'].clear()
                        return dict(status=0)
                    if op == 2:
                        state['uploaded'].append((offset, data))
                        return dict(status=0)
                    if op == 3:
                        total = max(off + len(chunk) for off, chunk in state['uploaded'])
                        buf = bytearray(total)
                        for off, chunk in sorted(state['uploaded']):
                            buf[off:off + len(chunk)] = chunk
                        assert bytes(buf) == package.carriers[flags]
                        state['file_id'] = flags
                        state['uploaded'].clear()
                        return dict(status=0)
                    if op == 0:
                        return dict(data=package.carriers[state['file_id']][offset:offset + length])
                    raise AssertionError(f'unexpected file op {op}')
                def inspect_menu_ui(self): return dict(state=state['menu_state'], parts=[])
                def apply_menu_ui(self, act, prog=None):
                    if not allow_writes:
                        raise AssertionError('menu_ui must not be touched during rev12->13 upgrade')
                    state['menu_state'] = 'enabled' if act == 'unlock' else 'disabled'
                    return 23
                def wipe_csnd(self):
                    if not allow_writes:
                        raise AssertionError('wipe_csnd must NOT wipe 10 user audio slots during rev12->13 upgrade')

            @contextlib.contextmanager
            def fake_files(*_, **_kwargs):
                yield None

            return state, FakeSession, fake_files, fake_sha

        # All 8 rev=12 custom-sound combinations upgrade in-place without close/wipe
        for flags in (4, 5, 6, 7, 12, 13, 14, 15):
            with self.subTest(rev=12, flags=flags):
                state, FakeSession, fake_files, fake_sha = run_case(flags, 12)
                with tempfile.TemporaryDirectory() as tmp, \
                     mock.patch.object(module, 'Session', FakeSession), \
                     mock.patch.object(module, 'service_files', fake_files), \
                     mock.patch.object(module, 'sha', fake_sha):
                    ins = module.perform_options(package, None, 'inspect', Path(tmp), lambda _: None)
                    self.assertEqual(ins['status'], 'inspected', ins)
                    feats = ins['plan']['features']
                    cs = next(r for r in feats if r['id'] == 'custom_shutter_sound')
                    self.assertEqual(cs['state'], 'enabled')
                    self.assertEqual(cs['observed_carrier_revision'], 12)
                    self.assertEqual(cs['carrier_revision_label'], '历史载体')
                    self.assertTrue(cs['update_available'])
                    self.assertTrue(cs['in_place_update'])
                    self.assertFalse(cs['reinstall_required'])
                    # Non-custom-sound features are already identical to rev=13:
                    # they MUST NOT prompt for update or reinstall!
                    for other in feats:
                        if other['id'] == 'custom_shutter_sound':
                            continue
                        self.assertFalse(other.get('update_available', False), (flags, other))
                        self.assertFalse(other.get('reinstall_required', False), (flags, other))
                        self.assertFalse(other.get('in_place_update', False), (flags, other))
                        if other['state'] == 'enabled':
                            self.assertEqual(other.get('carrier_revision_label'), '本版载体', (flags, other))
                    self.assertIsNone(plan_reinstallation(feats, ['custom_shutter_sound']))

                    up = module.perform_options(package, None, 'unlock', Path(tmp), lambda _: None, ['custom_shutter_sound'])
                    self.assertEqual(up['status'], 'completed', up)
                    self.assertTrue(up['verified'])
                    self.assertTrue(up['package_updated'])
                    self.assertEqual(state['file_id'], flags)
                    for idx, entry in enumerate(package.profile.entries):
                        if 'sector_states' in entry:
                            expected = 'enabled' if (flags & 1) else 'disabled'
                            self.assertEqual(state['blocks'][idx], sector_by_mode[(idx, expected)])
                    cs_after = next(r for r in up['final_features'] if r['id'] == 'custom_shutter_sound')
                    self.assertFalse(cs_after.get('update_available', False))
                    self.assertEqual(cs_after['observed_carrier_revision'], 13)

        # All 7 rev=12 NON-custom-sound combinations (e.g. FL23+Cine EI flags=9) show ZERO updates
        for flags in (1, 2, 3, 8, 9, 10, 11):
            with self.subTest(rev=12, non_sound_flags=flags):
                state, FakeSession, fake_files, fake_sha = run_case(flags, 12)
                with tempfile.TemporaryDirectory() as tmp, \
                     mock.patch.object(module, 'Session', FakeSession), \
                     mock.patch.object(module, 'service_files', fake_files), \
                     mock.patch.object(module, 'sha', fake_sha):
                    ins = module.perform_options(package, None, 'inspect', Path(tmp), lambda _: None)
                    self.assertEqual(ins['status'], 'inspected', ins)
                    feats = ins['plan']['features']
                    for row in feats:
                        self.assertFalse(row.get('update_available', False), (flags, row))
                        self.assertFalse(row.get('reinstall_required', False), (flags, row))
                        self.assertFalse(row.get('in_place_update', False), (flags, row))
                        if row['state'] == 'enabled':
                            self.assertEqual(row.get('carrier_revision_label'), '本版载体', (flags, row))
                    self.assertIsNone(plan_reinstallation(feats, ['fl23', 'cine_ei']))

        # Any single feature or combination (all 15 subsets, e.g. FL23+Cine EI = 9) installs cleanly from stock
        # and incremental rev=12 -> rev=13 combination additions work in-place without forcing reinstall
        bit_to_id = ((1, 'fl23'), (2, 'creative_look_names'), (4, 'custom_shutter_sound'), (8, 'cine_ei'))
        for target_flags in range(1, 16):
            chosen = [fid for bit, fid in bit_to_id if target_flags & bit]
            with self.subTest(stock_to_flags=target_flags, chosen=chosen):
                state, FakeSession, fake_files, fake_sha = run_case(0, 13, allow_writes=True)
                with tempfile.TemporaryDirectory() as tmp, \
                     mock.patch.object(module, 'Session', FakeSession), \
                     mock.patch.object(module, 'service_files', fake_files), \
                     mock.patch.object(module, 'sha', fake_sha):
                    res = module.perform_options(package, None, 'unlock', Path(tmp), lambda _: None, chosen)
                    self.assertEqual(res['status'], 'completed', res)
                    self.assertTrue(res['verified'])
                    self.assertEqual(res['after_flags'], target_flags)
                    for bit, fid in bit_to_id:
                        row = next(r for r in res['final_features'] if r['id'] == fid)
                        self.assertEqual(row['state'], 'enabled' if (target_flags & bit) else 'disabled')
                        self.assertFalse(row.get('update_available', False))

        # Incremental add on rev=12: FL23 (flags=1, rev=12) + add Cine EI -> FL23+Cine EI (flags=9, rev=13) in-place
        state, FakeSession, fake_files, fake_sha = run_case(1, 12, allow_writes=True)
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(module, 'Session', FakeSession), \
             mock.patch.object(module, 'service_files', fake_files), \
             mock.patch.object(module, 'sha', fake_sha):
            res = module.perform_options(package, None, 'unlock', Path(tmp), lambda _: None, ['cine_ei'])
            self.assertEqual(res['status'], 'completed', res)
            self.assertTrue(res['verified'])
            self.assertEqual(res['after_flags'], 9)
            by_id = {r['id']: r for r in res['final_features']}
            self.assertEqual(by_id['fl23']['state'], 'enabled')
            self.assertEqual(by_id['cine_ei']['state'], 'enabled')
            self.assertEqual(by_id['creative_look_names']['state'], 'disabled')
            self.assertEqual(by_id['custom_shutter_sound']['state'], 'disabled')

        # Incremental add on rev=12: FL23+Cine EI (flags=9, v0.5.5 CP) + add custom_shutter_sound -> flags=13 (rev=13 CP+carrier)
        state, FakeSession, fake_files, fake_sha = run_case(9, 12, allow_writes=True)
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(module, 'Session', FakeSession), \
             mock.patch.object(module, 'service_files', fake_files), \
             mock.patch.object(module, 'sha', fake_sha):
            res = module.perform_options(package, None, 'unlock', Path(tmp), lambda _: None, ['custom_shutter_sound'])
            self.assertEqual(res['status'], 'completed', res)
            self.assertTrue(res['verified'])
            self.assertEqual(res['after_flags'], 13)
            for idx, entry in enumerate(package.profile.entries):
                if 'sector_states' in entry:
                    self.assertEqual(state['blocks'][idx], sector_by_mode[(idx, 'enabled')])

        # Older rev=11 still requires explicit close+reinstall migration
        state, FakeSession, fake_files, fake_sha = run_case(7, 11)
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(module, 'Session', FakeSession), \
             mock.patch.object(module, 'service_files', fake_files), \
             mock.patch.object(module, 'sha', fake_sha):
            ins = module.perform_options(package, None, 'inspect', Path(tmp), lambda _: None)
            self.assertEqual(ins['status'], 'inspected', ins)
            feats = ins['plan']['features']
            cs = next(r for r in feats if r['id'] == 'custom_shutter_sound')
            self.assertTrue(cs['update_available'])
            self.assertTrue(cs['reinstall_required'])
            self.assertFalse(cs.get('in_place_update', False))
            self.assertIsNotNone(plan_reinstallation(feats, ['custom_shutter_sound']))

    def test_native_rejection_keeps_scalars_without_exporting_sector_bytes(self):
        from a6700_unlock.fl23_package import _transaction_rejection
        message = str(_transaction_rejection('FL23 固定事务拒绝', dict(
            status=1, error='preimage changed', failed_index=40, touched=0,
            rolled_back=False, sectors=[b'PRIVATE-SECTOR' * 512])))
        self.assertIn("'failed_index': 40", message)
        self.assertIn("'touched': 0", message)
        self.assertIn('保留本次记录', message)
        self.assertNotIn('PRIVATE-SECTOR', message)
        self.assertLess(len(message), 350)


@unittest.skipUnless(native.AVAILABLE, 'native emulator unavailable')
class GuardDiagnosticNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        cls.recipe = synthetic()
        cls.recipe['guards'] = [dict(device=0, device_offset=243794432,
                                    ignored_offsets=list(range(360,512)), sha256=sha(bytes(512)))]
        cls.recipe.pop('profile_sha256')
        cls.recipe['profile_sha256'] = sha(json.dumps(cls.recipe,sort_keys=True,separators=(',',':')).encode())
        (cls.base/'recipe.json').write_text(json.dumps(cls.recipe))
        (cls.base/'carrier.bin').write_bytes(b'x'*1100)
        builder.build(cls.base/'recipe.json', cls.base/'carrier.bin',
                      ROOT/'src/a6700_unlock/native/fl23_sha256.h',destination=cls.base/'out')

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def execute(self, writing, target=None, guard=None):
        recipe=self.recipe;profile=Profile(recipe)
        zero=bytes(512);after=bytearray(zero);after[4]=1
        config=request(profile,b'n'*16,[zero] if writing else None,[bytes(after)] if writing else None)
        machine_profile=SimpleNamespace(entries=recipe['entries']+[recipe['guards'][0]],
                                        data=dict(devices=recipe['devices']))
        vm=native.Machine(machine_profile,(self.base/'out'/('writer.elf' if writing else 'reader.elf')).read_bytes(),
                          config,[target if target is not None else zero,guard if guard is not None else zero])
        raw=vm.run()
        from a6700_unlock.fl23_package import transaction_reply, transaction_failure_context
        result=transaction_reply(raw,b'n'*16,0 if writing else 1,recipe)
        return vm,raw,result,transaction_failure_context(recipe,result,writing)

    def test_reader_and_writer_report_actual_guard_hash_before_any_write(self):
        changed=bytearray(512);changed[100]=7
        for writing in (False,True):
            vm,raw,result,detail=self.execute(writing,guard=bytes(changed))
            self.assertEqual(result['status'],1)
            self.assertEqual(result['touched'],0)
            self.assertEqual(vm.write_count,0)
            self.assertEqual(detail['phase'],'preflight')
            self.assertEqual(detail['guard_index'],0)
            self.assertEqual(detail['device_offset'],243794432)
            self.assertEqual(detail['expected_sha256'],sha(bytes(512)))
            self.assertEqual(detail['actual_sha256'],sha(changed))
            self.assertEqual(detail['hash_scope'],'normalized')
            self.assertEqual(len(raw),44+(0 if writing else 512)+112)
            with self.assertRaises(DeviceError):
                from a6700_unlock.fl23_package import transaction_reply
                transaction_reply(raw,b'x'*16,0 if writing else 1,self.recipe)

    def test_unused_padding_is_accepted_without_modifying_guard_or_accepting_live_data(self):
        padding=bytearray(512);padding[400:420]=b'deleted-temp.so'.ljust(20,b'!')
        for writing in (False,True):
            vm,raw,result,detail=self.execute(writing,guard=bytes(padding))
            self.assertEqual(result['status'],0)
            self.assertIsNone(detail)
            self.assertEqual(bytes(vm.blocks[(0,243794432)]),bytes(padding))
        padding[328]=36  # A changed live rec_len is outside the padding rule.
        vm,raw,result,detail=self.execute(False,guard=bytes(padding))
        self.assertEqual(result['status'],1)
        self.assertEqual(vm.write_count,0)
        self.assertEqual(detail['actual_raw_sha256'],sha(padding))
        self.assertNotEqual(detail['actual_sha256'],detail['actual_raw_sha256'])

    def test_writer_preimage_refusal_is_separate_from_guard_failure(self):
        changed=bytearray(512);changed[4]=1
        vm,raw,result,detail=self.execute(True,target=bytes(changed))
        self.assertEqual(result['status'],1);self.assertEqual(vm.write_count,0)
        self.assertEqual(detail['entry_index'],0)
        self.assertEqual(detail['comparison'],'preimage')
        self.assertEqual(detail['hash_scope'],'raw')
        self.assertEqual(detail['actual_sha256'],sha(changed))

    def test_bundled_superblock_guard_reports_raw_hash_before_any_write(self):
        from a6700_unlock.fl23_package import transaction_reply, transaction_failure_context

        package = Package()
        recipe = package.recipe
        guard = recipe['guards'][0]
        self.assertEqual((guard['device'], guard['device_offset'], guard['ignored_offsets']), (0, 1024, []))
        sector = bytearray(512)
        sector[56:58] = b'\x53\xef'
        sector[44:54] = bytes.fromhex('64010000640100000400')
        machine_profile = SimpleNamespace(entries=[guard], data={'devices': recipe['devices']})
        nonce = b'n' * 16
        targets = [bytes(512)] * len(package.profile.entries)
        for name in ('reader', 'writer'):
            with self.subTest(payload=name):
                writing = name == 'writer'
                config = request(package.profile, nonce, targets, targets) if writing else request(package.profile, nonce)
                vm = native.Machine(machine_profile, package.payloads[name], config, [sector])
                result = transaction_reply(vm.run(), nonce, 0 if writing else len(targets), recipe)
                diagnostic = transaction_failure_context(recipe, result, writing)
                self.assertEqual(result['status'], 1)
                self.assertEqual(result['touched'], 0)
                self.assertEqual(vm.write_count, 0)
                self.assertEqual(diagnostic['guard_index'], 0)
                self.assertEqual(diagnostic['hash_scope'], 'raw')
                self.assertEqual(diagnostic['expected_sha256'], guard['sha256'])
                self.assertEqual(diagnostic['actual_sha256'], sha(sector))
                self.assertEqual(diagnostic['actual_raw_sha256'], sha(sector))

    def test_duplicate_guard_alias_is_rejected_and_legacy_index_is_decoded(self):
        from copy import deepcopy
        from a6700_unlock.fl23_package import transaction_failure_context
        duplicate=deepcopy(self.recipe);duplicate['guards']*=2
        with self.assertRaisesRegex(ValueError,'Duplicate FL23 guard'):
            builder.header(duplicate)
        recipe=json.loads((ROOT/'src/a6700_unlock/data/fl23/recipe.json').read_text())
        detail=transaction_failure_context(recipe,dict(failed_index=713))
        self.assertEqual(detail['guard_index'],645)
        self.assertEqual(detail['device_offset'],243794432)
        self.assertIsNone(detail['actual_sha256'])
