#include "pb_clook_photo.h"

/* Conservative allowlist for the two original encoder templates. The rating
 * digit is mutable. Existing keywords, PB records and foreign packets pass through. */
static const char header[] =
    "<?xpacket begin='\xef\xbb\xbf' id='W5M0MpCehiHzreSzNTczkc9d'?>\n"
    "<x:xmpmeta xmlns:x='adobe:ns:meta/' x:xmptk=''>\n"
    "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>\n"
    " <rdf:Description rdf:about=''\n  xmlns:xmp='http://ns.adobe.com/xap/1.0/'>\n  <xmp:Rating>";
static const char rating_end[] = "</xmp:Rating>\n </rdf:Description>\n";
static const char tail[] = "</rdf:RDF>\n</x:xmpmeta>\n";
static const char trailer[] = "<?xpacket end='w'?>";
static const char node[] = "<rdf:Description rdf:about=\"\" xmlns:pb=\"https://pb.susukele.com/ns/look/1.0/\" "
                           "xmlns:dc=\"http://purl.org/dc/elements/1.1/\" pb:Mask=\"";
static const char check[] = "\" pb:Check=\"";
static const char keywords[] = "\"><dc:subject><rdf:Bag><rdf:li>PowerBox ";
static const char end[] = "</rdf:li></rdf:Bag></dc:subject></rdf:Description>\n";
static const char digits[] = "0123456789abcdef";
static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
#define LEN(x) (sizeof(x)-1u)
#define INSERT (LEN(header)+1u+LEN(rating_end))
#define MASK64 (4u*((PB_LOOK_ICON_BYTES+2u)/3u))
#define SPRITE (80u*35u*2u)

