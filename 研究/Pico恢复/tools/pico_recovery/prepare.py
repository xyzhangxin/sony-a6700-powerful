"""Prepare a private, fixed CP recovery baseline from an audited raw backup.

Local files only. Never opens a USB device or copies keys into the output.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / 'a6700-lab'
REPO = ROOT / 'sony-a6700-powerful'
PIN = REPO / '源码/上游来源锁定.json'
DEFAULT_BACKUP = ROOT / 'output/运行/pico-20261122/private-known-ranges-20261123-030844-376141'
sys.path.insert(0, str(LAB / 'tools'))
import cp_boot_canary_fat as fat

OFFSETS = (0x7000, 0x7200, 0x600, 0x249200, 0x378e00,
           0x3d4800, 0xa5ee00, 0xa5f000, 0x452600)
CP_SHA = '61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def save_json(path, value):
    with Path(path).open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write('\n')

def checked_blob(name):
    pin = json.loads(PIN.read_text(encoding='utf-8'))
    if name not in pin['files']:
        raise ValueError('Input is outside the locked source set')
    raw = subprocess.check_output(['git', '-C', str(ROOT/'references/ILCE-7M4-RE'),
                                   'cat-file', 'blob', pin['commit']+':'+name])
    if sha(raw) != pin['files'][name]:
        raise ValueError('Pinned Git blob differs: '+name)
    return raw

def partition_table(table):
    if len(table) < 512 or table[:8] != b'82462.00':
        raise ValueError('Unexpected SDM2 table')
    count, = struct.unpack_from('<I', table, 8)
    if not 8 <= count <= (len(table)-32)//16:
        raise ValueError('SDM2 table count outside supplied bytes')
    rows = [struct.unpack_from('<4I', table, 32+16*i) for i in range(count)]
    valid = [(start, start+n) for start,n,_,flag in rows if flag & 1]
    if any(n <= s for s,n in valid) or any(a[1] > b[0] for a,b in zip(sorted(valid), sorted(valid)[1:])):
        raise ValueError('Overlapping/empty SDM2 ranges')
    if max(b for _,b in valid) != 0x379000 or rows[7] != (0xec000,0x20000,5,0xffffffff):
        raise ValueError('Backup layout differs from the observed A6700 2.00 layout')
    return rows

def extract_current_cp(volume):
    """Independent read-only FAT12 extraction; frozen auditor rechecks it later."""
    u16=lambda n:struct.unpack_from('<H',volume,n)[0]
    bps,spc,reserved,fats,roots=u16(11),volume[13],u16(14),volume[16],u16(17)
    total=u16(19) or struct.unpack_from('<I',volume,32)[0]
    fat_sectors=u16(22)
    root=reserved+fats*fat_sectors
    data=root+(roots*32+bps-1)//bps
    clusters=(total-data)//spc
    if bps!=512 or not spc or spc&(spc-1) or fats!=2 or not 0<clusters<4085:
        raise ValueError('Unexpected FAT12 extraction geometry')
    matches=[at for at in range(root*bps,(root*bps)+roots*32,32)
             if volume[at:at+11]==b'CPAPP-B BIN' and not volume[at+11]&0x18]
    if len(matches)!=1:
        raise ValueError('CPAPP-B short name not unique')
    entry=matches[0];current=u16(entry+26);size=struct.unpack_from('<I',volume,entry+28)[0]
    tables=[volume[(reserved+i*fat_sectors)*bps:(reserved+(i+1)*fat_sectors)*bps] for i in range(2)]
    chain=[]
    while True:
        if not 2<=current<min(clusters+2,0xff0) or current in chain:
            raise ValueError('Invalid/cyclic current CP cluster chain')
        chain.append(current)
        following=[]
        for table in tables:
            at=current+current//2
            if at+2>len(table):raise ValueError('FAT index outside table')
            word=struct.unpack_from('<H',table,at)[0]
            following.append((word>>4 if current&1 else word)&0xfff)
        if following[0]!=following[1]:raise ValueError('Current FAT mirrors disagree')
        current=following[0]
        if current>=0xff8:break
    width=spc*bps
    if len(chain)!=(size+width-1)//width:raise ValueError('Current CP chain length mismatch')
    file=b''.join(volume[(data+(n-2)*spc)*bps:(data+(n-1)*spc)*bps] for n in chain)[:size]
    return file,dict(first_cluster=u16(entry+26),bytes=size,clusters=len(chain))

def prepare(backup, out):
    backup, out = Path(backup).resolve(), Path(out).resolve()
    if out.exists():
        raise ValueError('Use a new preparation directory; baseline files are never overwritten')
    manifest = json.loads((backup/'manifest.json').read_text(encoding='utf-8'))
    audit = json.loads((backup/'independent-audit.json').read_text(encoding='utf-8'))
    if (manifest.get('status') != 'KNOWN_RANGE_BACKUP_COMPLETE'
            or audit.get('status') != 'INDEPENDENT_LOCAL_BACKUP_AUDIT_PASSED'
            or manifest['identity']['product'] != 'A6700-AP-read-candidate'):
        raise ValueError('An independently audited RAM raw backup is required')
    raw_path = (backup/manifest['merged_user_area']['file']).resolve()
    if (raw_path.parent != backup or raw_path.stat().st_size != 0x379000*512
            or file_sha(raw_path) != manifest['merged_user_area']['sha256']):
        raise ValueError('Raw user-area image hash or length differs')
    # Recheck every byte in the segmented representation of the same image.
    offset = 0
    with raw_path.open('rb') as image:
        for item in sorted((r for r in manifest['chunks'] if r['target']=='nflasha'), key=lambda r:r['start_sector']):
            if item['start_sector'] != offset or not item['double_read_match'] or not item['stored_file_verified']:
                raise ValueError('Incomplete verified user-area coverage')
            raw = image.read(item['sectors']*512)
            if sha(raw) != item['sha256']:
                raise ValueError('Merged image differs from verified chunk')
            offset += item['sectors']
        if offset != 0x379000 or image.read(1):
            raise ValueError('Raw image has missing or extra sectors')
    # Extract exactly the locked commit bytes, avoiding working-copy CRLF changes.
    pin = json.loads(PIN.read_text(encoding='utf-8'))
    blobs = {name: checked_blob(name) for name in pin['files']}
    crypto_source = blobs['payloads/fastboot/src/spacc.c']
    key_body = re.search(rb'static const u8 part_key\[64\] = \{(.*?)\};', crypto_source, re.S)
    if key_body is None:
        raise ValueError('Pinned crypto source layout differs')
    key = bytes(int(n,16) for n in re.findall(rb'0x([0-9a-fA-F]{2})',key_body.group(1)))
    if len(key) != 64:
        raise ValueError('Invalid XTS key material')
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    def transform(data, lba, encrypt=False):
        ctx = Cipher(algorithms.AES(key), modes.XTS(lba.to_bytes(16,'little')))
        ctx = ctx.encryptor() if encrypt else ctx.decryptor()
        return ctx.update(data)+ctx.finalize()
    with raw_path.open('rb') as image:
        table = image.read(2048)
        rows = partition_table(table)
        cp_start, cp_count, _, _ = rows[7]
        image.seek(cp_start*512)
        encrypted = image.read(cp_count*512)
    partition = b''.join(transform(encrypted[n*512:(n+1)*512], cp_start+n) for n in range(cp_count))
    volume_sectors = struct.unpack_from('<H',partition,19)[0] or struct.unpack_from('<I',partition,32)[0]
    if not 0 < volume_sectors <= cp_count or struct.unpack_from('<H',partition,11)[0] != 512:
        raise ValueError('FAT volume exceeds the CP partition')
    # FDAT's logical FAT image can occupy less than its enclosing SDM2 slot.
    # The frozen FAT auditor correctly requires exactly the filesystem span.
    fat_volume = partition[:volume_sectors*512]
    cp = (LAB/'private/firmware-2.00/unpacked-complete/files/nflasha8/cpapp-b.bin').read_bytes()
    if sha(cp) != CP_SHA:
        raise ValueError('Local stock CP input differs')
    current_cp, current_cp_layout = extract_current_cp(fat_volume)
    identity_explanation=[]
    if current_cp != cp:
        normalized=bytearray(fat_volume)
        recipe_path=REPO/'应用/src/a6700_unlock/data/fl23/recipe.json'
        recipe=json.loads(recipe_path.read_text(encoding='utf-8'))
        if recipe['devices'][2]!='/dev/nflasha8':raise ValueError('FL23 CP device identity differs')
        fields=[]
        for row in recipe['entries']:
            if row['device']==2:
                for edit in row['edits']:
                    fields.append((row['device_offset']+edit['offset'],edit['disabled'],edit['enabled'],'FL23'))
        catalog_path=REPO/'应用/src/a6700_unlock/data/a6700-2.00.json'
        catalog=json.loads(catalog_path.read_text(encoding='utf-8'))
        def find_edit(value):
            if isinstance(value,dict):
                if value.get('id')=='cp-5d3900':return value
                for x in value.values():
                    found=find_edit(x)
                    if found:return found
            if isinstance(value,list):
                for x in value:
                    found=find_edit(x)
                    if found:return found
            return None
        sound=find_edit(catalog)
        if sound is None:raise ValueError('Registered CP sound field is missing')
        fields.append((sound['offset'],sound['disabled'],sound['enabled'],'registered sound field'))
        owned=set()
        for at,disabled,enabled,label in fields:
            old,new=bytes.fromhex(disabled),bytes.fromhex(enabled)
            if len(old)!=len(new) or not old or at+len(old)>len(normalized):
                raise ValueError('Invalid registered CP field')
            current=bytes(normalized[at:at+len(old)])
            if current not in (old,new):raise ValueError('Current CP has an unrecognized registered-field value')
            if owned.intersection(range(at,at+len(old))):raise ValueError('Registered CP field overlap')
            owned.update(range(at,at+len(old)))
            if current!=old:
                identity_explanation.append(dict(partition_offset=at,bytes=len(old),source=label))
            normalized[at:at+len(old)]=old
        normalized_cp,_=extract_current_cp(bytes(normalized))
        if normalized_cp!=cp:
            differences=[n for n,(a,b) in enumerate(zip(cp,normalized_cp)) if a!=b]
            raise ValueError(f'Current CP still has {len(differences)} unexplained bytes after exact registered-patch normalization')
    recovery = json.loads((LAB/'out/photo-PP1-capture-recovery-01/recovery-state.json').read_text(encoding='utf-8'))
    historical = {int(r['file_offset'],16): r for r in recovery['sector_rows']}
    entries, guard_lbas, proofs, raw_rows = [], set(range(4)), [], []
    for index, file_offset in enumerate(OFFSETS):
        # Historical offsets are accepted only after reconstructing the ENTIRE
        # current FAT file and both FAT mirrors using the existing frozen auditor.
        device_offset = int(historical[file_offset]['partition_offset'],16)
        proof, guards = fat.layout(fat_volume, current_cp, file_sector=file_offset, expected_target=device_offset)
        proofs.append(proof)
        lba = cp_start+device_offset//512
        raw = encrypted[device_offset:device_offset+512]
        logical = partition[device_offset:device_offset+512]
        if logical != cp[file_offset:file_offset+512] or transform(logical,lba,True) != raw:
            raise ValueError('Raw/logical round trip differs')
        raw_rows.append(raw)
        entries.append(dict(index=index, file_offset=file_offset, partition_offset=device_offset,
            lba=lba, bytes=512, raw_sha256=sha(raw), logical_sha256=sha(logical)))
        guard_lbas.update(cp_start+g['device_offset']//512 for g in guards)
        guard_lbas.update((lba-1,lba+1))
    targets={e['lba'] for e in entries}
    guard_lbas -= targets
    if len(targets)!=9 or any(not cp_start<=n<cp_start+cp_count for n in targets):
        raise ValueError('CP recovery target span differs')
    guards=[]
    with raw_path.open('rb') as image:
        for lba in sorted(guard_lbas):
            image.seek(lba*512);data=image.read(512)
            guards.append(dict(lba=lba,raw_sha256=sha(data)))
    # First proposed challenge is a file padding sector, never the boot branch.
    if cp[OFFSETS[0]:OFFSETS[0]+512] != bytes(512):
        raise ValueError('Proposed canary is not the audited zero padding')
    marker=b'A6700 PICO RAW RECOVERY TEST 1\n'
    challenge_plain=marker+bytes(512-len(marker))
    challenge=transform(challenge_plain,entries[0]['lba'],True)
    if transform(challenge,entries[0]['lba']) != challenge_plain:
        raise ValueError('Challenge crypto round trip differs')
    out.mkdir(parents=True)
    for name, blob in blobs.items():
        path=out/'pinned-upstream'/name
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(blob)
    # These two files are private backup material, never public source assets.
    (out/'healthy-nine-raw.bin').write_bytes(b''.join(raw_rows))
    (out/'canary-challenge-raw.bin').write_bytes(challenge)
    plan=dict(schema='d6700/pico-raw-recovery-preparation/1', camera_access=False,
        backup_directory=str(backup), backup_manifest_sha256=file_sha(backup/'manifest.json'),
        raw_image_sha256=manifest['merged_user_area']['sha256'],
        upstream_commit=pin['commit'], input_view='raw-physical-emmc-user-sectors',
        cipher_mode='AES-XTS with absolute-sector tweak; restoration reuses ciphertext without re-encryption',
        cp_partition_start=cp_start, cp_partition_sectors=cp_count,
        unmanaged_cp_bytes_match_trusted_firmware=True, cp_stock_sha256=CP_SHA,
        cp_current_sha256=sha(current_cp), exact_registered_CP_patches=identity_explanation,
        FAT_layout=proofs[0], entries=entries, guards=guards,
        healthy_payload=dict(file='healthy-nine-raw.bin',bytes=4608,sha256=sha(b''.join(raw_rows))),
        challenge_payload=dict(file='canary-challenge-raw.bin',bytes=512,sha256=sha(challenge),
            target_index=0,original_logical_bytes_all_zero=True,never_modify_boot_entry=True),
        restore_order=[8,7,6,5,4,3,2,1,0],
        first_write_proposal='one identical-ciphertext rewrite at entries[0], then cold reread',
        persistent_challenge_proposal='one padding-sector marker; independent cold Pico entry; restore that sector before ordinary boot',
        future_CP_scope='nine CP file sectors only; exclude FAT, partition table, boot0, boot1, RPMB and other firmware',
        maximum_write_start_age_ms=90000, automatic_retries=0,
        hardware_write_executed=False, persistence_verified=False, restore_verified=False,
        write_release_blocked=True,
        missing_before_write=['same-unit live CID binding','live EXT_CSD capacity/cache policy',
            'fresh raw guards and target comparison','explicit concrete stage selection and operator preparation'])
    save_json(out/'plan.json',plan)
    print(json.dumps(dict(status='PRIVATE_RAW_BASELINE_PREPARED',directory=str(out),
        guarded_CP_sectors=9,raw_guard_sectors=len(guards),whole_CP_file_verified=True,
        raw_logical_roundtrip_verified=True,write_release_blocked=True),ensure_ascii=False))
    return plan

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--backup',type=Path,default=DEFAULT_BACKUP)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();prepare(a.backup,a.out)
