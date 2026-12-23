#ifndef CUSTOM_SOUND_PB_MAPPING_H
#define CUSTOM_SOUND_PB_MAPPING_H
/* PowerBox mprotect/COW hooks can split AppFw's original RX VMA. Prove the
 * complete same-file text interval instead of assuming Linux merged it back.
 * No anonymous gap, file-offset discontinuity, changed device/inode, missing
 * RX permission, or truncated maps input is accepted. */
struct map_region {
    u64 start,end,offset,device_major,device_minor,inode;
    u32 permission,is_app,is_app_file;
};
static struct map_region cohort_maps[2048];
static u64 cohort_map_count;
static const u8 *cached_maps_ptr;
static u64 cached_maps_len,cached_maps_epoch;
static int pbmap_decimal(const u8 **p,const u8 *end,u64 *value) {
    u64 v=0;u32 count=0;
    while(*p<end&&**p>='0'&&**p<='9') {
        u32 digit=*(*p)++-'0';
        if(v>(~(u64)0-digit)/10u)return 0;
        v=v*10u+digit;count++;
    }
    *value=v;return count!=0;
}
static int cache_cohort_maps(const u8 *maps,u64 length) {
    cached_maps_ptr=0;cached_maps_len=0;cached_maps_epoch=0;
    const u8 *at=maps,*end=maps+length;cohort_map_count=0;
    while(at<end) {
        const u8 *line=at;while(at<end&&*at!='\n')at++;if(at==end)return 0;
        const u8 *p=line;u64 start=0,stop=0,offset=0,major=0,minor=0,inode=0;
        if(!parse_hex(&p,at,&start)||p==at||*p++!='-'||!parse_hex(&p,at,&stop)||stop<=start||p==at||*p++!=' '||at-p<6)return 0;
        if((p[0]!='r'&&p[0]!='-')||(p[1]!='w'&&p[1]!='-')||(p[2]!='x'&&p[2]!='-')||(p[3]!='p'&&p[3]!='s'))return 0;
        u32 permission=(p[0]=='r'?1:0)|(p[1]=='w'?2:0)|(p[2]=='x'?4:0);p+=4;
        if(p==at||*p++!=' '||!parse_hex(&p,at,&offset)||p==at||*p++!=' ')return 0;
        while(p<at&&*p==' ')p++;
        if(!parse_hex(&p,at,&major)||p==at||*p++!=':'||!parse_hex(&p,at,&minor)||p==at||*p++!=' ')return 0;
        while(p<at&&*p==' ')p++;
        if(!pbmap_decimal(&p,at,&inode)||(p<at&&*p!=' '))return 0;
        while(p<at&&*p==' ')p++;
        const u8 path[]="/usr/lib/appFw.so";
        u32 app_file=(u64)(at-p)==sizeof(path)-1&&bytes_equal(p,path,sizeof(path)-1);
        if(cohort_map_count==2048||(cohort_map_count&&cohort_maps[cohort_map_count-1].end>start))return 0;
        cohort_maps[cohort_map_count++]=(struct map_region){start,stop,offset,major,minor,inode,permission,0,app_file};
        at++;
    }
    return cohort_map_count!=0;
}
static int cache_cohort_maps_epoch(const u8 *maps,u64 length,u64 epoch) {
    if(cohort_map_count&&maps==cached_maps_ptr&&length==cached_maps_len&&epoch==cached_maps_epoch)
        return 1;
    if(!cache_cohort_maps(maps,length))return 0;
    cached_maps_ptr=maps;cached_maps_len=length;cached_maps_epoch=epoch;
    return 1;
}
static int cohort_bind_app_text(u64 bias) {
    if(!bias||(bias&4095u)||bias>=0x8000000000ULL-0x4489000ULL)return 0;
    u64 first=cohort_map_count;
    for(u64 i=0;i<cohort_map_count;i++)if(cohort_maps[i].start==bias){first=i;break;}
    if(first==cohort_map_count)return 0;
    const struct map_region *identity=cohort_maps+first;
    if(identity->offset||!identity->is_app_file)return 0;
    u64 cursor=bias,limit=bias+0x4489000ULL;
    for(u64 i=first;i<cohort_map_count&&cursor<limit;i++) {
        const struct map_region *m=cohort_maps+i;
        if(m->start!=cursor||m->end>limit||!m->is_app_file||(m->permission&5u)!=5u||
           m->offset!=cursor-bias||m->device_major!=identity->device_major||
           m->device_minor!=identity->device_minor||m->inode!=identity->inode)return 0;
        cursor=m->end;
    }
    if(cursor!=limit)return 0;
    cohort_maps[first].is_app=1u;
    return 1;
}
#endif
