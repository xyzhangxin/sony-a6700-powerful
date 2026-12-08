"""Private FAT12 layout proof and read-only guards for CPAPP-B.BIN.

Reads immutable supplied bytes only. No filesystem/device writer. Boot layout,
short directory entry and both copies of the complete file chain are guarded;
volume ID and directory timestamps have no mapping role and are excluded.
"""
import hashlib
import struct

REFERENCES=(
    'https://github.com/eclipse-threadx/filex/blob/master/common/src/fx_media_open.c',
    'https://github.com/eclipse-threadx/filex/blob/master/common/src/fx_utility_FAT_entry_read.c',
    'https://github.com/eclipse-threadx/filex/blob/master/common/src/fx_directory_entry_read.c')


def layout(partition,cp,*,file_sector=0x452600,expected_target=0x69e600):
    sha=lambda b:hashlib.sha256(b).hexdigest()
    u16=lambda at:struct.unpack_from('<H',partition,at)[0]
    u32=lambda at:struct.unpack_from('<I',partition,at)[0]
    bps,spc,reserved,fats,root_entries=u16(11),partition[13],u16(14),partition[16],u16(17)
    total=u16(19) or u32(32);fat_sectors=u16(22)
    if (bps!=512 or not spc or spc&(spc-1) or fats!=2 or not reserved or not root_entries or
        not fat_sectors or total*bps!=len(partition) or partition[510:512]!=b'\x55\xaa'):
        raise ValueError('Unexpected CP FAT boot geometry')
    root_sector=reserved+fats*fat_sectors;root_sectors=(root_entries*32+bps-1)//bps
    data_sector=root_sector+root_sectors;clusters=(total-data_sector)//spc
    if not 0<clusters<4085:raise ValueError('The fixed CP mapping is not FAT12')
    matches=[]
    for at in range(root_sector*bps,(root_sector+root_sectors)*bps,32):
        if partition[at]==0:break
        if partition[at]==0xe5 or partition[at+11]==0xf:continue
        if partition[at:at+11]==b'CPAPP-B BIN':matches.append(at)
    if len(matches)!=1:raise ValueError('CP short directory entry not unique')
    entry=matches[0];first=u16(entry+26);size=u32(entry+28)
    if size!=len(cp) or partition[entry+11]&0x18:raise ValueError('CP directory size or file type differs')
    tables=[partition[(reserved+i*fat_sectors)*bps:(reserved+(i+1)*fat_sectors)*bps] for i in range(fats)]
    def next_cluster(table,n):
        at=n+n//2
        if at+2>len(table):raise ValueError('CP FAT chain outside table')
        value=struct.unpack_from('<H',table,at)[0]
        return (value>>4 if n&1 else value)&0xfff
    chain=[];seen=set();current=first
    for _ in range(clusters+1):
        if current in seen or not 2<=current<min(clusters+2,0xff0):raise ValueError('Invalid/cyclic CP FAT chain')
        seen.add(current);chain.append(current)
        following=[next_cluster(t,current) for t in tables]
        if following[0]!=following[1]:raise ValueError('CP FAT mirrors disagree')
        current=following[0]
        if current>=0xff8:break
    else:raise ValueError('CP FAT chain did not end')
    cluster_bytes=bps*spc
    if len(chain)!=(size+cluster_bytes-1)//cluster_bytes:raise ValueError('CP chain length differs from directory size')
    extracted=b''.join(partition[(data_sector+(n-2)*spc)*bps:(data_sector+(n-1)*spc)*bps] for n in chain)[:size]
    if extracted!=cp:raise ValueError('CP file reconstructed from FAT does not match the trusted CP bytes')
    cluster_index,within=divmod(file_sector,cluster_bytes)
    target=(data_sector+(chain[cluster_index]-2)*spc)*bps+within
    if target!=expected_target:raise ValueError('CP query function maps to a different physical sector')
    keep=set(range(11,36))|{510,511}
    # Protect the lookup prefix as well: no earlier entry can be deleted,
    # made an end marker, or renamed into an earlier CPAPP-B.BIN match.
    for at in range(root_sector*bps,entry,32):keep.update(range(at,at+12))
    keep.update(range(entry,entry+12));keep.update(range(entry+26,entry+32))
    for table in range(fats):
        base=(reserved+table*fat_sectors)*bps
        for n in chain:
            at=base+n+n//2;keep.update((at,at+1))
    sectors=sorted({at//512*512 for at in keep})
    guards=[]
    for offset in sectors:
        ignored=[n for n in range(512) if offset+n not in keep]
        normalized=bytes(partition[offset+n] if offset+n in keep else 0 for n in range(512))
        guards.append(dict(device=2,device_offset=offset,ignored_offsets=ignored,sha256=sha(normalized)))
    proof=dict(filesystem='FAT12',bytes_per_sector=bps,sectors_per_cluster=spc,
        reserved_sectors=reserved,FAT_copies=fats,FAT_sectors=fat_sectors,root_entries=root_entries,
        total_sectors=total,root_sector=root_sector,data_sector=data_sector,cluster_count=clusters,
        short_name='CPAPP-B.BIN',root_entry_offset=hex(entry),first_cluster=first,
        file_bytes=size,CP_file_sha256=sha(extracted),file_chain_clusters=len(chain),
        chain_sha256=sha(b''.join(struct.pack('<H',n) for n in chain)),
        target_file_sector_offset=hex(file_sector),target_device_sector_offset=hex(target),
        added_read_only_guards=len(guards),added_guard_offsets=[hex(n) for n in sectors],
        volume_ID_and_timestamps_ignored=True,metadata_write=False,
        root_lookup_prefix_names_and_order_guarded=True,
        pristine_layout_verified=True,current_camera_layout_requires_native_guard_match=True,
        references=REFERENCES)
    return proof,guards