static int same(const uint8_t *p, const char *s) {
    while (*s) if (*p++ != (uint8_t)*s++) return 0;
    return 1;
}
static int envelope(const uint8_t *p, size_t n) {
    return p && (n==4096 || n==57315) && same(p,header) && p[LEN(header)]>='0' &&
        p[LEN(header)]<='5' && same(p+LEN(header)+1,rating_end) && same(p+n-LEN(trailer),trailer);
}
static int overlap(const void *a, size_t n, const void *b, size_t m) {
    uintptr_t x=(uintptr_t)a, y=(uintptr_t)b;
    return n && m && (x>=y ? x-y<m : y-x<n);
}
static void add(struct pb_photo_text *w, uint8_t c) {
    if (w->used < sizeof w->data) w->data[w->used++]=c;
}
static void put(struct pb_photo_text *w, const char *s) {
    while (*s) add(w,(uint8_t)*s++);
}
static void number(struct pb_photo_text *w, int v) {
    if (v<0) { add(w,'-'); v=-v; }
    if (v>=100) add(w,'0'+v/100);
    if (v>=10) add(w,'0'+(v/10)%10);
    add(w,'0'+v%10);
}
static void hex(struct pb_photo_text *w, const uint8_t *p) {
    for (unsigned i=0;i<32;++i) { add(w,digits[p[i]>>4]); add(w,digits[p[i]&15]); }
}
static int text(struct pb_photo_text *w, const char *s, size_t max) {
    size_t n=0;
    while (n<max && s[n]) ++n;
    if (n==max || !pb_look_text_valid((const uint8_t *)s,n,0)) return 0;
    for (size_t i=0;i<n;++i) {
        switch (s[i]) {
        case '&': put(w,"&amp;"); break;
        case '"': put(w,"&quot;"); break;
        case '<': put(w,"&lt;"); break;
        case '>': put(w,"&gt;"); break;
        default: add(w,(uint8_t)s[i]);
        }
    }
    return 1;
}
static int build(struct pb_photo_text *w, const struct pb_photo_look *s, const char *frame) {
    w->used=0;
    put(w,node);
    unsigned ink=0, clear=0;
    for (unsigned i=0;i<PB_LOOK_ICON_BYTES;i+=3) {
        unsigned n=PB_LOOK_ICON_BYTES-i, v=s->mask[i]<<16;
        if (n>1) v|=s->mask[i+1]<<8;
        if (n>2) v|=s->mask[i+2];
        add(w,alphabet[v>>18]); add(w,alphabet[(v>>12)&63]);
        add(w,n>1 ? alphabet[(v>>6)&63] : '=');
        add(w,n>2 ? alphabet[v&63] : '=');
    }
    for (unsigned i=0;i<PB_LOOK_ICON_BYTES;++i) { ink|=s->mask[i]; clear|=!s->mask[i]; }
    if (!ink || !clear) return 0;
    put(w,"\" pb:MaskSHA256=\""); hex(w,s->mask_sha);
    put(w,"\" pb:AssetSHA256=\""); hex(w,s->asset_sha);
    put(w,"\" pb:ColorSHA256=\""); hex(w,s->color_sha);
    put(w,"\" pb:Format=\""); number(w,s->version);
    put(w,"\" pb:Custom=\""); number(w,s->user);
    put(w,"\" pb:Slot=\""); number(w,s->slot);
    put(w,"\" pb:Tuning=\"");
    for (unsigned i=0;i<8;++i) { if (i) add(w,','); number(w,s->tunes[i]); }
    put(w,"\" pb:Name=\""); if (!text(w,s->name,sizeof s->name)) return 0;
    put(w,"\" pb:Tag=\""); if (!text(w,s->tag,sizeof s->tag)) return 0;
    put(w,"\" pb:Label=\""); if (!text(w,s->label,5)) return 0;
    if (frame) { put(w,"\" pb:Frame=\""); put(w,frame); }
    put(w,check);
    size_t pos=w->used;
    put(w,"00000000"); put(w,keywords);
    if (!text(w,s->label,5)) return 0;
    add(w,' ');
    if (!text(w,s->name,sizeof s->name)) return 0;
    put(w,end);
    if (w->used==sizeof w->data) return 0;
    uint32_t crc=pb_look_crc32(w->data,w->used);
    for (unsigned i=0;i<8;++i) w->data[pos+i]=digits[(crc>>(28-4*i))&15];
    return 1;
}
static int ready(struct pb_photo_packet p, size_t expected) {
    if (!p.len) return !p.bytes;
    if (p.len!=expected || !envelope(p.bytes,p.len) || !same(p.bytes+INSERT,tail)) return 0;
    for (size_t i=INSERT+LEN(tail);i<p.len-LEN(trailer);++i)
        if (p.bytes[i]!=' ' && p.bytes[i]!='\n') return 0;
    return 1;
}
static void commit(struct pb_photo_packet p, const struct pb_photo_text *w) {
    if (!p.len) return;
    for (size_t i=0;i<w->used;++i) p.bytes[INSERT+i]=w->data[i];
    for (size_t i=0;i<LEN(tail);++i) p.bytes[INSERT+w->used+i]=tail[i];
}
static int encode_frame(const struct pb_photo_look *s, uint64_t gen, uint64_t id,
                    struct pb_photo_packet j, struct pb_photo_packet a, struct pb_photo_text *w, const char *frame) {
    if (!s || !w || !gen || !id || gen!=s->generation || id!=s->exposure || s->preview ||
        s->user<1 || s->user>6 || s->slot<1 || s->slot>10 || s->version<1 || s->version>2 ||
        s->cp_mode!=PB_CLOOK_CP_MODE_BASE+s->slot-1 || (!j.len && !a.len) ||
        overlap(j.bytes,j.len,a.bytes,a.len) || overlap(w,sizeof *w,s,sizeof *s) ||
        overlap(w,sizeof *w,j.bytes,j.len) || overlap(w,sizeof *w,a.bytes,a.len) ||
        overlap(s,sizeof *s,j.bytes,j.len) || overlap(s,sizeof *s,a.bytes,a.len) ||
        !ready(j,57315) || !ready(a,4096) || !build(w,s,frame)) return 0;
    commit(j,w);
    commit(a,w);
    return 1;
}

int pb_photo_encode(const struct pb_photo_look *s, uint64_t gen, uint64_t id,
                    struct pb_photo_packet j, struct pb_photo_packet a, struct pb_photo_text *w) {
    return encode_frame(s,gen,id,j,a,w,0);
}

