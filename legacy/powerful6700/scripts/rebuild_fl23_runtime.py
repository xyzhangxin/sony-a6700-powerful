"""Rebuild the shipped frozen FL23 runtime without research data or camera.

Uses included C/assembly/link scripts, clang, aarch64-elf-ld and pyelftools.
Refuses source or generated-byte mismatch instead of silently replacing the
installed package. Build output is always a separate new directory.

The /setting/fl23 carrier flags select boot-resident features:
1 FL2/FL3, 2 Creative Look names, 4 custom shutter sound. Flags 1..3 are the
original single stages; 4..7 link the unchanged custom-sound stage after the
1..3 stage through one fixed sequencing wrapper (combined/wrapper.c).

``--refresh-manifest`` is a maintainer action: it recompiles the reviewed
sources and rewrites only the generated digests, receipt and carrier.bin of
that variant. Normal rebuilds never modify package data.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

from elftools.elf.elffile import ELFFile
from fl23_container import pack

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'src/a6700_unlock/data/fl23'
FLAGS=(1,2,3,4,5,6,7,8,9,10,11,12,13,14,15)
CUSTOM_BIT=4
CINE_EI_BIT=8
CARRIER_CAPACITY=2097664
sha=lambda data:hashlib.sha256(data).hexdigest()
STAGE_FLAGS=['-Oz','-Wall','-Werror','-Wno-logical-op-parentheses','-ffunction-sections','-fdata-sections',
    '-fPIC','-fvisibility=hidden','-ffreestanding','-fno-builtin','-fno-stack-protector',
    '-mgeneral-regs-only','-mstrict-align','-mno-outline-atomics']
CINE_CORE_FLAGS=['-O2','-Wall','-Werror','-Wno-logical-op-parentheses','-Wno-unused-function',
    '-fPIC','-fvisibility=hidden','-ffreestanding','-fno-builtin','-fno-stack-protector',
    '-mgeneral-regs-only','-mstrict-align','-mno-outline-atomics']


def run(args,work):subprocess.run(args,cwd=work,check=True)


def tools():
    clang=shutil.which('clang');linker=shutil.which('aarch64-elf-ld') or shutil.which('ld.lld')
    if not clang or not linker:raise RuntimeError('clang and an AArch64 ELF linker are required')
    return clang,linker


def objcopy_tool():
    tool=shutil.which('aarch64-elf-objcopy') or shutil.which('llvm-objcopy')
    if not tool:raise RuntimeError('aarch64-elf-objcopy or llvm-objcopy is required')
    return tool


def flat(raw):
    elf=ELFFile(io.BytesIO(raw))
    sections=[s for s in elf.iter_sections() if s['sh_flags']&2 and s['sh_size']]
    if any(s['sh_flags']&1 or s['sh_type']=='SHT_NOBITS' for s in sections):raise ValueError('Mutable flat section')
    if any(s['sh_type'] in ('SHT_REL','SHT_RELA','SHT_RELR') and s['sh_size'] for s in sections):raise ValueError('Flat stage relocation')
    if any(p['p_type'] in ('PT_INTERP','PT_TLS','PT_DYNAMIC') for p in elf.iter_segments()):raise ValueError('Flat stage dynamic segment')
    start=min(s['sh_addr'] for s in sections);end=max(s['sh_addr']+s['sh_size'] for s in sections);blob=bytearray(end-start)
    for s in sections:blob[s['sh_addr']-start:s['sh_addr']-start+s['sh_size']]=s.data()
    if start or elf.header.e_entry!=start:raise ValueError('Flat stage entry is not at offset 0')
    return bytes(blob)


def compile_role(role,source,meta,output,check=True):
    clang,linker=tools()
    with tempfile.TemporaryDirectory(prefix='powerful-fl23-'+role+'-') as tmp:
        work=Path(tmp)
        for f in source.iterdir():
            if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,work/f.name)
        if role in ('resident','stage'):
            name='resident' if role=='resident' else 'stage'
            run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c',name+'.c','-o',name+'.o'],work)
            objects=[name+'.o']
            if role=='resident':
                run([clang,'-target','aarch64-none-elf','-c','trigger.S','-o','trigger.o'],work);objects.append('trigger.o')
            entry='fl23_a1_trigger_entry' if role=='resident' else 'fl23_a1_stage_entry'
            run([linker,'-T',name+'.ld','--gc-sections','--build-id=none',
                '--defsym=fl23_a1_trigger_resume='+hex(meta['trigger_resume']),'-e',entry,'-o',name+'.elf',*objects],work)
            raw=(work/(name+'.elf')).read_bytes();elf=ELFFile(io.BytesIO(raw))
            sections=[s for s in elf.iter_sections() if s['sh_flags']&2 and s['sh_size']]
            if any(s['sh_flags']&1 or s['sh_type']=='SHT_NOBITS' for s in sections):raise ValueError('Mutable flat section')
            start=min(s['sh_addr'] for s in sections);end=max(s['sh_addr']+s['sh_size'] for s in sections);blob=bytearray(end-start)
            for s in sections:blob[s['sh_addr']-start:s['sh_addr']-start+s['sh_size']]=s.data()
            generated={name+'.elf':raw,name+'.bin':bytes(blob)}
        elif role=='core' or role in ('names-module','names-bootstrap'):
            spec=meta['roles'][role]
            source_name=spec.get('source','core.c');entry=spec.get('entry','fl23_self_publish_core');stem=spec.get('stem','core')
            run([clang,'-target','aarch64-none-elf','-O2','-mgeneral-regs-only','-mstrict-align',
                '-fPIC','-fvisibility=hidden','-ffreestanding','-fno-builtin','-fno-stack-protector',
                '-I',str(work),'-c',source_name,'-o','component.o'],work)
            run([linker,'-shared','-Bsymbolic','-z','defs','-z','noexecstack','-z','max-page-size=4096',
                '--build-id=none','--entry='+entry,'-o',stem+'.elf','component.o'],work)
            raw=(work/(stem+'.elf')).read_bytes();container,_=pack(raw,entry)
            generated={stem+'.elf':raw,stem+'.a1':container}
        elif role=='worker':
            for name in ('thread','loader'):
                run([clang,'-target','aarch64-none-elf','-O2','-Wall','-Werror','-Wno-logical-op-parentheses',
                    '-fPIC','-ffreestanding','-fno-builtin','-fno-stack-protector','-mgeneral-regs-only',
                    '-mno-outline-atomics','-c',name+'.c','-o',name+'.o'],work)
            run([linker,'-shared','-Bsymbolic','-z','defs','-z','noexecstack','--build-id=none','-o','thread.elf','thread.o','loader.o'],work)
            raw=(work/'thread.elf').read_bytes();container,_=pack(raw,'fl23_a1_thread_start')
            generated={'thread.elf':raw,'thread.a1':container}
        elif role=='attach-coordinator':
            run([clang,'-target','aarch64-none-elf','-O2','-mgeneral-regs-only','-mstrict-align',
                '-fPIC','-fvisibility=hidden','-ffreestanding','-fno-builtin','-fno-stack-protector',
                '-I',str(work),'-c','coordinator.c','-o','coordinator.o'],work)
            run([linker,'-shared','-Bsymbolic','-z','defs','-z','noexecstack','-z','max-page-size=4096',
                '--build-id=none','--entry=csnd_autoload_start','-o','coordinator.elf','coordinator.o'],work)
            raw=(work/'coordinator.elf').read_bytes();container,_=pack(raw,'csnd_autoload_start')
            generated={'coordinator.elf':raw,'coordinator.a1':container}
        elif role=='cine-ei-core':
            run([clang,'-target','aarch64-none-elf',*CINE_CORE_FLAGS,
                '-I',str(work),'-c','cine_ei_boot_core.c','-o','cine_ei_boot_core.o'],work)
            run([linker,'-shared','-Bsymbolic','-z','defs','-z','noexecstack','-z','max-page-size=4096',
                '--build-id=none','--entry=fl23_cine_ei_publish_core','-o','cine_ei_boot_core.elf','cine_ei_boot_core.o'],work)
            raw=(work/'cine_ei_boot_core.elf').read_bytes();container,_=pack(raw,'fl23_cine_ei_publish_core')
            generated={'cine_ei_boot_core.elf':raw,'cine_ei_boot_core.a1':container}
        else:raise ValueError('Unknown runtime role')
        for name,data in generated.items():
            if check and sha(data)!=meta['roles'][role]['outputs'][name]:raise ValueError('Rebuilt runtime differs: '+role+'/'+name)
            target=output/role;target.mkdir(exist_ok=True);(target/name).write_bytes(data)
        return generated


def native_joint_source(flags, meta):
    base=flags&7
    dedicated=meta.get('dedicated_fl23_stage', False)
    if type(dedicated) is not bool or (dedicated and base not in (5,7)):
        raise ValueError('Invalid dedicated FL23 stage selection')
    return variant_dir(base)/'stage' if dedicated else primary_source(base)


def native_joint_files(flags, meta=None):
    base=flags&7
    nj=BASE/'native-joint'
    roots=[nj, nj/'ap-worker', nj/'apply-saved', native_joint_source(flags, meta or {})]
    if (variant_dir(base)/'core').is_dir() and base not in (1,3):
        roots.append(variant_dir(base)/'core')
    if base == 7 and (variant_dir(7)/'main').is_dir():
        roots.append(variant_dir(7)/'main')
    if base==1:
        roots.extend([BASE/'runtime/resident', BASE/'runtime/core', BASE/'runtime/main'])
    elif base==3:
        roots.extend([BASE/'variants/3/runtime/core', BASE/'variants/3/runtime/main'])
    if flags&CUSTOM_BIT:
        roots.extend([nj/'pin-stage', nj/'attach-stage', nj/'attach-coordinator'])
    if flags&CINE_EI_BIT:
        roots.append(BASE/'cine-ei')
    return {str(p.relative_to(BASE)):sha(p.read_bytes()) for root in roots for p in sorted(root.iterdir())
        if p.is_file() and not p.name.startswith('._')}


def compile_native_joint(flags,meta,output,check=True,*,fl23_stage_source=None,wrapper_source=None,pin_source=None):
    """Compile the unified native startup stage for FL23 combinations (flags 1, 3, 5, 7, 9, 11, 13, 15)."""
    if check and (fl23_stage_source is not None or wrapper_source is not None or pin_source is not None):
        raise ValueError('An offline FL23 stage or wrapper cannot replace a packaged rebuild')
    if fl23_stage_source is None:
        fl23_stage_source=native_joint_source(flags,meta)
    if check and meta.get('dedicated_fl23_stage'):
        actual={str(p.relative_to(BASE)):sha(p.read_bytes()) for p in fl23_stage_source.iterdir()
                if p.is_file() and not p.name.startswith('._')}
        prefix=str(fl23_stage_source.relative_to(BASE))+'/'
        expected={name:digest for name,digest in meta['files'].items() if name.startswith(prefix)}
        if not actual or actual!=expected:
            raise ValueError('Dedicated FL23 stage source differs')
    clang,linker=tools();objcopy=objcopy_tool()
    nj=BASE/'native-joint'
    with_sound=1 if (flags&CUSTOM_BIT) else 0
    with_cine=1 if (flags&CINE_EI_BIT) else 0
    with tempfile.TemporaryDirectory(prefix='powerful-fl23-native-joint-') as tmp:
        work=Path(tmp)
        for name in ('joint.ld','boot-abi.h'):
            shutil.copyfile(nj/name,work/name)
        default_wrapper=BASE/'cine-ei/joint-wrapper.c' if with_cine else nj/'wrapper.c'
        shutil.copyfile(wrapper_source if wrapper_source is not None else default_wrapper,work/'wrapper.c')
        run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,
            f'-DJOINT_FLAGS={flags}u',f'-DJOINT_WITH_SOUND={with_sound}',
            '-c','wrapper.c','-o','wrapper.o'],work)

        ap=work/'ap';ap.mkdir()
        for f in (nj/'ap-worker').iterdir():
            if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,ap/f.name)
        run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c','fl23_ap_native_worker.c','-o','ap-raw.o'],ap)
        run([objcopy,'--keep-global-symbol=fl23_native_ap_worker','ap-raw.o','ap.o'],ap)

        fl23=work/'fl23';fl23.mkdir()
        for f in fl23_stage_source.iterdir():
            if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,fl23/f.name)
        run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c','stage.c','-o','fl23-raw.o'],fl23)
        run([objcopy,'--keep-global-symbol=fl23_native_fl23_stage_entry','fl23-raw.o','fl23.o'],fl23)

        objects=[work/'wrapper.o', ap/'ap.o', fl23/'fl23.o']
        if with_sound:
            pin=work/'pin';pin.mkdir()
            for f in (pin_source if pin_source is not None else nj/'pin-stage').iterdir():
                if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,pin/f.name)
            run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c','stage.c','-o','pin-raw.o'],pin)
            run([objcopy,
                '--redefine-sym','fl23_custom_sound_stage_entry=cs_fl23_custom_sound_stage_entry',
                '--redefine-sym','fl23_a1_load=cs_fl23_a1_load',
                '--redefine-sym','fl23_a1_validate=cs_fl23_a1_validate',
                '--redefine-sym','memcpy=cs_memcpy',
                '--redefine-sym','memset=cs_memset',
                'pin-raw.o','pin.o'],pin)

            att=work/'att';att.mkdir()
            for f in (nj/'attach-stage').iterdir():
                if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,att/f.name)
            run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c','stage.c','-o','att-raw.o'],att)
            run([objcopy,'--redefine-sym','fl23_custom_sound_stage_entry=fl23_pin_menu_stage_entry','att-raw.o','att-mid.o'],att)
            run([objcopy,'--keep-global-symbol=fl23_pin_menu_stage_entry','att-mid.o','att.o'],att)
            objects.extend([pin/'pin.o', att/'att.o'])

        if with_cine:
            cine=work/'cine';cine.mkdir()
            for f in (BASE/'cine-ei').iterdir():
                if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,cine/f.name)
            run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c','stage.c','-o','cine-raw.o'],cine)
            run([objcopy,'--keep-global-symbol=fl23_cine_ei_stage_entry','cine-raw.o','cine.o'],cine)
            objects.append(cine/'cine.o')

        run([linker,'-T','joint.ld','--gc-sections','--build-id=none','-e','fl23_combined_stage_entry',
            '-o','stage.elf',*map(str,objects)],work)
        raw=(work/'stage.elf').read_bytes();generated={'stage.elf':raw,'stage.bin':flat(raw)}
        role_key='native-joint'
        for name,data in generated.items():
            if check and sha(data)!=meta['roles'][role_key]['outputs'][name]:
                raise ValueError('Rebuilt runtime differs: '+role_key+'/'+name)
            target=output/'stage';target.mkdir(parents=True,exist_ok=True);(target/name).write_bytes(data)
        return generated


def part_object(clang,objcopy,source,work,name,entry,renamed):
    """Compile one unchanged stage and keep only its renamed entry global."""
    part=work/name;part.mkdir()
    for f in source.iterdir():
        if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,part/f.name)
    run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,'-c','stage.c','-o','stage.o'],part)
    run([objcopy,'--redefine-sym',entry+'='+renamed,'--rename-section','.text.stage_entry=.text.part_'+name,
        'stage.o','renamed.o'],part)
    run([objcopy,'--keep-global-symbol='+renamed,'renamed.o','part.o'],part)
    return part/'part.o'


def primary_source(flags):
    primary=flags&3
    return None if not primary else (BASE/'runtime/stage' if primary==1 else BASE/'variants'/str(primary)/'runtime/stage')


def compile_combined(flags,meta,output,check=True,*,custom_source=None):
    if custom_source is not None and check:
        raise ValueError('An offline sound stage cannot be used for the packaged rebuild')
    clang,linker=tools();objcopy=objcopy_tool()
    with_custom=1 if (flags&CUSTOM_BIT) else 0
    with_cine=1 if (flags&CINE_EI_BIT) else 0
    with tempfile.TemporaryDirectory(prefix='powerful-fl23-combined-') as tmp:
        work=Path(tmp);objects=[]
        for f in (BASE/'combined').iterdir():
            if f.is_file() and not f.name.startswith('._'):shutil.copyfile(f,work/f.name)
        defines=['-DCOMBINED_FLAGS=%du'%flags,'-DCOMBINED_PRIMARY=%d'%(1 if flags&3 else 0)]
        if with_cine:
            shutil.copyfile(BASE/'cine-ei/combined-wrapper.c',work/'wrapper.c')
            defines.append('-DCOMBINED_CUSTOM=%d'%with_custom)
        run([clang,'-target','aarch64-none-elf',*STAGE_FLAGS,*defines,'-c','wrapper.c','-o','wrapper.o'],work)
        objects.append(work/'wrapper.o')
        source=primary_source(flags)
        if source:objects.append(part_object(clang,objcopy,source,work,'primary','fl23_a1_stage_entry','fl23_part_primary'))
        if with_custom:
            objects.append(part_object(clang,objcopy,custom_source or BASE/'variants/4/runtime/custom-stage',work,'custom',
                'fl23_custom_sound_stage_entry','fl23_part_custom'))
        if with_cine:
            objects.append(part_object(clang,objcopy,BASE/'cine-ei',work,'cine',
                'fl23_cine_ei_stage_entry','fl23_part_cine_ei'))
        run([linker,'-T','stage.ld','--gc-sections','--build-id=none','-e','fl23_combined_stage_entry',
            '-o','stage.elf',*map(str,objects)],work)
        raw=(work/'stage.elf').read_bytes();generated={'stage.elf':raw,'stage.bin':flat(raw)}
        for name,data in generated.items():
            if check and sha(data)!=meta['roles']['combined']['outputs'][name]:raise ValueError('Rebuilt runtime differs: combined/'+name)
            target=output/'stage';target.mkdir(parents=True,exist_ok=True);(target/name).write_bytes(data)
        return generated


def variant_dir(flags):
    return BASE/'runtime' if flags==1 else BASE/'variants'/str(flags)/'runtime'


def source_root(flags,meta):
    """Combined variants pin files relative to the FL23 data root."""
    return BASE if meta.get('file_root')=='fl23' else variant_dir(flags)


def combined_files(flags):
    roots=[BASE/'combined']
    if flags&3:roots.append(primary_source(flags))
    if flags&CUSTOM_BIT:roots.append(BASE/'variants/4/runtime/custom-stage')
    if flags&CINE_EI_BIT:roots.append(BASE/'cine-ei')
    return {str(p.relative_to(BASE)):sha(p.read_bytes()) for root in roots for p in sorted(root.iterdir())
        if p.is_file() and not p.name.startswith('._')}


def receipt_for(stage,template):
    """Flat schema-2 receipt: identical geometry/identity, new stage digest."""
    raw=bytearray(template)
    if len(raw)!=512 or raw[:8]!=b'FL23A1R2' or raw[16:24]!=b'A1READY1':raise ValueError('Receipt template differs')
    if zlib.crc32(raw[:508])!=struct.unpack_from('<I',raw,508)[0]:raise ValueError('Receipt template CRC differs')
    if len(stage)>CARRIER_CAPACITY-1024 or len(stage)<128:raise ValueError('Stage exceeds the /setting/fl23 carrier capacity')
    digest=bytes.fromhex(sha(stage))
    struct.pack_into('<Q',raw,40,len(stage))
    raw[160:192]=digest;raw[192:224]=digest;raw[224:240]=digest[:16]
    struct.pack_into('<4Q',raw,240,0,0,0,0)
    struct.pack_into('<I',raw,508,zlib.crc32(raw[:508]))
    return bytes(raw)


def rebuild(destination,flags=1,refresh=False):
    if flags not in FLAGS:raise ValueError('Unknown /setting/fl23 feature flags')
    source=variant_dir(flags);manifest_path=source/'manifest.json'
    if refresh and not manifest_path.exists() and (flags&CINE_EI_BIT):
        source.mkdir(parents=True,exist_ok=True)
        meta=dict(schema=1,flags=flags,file_root='fl23',trigger_resume=26265012,files={},roles={})
        if (variant_dir(flags&7)/'stage').is_dir():meta['dedicated_fl23_stage']=True
    else:
        meta=json.loads(manifest_path.read_bytes())
    if meta.get('flags',1)!=flags:raise ValueError('Variant manifest flags differ')
    native_joint=meta.get('mode')=='native-joint' or (refresh and bool(flags&1) and (BASE/'native-joint').is_dir())
    if native_joint:
        meta['mode']='native-joint';meta['flags']=flags;meta['file_root']='fl23'
    root=source_root(flags,meta)
    if refresh and native_joint:
        meta['files']=native_joint_files(flags,meta)
    elif refresh and ((flags&CUSTOM_BIT) or (flags&CINE_EI_BIT)):
        meta['file_root']='fl23'
        meta['files']=combined_files(flags)
    for name,digest in meta['files'].items():
        path=Path(name)
        if path.is_absolute() or '..' in path.parts:raise ValueError('Runtime source path differs: '+name)
        if not refresh and sha((root/path).read_bytes())!=digest:raise ValueError('Runtime source differs: '+name)
    if refresh and not native_joint and not ((flags&CUSTOM_BIT) or (flags&CINE_EI_BIT)):
        meta['files']={name:sha((root/name).read_bytes()) for name in meta['files']}
    if destination.exists():raise ValueError('Choose a new output directory')
    destination.mkdir(parents=True)
    base=flags&7
    if native_joint:
        roles=dict(meta.get('roles',{})) if not refresh else {}
        if flags==1:
            roles['resident']=meta['roles']['resident']
            compile_role('resident',source/'resident',meta,destination,check=True)
        core_dir=variant_dir(base)/'core'
        if base in (1,3) or core_dir.is_dir():
            core_spec=dict(source='core.c',entry='fl23_fast_publish_core',stem='core')
            if not refresh:core_spec['outputs']=meta['roles']['core']['outputs']
            meta['roles']=dict(roles,core=core_spec)
            core_gen=compile_role('core',core_dir,meta,destination,check=not refresh)
            roles['core']=dict(source='core.c',entry='fl23_fast_publish_core',stem='core',
                               outputs={k:sha(v) for k,v in core_gen.items()})
        if flags&CUSTOM_BIT:
            if not refresh:meta['roles']=dict(roles,**{'attach-coordinator':meta['roles']['attach-coordinator']})
            coord_gen=compile_role('attach-coordinator',BASE/'native-joint/attach-coordinator',meta,destination,check=not refresh)
            roles['attach-coordinator']=dict(outputs={k:sha(v) for k,v in coord_gen.items()})
        if flags&CINE_EI_BIT:
            if not refresh:meta['roles']=dict(roles,**{'cine-ei-core':meta['roles']['cine-ei-core']})
            cine_gen=compile_role('cine-ei-core',BASE/'cine-ei',meta,destination,check=not refresh)
            roles['cine-ei-core']=dict(outputs={k:sha(v) for k,v in cine_gen.items()})
        generated=compile_native_joint(flags,meta,destination,check=not refresh)
        if core_dir.is_dir():
            packed=(destination/'core/core.a1').read_bytes()
            if generated['stage.bin'].count(packed)!=1:raise ValueError('Stage does not contain its rebuilt core')
        if flags&CINE_EI_BIT:
            cine_packed=(destination/'cine-ei-core/cine_ei_boot_core.a1').read_bytes()
            if generated['stage.bin'].count(cine_packed)!=1:raise ValueError('Stage does not contain its rebuilt Cine EI core')
        roles['native-joint']=dict(outputs={k:sha(v) for k,v in generated.items()})
        if refresh:meta['roles']=roles
    elif (flags&CUSTOM_BIT) or (flags&CINE_EI_BIT):
        roles=dict(meta.get('roles',{})) if not refresh else {}
        if flags&CINE_EI_BIT:
            if not refresh:meta['roles']=dict(roles,**{'cine-ei-core':meta['roles']['cine-ei-core']})
            cine_gen=compile_role('cine-ei-core',BASE/'cine-ei',meta,destination,check=not refresh)
            roles['cine-ei-core']=dict(outputs={k:sha(v) for k,v in cine_gen.items()})
        generated=compile_combined(flags,meta,destination,check=not refresh)
        if flags&CINE_EI_BIT:
            cine_packed=(destination/'cine-ei-core/cine_ei_boot_core.a1').read_bytes()
            if generated['stage.bin'].count(cine_packed)!=1:raise ValueError('Stage does not contain its rebuilt Cine EI core')
        if refresh:
            roles['combined']=dict(outputs={k:sha(v) for k,v in generated.items()})
            meta['roles']=roles
    else:
        for role in ('names-module','names-bootstrap','resident','core','worker','stage'):
            if role in meta['roles']:
                generated=compile_role(role,source/role,meta,destination,check=not refresh or role!='stage')
                if refresh and role=='stage':meta['roles']['stage']['outputs']={k:sha(v) for k,v in generated.items()}
    stage=(destination/'stage/stage.bin').read_bytes()
    if refresh:
        template=json.loads((BASE/'runtime/manifest.json').read_bytes())['receipt_hex']
        meta['receipt_hex']=receipt_for(stage,bytes.fromhex(template)).hex()
    receipt=bytes.fromhex(meta['receipt_hex'])
    carrier=bytes(512)+receipt+stage
    if len(receipt)!=512 or len(carrier)>CARRIER_CAPACITY:raise ValueError('Rebuilt carrier geometry differs')
    if refresh:
        meta['carrier_sha256']=sha(carrier)
        manifest_path.write_text(json.dumps(meta,indent=2,ensure_ascii=False)+'\n', encoding='utf-8')
        packaged=BASE/'carrier.bin' if flags==1 else BASE/'variants'/str(flags)/'carrier.bin'
        packaged.parent.mkdir(parents=True,exist_ok=True);packaged.write_bytes(carrier)
    if sha(carrier)!=meta['carrier_sha256']:raise ValueError('Rebuilt carrier differs')
    (destination/'carrier.bin').write_bytes(carrier)
    print(json.dumps(dict(passed=True,flags=flags,carrier_sha256=sha(carrier),carrier_bytes=len(carrier),
        refreshed=refresh,camera_access=False)))
    return carrier


def rebuild_offline_combined(destination,flags,custom_source):
    """Link one validated autoload stage without changing the packaged variants."""
    if flags not in FLAGS or not flags&CUSTOM_BIT or not flags&3:
        raise ValueError('Offline combined build requires a primary and a sound stage')
    meta_path=variant_dir(flags)/'manifest.json'
    meta=json.loads(meta_path.read_bytes())
    if meta.get('flags')!=flags or combined_files(flags)!=meta['files']:
        raise ValueError('Packaged combined input differs from its manifest')
    custom_manifest=custom_source/'manifest.json'
    custom=json.loads(custom_manifest.read_bytes())
    if (custom['schema']!='a6700.custom-sound-resident-stage/2' or custom['entry']!='fl23_custom_sound_stage_entry'
            or custom['installable'] or not custom['platform_source_linked'] or not custom['autoload_coordinator']):
        raise ValueError('Expected an offline native sound autoload stage')
    files=custom['files']
    if 'stage.c' not in files or any(Path(name).name!=name for name in files):
        raise ValueError('Invalid sound stage source set')
    if any(sha((custom_source/name).read_bytes())!=expected for name,expected in files.items()):
        raise ValueError('Sound stage source differs from its manifest')
    sound=custom_source/'custom-sound-stage.bin'
    expected_sound=custom['layout']['sha256']
    if sha(sound.read_bytes())!=expected_sound:
        raise ValueError('Sound stage binary differs from its manifest')
    destination.mkdir(parents=True)
    generated=compile_combined(flags,meta,destination,check=False,custom_source=custom_source)
    stage=generated['stage.bin']
    receipt=receipt_for(stage,bytes.fromhex(meta['receipt_hex']))
    carrier=bytes(512)+receipt+stage
    (destination/'carrier.bin').write_bytes(carrier)
    record=dict(schema='a6700.offline-combined-carrier/1',flags=flags,installable=False,camera_access=False,
                packaged_manifest_sha256=sha(meta_path.read_bytes()),packaged_carrier_sha256=meta['carrier_sha256'],
                sound_manifest_sha256=sha(custom_manifest.read_bytes()),sound_stage_sha256=expected_sound,
                stage_sha256=sha(stage),stage_elf_sha256=sha(generated['stage.elf']),receipt_sha256=sha(receipt),
                carrier_sha256=sha(carrier),carrier_bytes=len(carrier))
    (destination/'manifest.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(record))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--flags',type=int,choices=FLAGS,default=1)
    p.add_argument('--refresh-manifest',action='store_true',help='maintainer: rewrite generated digests, receipt and carrier.bin')
    p.add_argument('--offline-custom-stage',type=Path,help='link a separate sound autoload stage for offline validation')
    a=p.parse_args()
    if a.offline_custom_stage:
        if a.refresh_manifest:p.error('--offline-custom-stage cannot refresh packaged manifests')
        rebuild_offline_combined(a.output,a.flags,a.offline_custom_stage)
    else:
        rebuild(a.output,a.flags,a.refresh_manifest)