static unsigned decode(uint8_t c) {
    if (c>='A' && c<='Z') return c-'A';
    if (c>='a' && c<='z') return c-'a'+26;
    if (c>='0' && c<='9') return c-'0'+52;
    return c=='+' ? 62 : c=='/' ? 63 : 64;
}

/* Fixed canonical packet emitted above. No general XML parser, path lookup,
 * mutable registry or untrusted resource index on the drawing path. */
static int read_mask(const uint8_t *p, uint8_t *mask) {
    uint8_t bytes[2048];
    size_t pos=0, n=0;
    if (!same(p,node) || !same(p+LEN(node)+MASK64,"\" pb:MaskSHA256=\"")) return 0;
    for (size_t i=LEN(node)+MASK64;i<sizeof bytes;++i) {
        if (same(p+i,check)) {if (pos) return 0; pos=i+LEN(check);}
        if (same(p+i,end)) {n=i+LEN(end);break;}
    }
    if (!pos || n>=sizeof bytes || pos+8+LEN(keywords)>=n || !same(p+pos+8,keywords) ||
        !same(p+n,tail)) return 0;
    for (size_t i=0;i<n;++i) bytes[i]=(i>=pos && i<pos+8) ? '0' : p[i];
    uint32_t crc=pb_look_crc32(bytes,n);
    for (unsigned i=0;i<8;++i) if (p[pos+i]!=digits[(crc>>(28-4*i))&15]) return 0;
    p+=LEN(node);
    if (p[MASK64-1]!='=') return 0;
    unsigned acc=0,bits=0,count=0;
    for (unsigned i=0;i<MASK64-1;++i) {
        unsigned v=decode(p[i]);
        if (v>=64) return 0;
        acc=(acc<<6)|v;
        bits+=6;
        if (bits>=8) { bits-=8; mask[count++]=(uint8_t)(acc>>bits); }
    }
    return count==PB_LOOK_ICON_BYTES && !(acc&3);
}

int pb_photo_icon(const uint8_t *packet, size_t len, uint32_t available, uint32_t mode,
                  uint32_t id, const uint8_t *src, size_t bytes, uint8_t *out, size_t capacity) {
    uint8_t mask[PB_LOOK_ICON_BYTES];
    if (available!=1 || mode!=0 || id!=0x02000709u || bytes!=SPRITE || capacity<SPRITE ||
        !src || !out || overlap(src,bytes,out,SPRITE) || overlap(packet,len,out,SPRITE) ||
        !envelope(packet,len) || !read_mask(packet+INSERT,mask) ||
        pb_look_crc32(src,bytes)!=0x448db751u) return 0;
    /* Unnumbered 70x35 white ST, unlike the numbered Custom menu rows.
     * Keep the exact native frame. Change only the private glyph rectangle. */
    for (size_t i=0;i<bytes;++i) out[i]=src[i];
    for (unsigned y=0;y<19;++y) for (unsigned x=0;x<24;++x) {
        unsigned a=0,edge=0;
        for (unsigned j=y?y-1:0;j<=y+1 && j<19;++j)
            for (unsigned i=x?x-1:0;i<=x+1 && i<24;++i) {
                unsigned v=(mask[j*26+(i*26+13)/24]*15+127)/255;
                if (i==x && j==y) a=v;
                if (v>edge) edge=v;
            }
        unsigned c=(13*a+7)/15;
        size_t at=2*((y+10)*80+22+x);
        out[at]=(uint8_t)((c<<4)|edge);
        out[at+1]=(uint8_t)(17*c);
    }
    return 1;
}

/* Read-only, bounded directory lookup for the two original still encoders.
 * Reject ambiguity. No pointer from EXIF survives the current frame. */
struct still_meta {
    size_t xmp, length;
    const uint8_t *date;
    uint32_t tune[8], subsec;
    const uint8_t *body;
};
static uint32_t le16(const uint8_t *p) { return p[0]|((uint32_t)p[1]<<8); }
static uint32_t le32(const uint8_t *p) { return le16(p)|(le16(p+2)<<16); }
static int bytes_equal(const void *a,const void *b,size_t n) {
    const uint8_t *x=a,*y=b;
    for (size_t i=0;i<n;++i) if (x[i]!=y[i]) return 0;
    return 1;
}
static int field(const uint8_t *t,size_t size,size_t at,uint16_t tag,uint16_t kind,
                 uint32_t count,uint32_t *out) {
    if (at<8 || at>size || size-at<6) return 0;
    uint32_t n=le16(t+at);
    if (!n || n>1024 || n>(size-at-6)/12) return 0;
    int found=0;
    for (uint32_t i=0;i<n;++i) {
        const uint8_t *p=t+at+2+12*i;
        if (le16(p)!=tag) continue;
        if (found || le16(p+2)!=kind || (count && le32(p+4)!=count)) return 0;
        *out=le32(p+8);
        found=1;
    }
    return found;
}

static int parse_still(const uint8_t *raw,size_t n,int jpeg,struct still_meta *m) {
    static const char xmp_id[]="http://ns.adobe.com/xap/1.0/";
    static const uint16_t tags[8]={0x2004,0x2033,0x2032,0x2034,0x2005,0x2006,0x2035,0x2036};
    if (!raw || n<32) return 0;
    const uint8_t *t=raw;
    size_t size=n;
    if (jpeg) {
        if (!bytes_equal(raw,"\xff\xd8\xff\xe1",4) || !bytes_equal(raw+6,"Exif\0\0",6)) return 0;
        size_t next=4+raw[4]*256u+raw[5];
        if (next<20 || next>n || n-next<4+sizeof xmp_id+57315 ||
            !bytes_equal(raw+next,"\xff\xe1\xe0\x02",4) ||
            !bytes_equal(raw+next+4,xmp_id,sizeof xmp_id)) return 0;
        m->xmp=next+4+sizeof xmp_id;
        m->length=57315;
        t=raw+12;
        size=next-12;
    }
    if (size<64 || !bytes_equal(t,"II*\0\x08\0\0\0",8)) return 0;
    uint32_t model,exif,maker,name,mode,date;
    if (!field(t,size,8,0x0110,2,10,&model) || model>size-10 ||
        !bytes_equal(t+model,"ILCE-6700",10) || !field(t,size,8,0x8769,4,1,&exif) ||
        !field(t,size,exif,0x9003,2,20,&date) || date>size-20 || t[date+19]!=0 ||
        !field(t,size,exif,0x927c,7,jpeg?38236:38224,&maker) ||
        maker>size || size-maker<(jpeg?38236u:38224u)) return 0;
    if (jpeg) {
        if (!bytes_equal(t+maker,"SONY DSC \0\0\0",12)) return 0;
        maker+=12;
    } else {
        uint32_t start;
        if (!field(t,size,8,700,1,4096,&start) || start!=374 || exif<4470 ||
            maker<4470 || date<4470 || model>start-10 || le16(t+8)>(start-14)/12) return 0;
        m->xmp=start;
        m->length=4096;
    }
    size_t end=(size_t)maker+38224;
    if (!field(t,end,maker,0xb020,2,16,&name) || name<maker || name>end-16 ||
        !bytes_equal(t+name,"Standard",9) || !field(t,end,maker,0xb029,4,1,&mode) || mode) return 0;
    for (unsigned i=0;i<8;++i)
        if (!field(t,end,maker,tags[i],9,1,&m->tune[i])) return 0;
    /* A real encoder delivery must have both tags. These fields are not
     * required by the historical packet-only tests. Never export body ID. */
    uint32_t body;
    m->body=0;
    if (field(t,size,exif,0x9291,2,4,&m->subsec) &&
        field(t,size,exif,0xa431,2,9,&body) && body<=size-9 && !t[body+8] &&
        t[body] && (jpeg || body>=4470)) m->body=t+body;
    m->date=t+date;
    return 1;
}

static int frame_stamp(const struct still_meta *m,char stamp[24]) {
    if (!m->body || m->subsec>>24) return 0;
    for (unsigned i=0;i<19;++i) stamp[i]=(char)m->date[i];
    stamp[19]='.';
    for (unsigned i=0;i<3;++i) {
        unsigned c=(m->subsec>>(i*8))&255;
        if (c<'0' || c>'9') return 0;
        stamp[20+i]=(char)c;
    }
    stamp[23]=0;
    return 1;
}

static int attach_frame(const struct pb_photo_look *s,uint64_t gen,uint64_t id,const char taken[20],
                    struct pb_photo_packet jpg,struct pb_photo_packet arw,struct pb_photo_text *w,
                    int milliseconds) {
    char frame[24];
    const uint8_t *body=0;
    struct pb_photo_packet files[2]={jpg,arw};
    if (!s || !w || !taken || overlap(jpg.bytes,jpg.len,arw.bytes,arw.len)) return 0;
    for (unsigned i=0;i<2;++i) {
        struct still_meta m;
        struct pb_photo_packet *p=&files[i];
        if (!p->bytes && !p->len) continue;
        if (overlap(p->bytes,p->len,w,sizeof *w) || overlap(p->bytes,p->len,s,sizeof *s) ||
            !parse_still(p->bytes,p->len,i==0,&m) || !bytes_equal(m.date,taken,20)) return 0;
        for (unsigned j=0;j<8;++j) if (m.tune[j]!=(uint32_t)(int32_t)s->tunes[j]) return 0;
        if (milliseconds>=0) {
            if (!frame_stamp(&m,frame) || (body && !bytes_equal(body,m.body,9)) ||
                (frame[20]-'0')*100+(frame[21]-'0')*10+frame[22]-'0'!=milliseconds) return 0;
            body=m.body;
        }
        p->bytes+=m.xmp;
        p->len=m.length;
    }
    return encode_frame(s,gen,id,files[0],files[1],w,body ? frame : 0);
}
int pb_photo_attach(const struct pb_photo_look *s,uint64_t gen,uint64_t id,const char taken[20],
                    struct pb_photo_packet jpg,struct pb_photo_packet arw,struct pb_photo_text *w) {
    return attach_frame(s,gen,id,taken,jpg,arw,w,-1);
}
int pb_photo_render(const uint8_t *file,size_t n,uint32_t available,uint32_t resource,
                    const uint8_t *src,size_t bytes,uint8_t *out,size_t capacity) {
    struct still_meta m;
    if (!file || !n || overlap(file,n,out,SPRITE) || !parse_still(file,n,file[0]==255,&m)) return 0;
    return pb_photo_icon(file+m.xmp,m.length,available,0,resource,src,bytes,out,capacity);
}

/* No global "last selected LUT". One instance belongs to one encoder job. */
enum { PHOTO_EMPTY, PHOTO_INITIALIZING, PHOTO_PENDING, PHOTO_CLOSED };
static int claim(struct pb_photo_job *job, uint32_t old, uint32_t next) {
    return job && __atomic_compare_exchange_n(&job->state,&old,next,0,
                                               __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
int pb_photo_begin(struct pb_photo_job *job,const struct pb_photo_look *s,
                   uint32_t formats,const char taken[20]) {
    static const int8_t lo[8]={-9,-9,-9,0,-9,0,1,0},hi[8]={9,9,9,9,9,9,5,9};
    static const char pattern[]="0000:00:00 00:00:00";
    if (!s || !job || !taken || overlap(job,sizeof *job,s,sizeof *s) ||
        overlap(job,sizeof *job,taken,20) || !s->generation || !s->exposure ||
        !formats || formats>3 || s->preview || s->user<1 || s->user>6 ||
        s->slot<1 || s->slot>PB_CLOOK_CUSTOM_SLOTS || s->version<1 || s->version>2 ||
        s->cp_mode!=PB_CLOOK_CP_MODE_BASE+s->slot-1 || taken[19]) return 0;
    for (unsigned i=0;i<8;++i) if (s->tunes[i]<lo[i] || s->tunes[i]>hi[i]) return 0;
    for (unsigned i=0;i<19;++i)
        if (pattern[i]=='0' ? (taken[i]<'0'||taken[i]>'9') : taken[i]!=pattern[i]) return 0;
    if (!claim(job,PHOTO_EMPTY,PHOTO_INITIALIZING)) return 0;
    job->formats=formats;
    job->shot=*s;
    for (unsigned i=0;i<20;++i) job->taken[i]=taken[i];
    __atomic_store_n(&job->state,PHOTO_PENDING,__ATOMIC_RELEASE);
    return 1;
}
int pb_photo_cancel(struct pb_photo_job *job) {
    return claim(job,PHOTO_PENDING,PHOTO_CLOSED);
}
static int belongs(const struct pb_photo_job *job,struct pb_photo_part p,unsigned role) {
    if (!(job->formats&role))
        return !p.generation && !p.exposure && !p.prefix.bytes && !p.prefix.len;
    return p.generation==job->shot.generation && p.exposure==job->shot.exposure &&
           p.prefix.bytes && p.prefix.len && !overlap(job,sizeof *job,p.prefix.bytes,p.prefix.len);
}
static int finish_frame(struct pb_photo_job *job,uint64_t generation,
                    struct pb_photo_part jpg,struct pb_photo_part arw,struct pb_photo_text *w,int ms) {
    if (!job || !w || overlap(w,sizeof *w,job,sizeof *job) ||
        overlap(job,sizeof *job,jpg.prefix.bytes,jpg.prefix.len) ||
        overlap(job,sizeof *job,arw.prefix.bytes,arw.prefix.len) ||
        !claim(job,PHOTO_PENDING,PHOTO_CLOSED)) return 0;
    if (generation!=job->shot.generation || !belongs(job,jpg,PB_PHOTO_JPEG) ||
        !belongs(job,arw,PB_PHOTO_ARW)) return 0;
    return attach_frame(&job->shot,generation,job->shot.exposure,job->taken,
                        jpg.prefix,arw.prefix,w,ms);
}
int pb_photo_finish(struct pb_photo_job *job,uint64_t generation,
                    struct pb_photo_part jpg,struct pb_photo_part arw,struct pb_photo_text *w) {
    return finish_frame(job,generation,jpg,arw,w,-1);
}
int pb_photo_finish_original(struct pb_photo_job *job,uint64_t generation,
                    struct pb_photo_part jpg,struct pb_photo_part arw,struct pb_photo_text *w,uint32_t ms) {
    return finish_frame(job,generation,jpg,arw,w,ms<=999 ? (int)ms : 1000);
}
int pb_photo_present(uint64_t selected,uint64_t loaded,const uint8_t *file,size_t n,
                     uint32_t available,uint32_t resource,const uint8_t *src,
                     size_t bytes,uint8_t *out,size_t capacity) {
    return selected && selected==loaded &&
           pb_photo_render(file,n,available,resource,src,bytes,out,capacity);
}


/* Only the checked XMP node of the currently selected original may supply
 * its glyph. Milliseconds supplement (never replace) the owner's view ID. */
int pb_photo_present_original(uint64_t selected,uint64_t loaded,const uint8_t *file,size_t n,
                     uint32_t available,uint32_t resource,const uint8_t *src,
                     size_t bytes,uint8_t *out,size_t capacity) {
    struct still_meta m;
    char stamp[24];
    static const char key[]="\" pb:Frame=\"";
    if (!selected || selected!=loaded || !file || !n || overlap(file,n,out,SPRITE) ||
        !parse_still(file,n,file[0]==255,&m) || !frame_stamp(&m,stamp)) return 0;
    const uint8_t *p=file+m.xmp+INSERT;
    for (size_t i=LEN(node)+MASK64;i+LEN(key)+23+LEN(check)<2048;++i) {
        if (same(p+i,check)) return 0;
        if (!same(p+i,key)) continue;
        if (!bytes_equal(p+i+LEN(key),stamp,23) || !same(p+i+LEN(key)+23,check)) return 0;
        return pb_photo_icon(file+m.xmp,m.length,available,0,resource,src,bytes,out,capacity);
    }
    return 0;
}
