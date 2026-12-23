/* PB managed native settings, ILCE-6700 2.00. One observer per signed
 * package. The core owns the entire flash transaction and its reversal.
 * No phase, hot stop, setters, stored settings, network or background work. */
#include "pb_app.h"
#include "pb_freestanding.h"
void *memset(void *p,int value,unsigned long n) {
    u8 *q=p; while(n--) *q++=(u8)value; return p;
}
void *memcpy(void *p,const void *s,unsigned long n) {
    u8 *q=p; const u8 *r=s; while(n--) *q++=*r++; return p;
}
#include "pb_json.h"

#if defined(PB_OBSERVE_FTP) == defined(PB_OBSERVE_SHUTTER)
#error Select one native feature
#endif

#ifdef PB_OBSERVE_FTP
#include "pb_ftp_state.h"
#include "pb_ftp_keys.h"
#define APP_ID "com.powerbox.ftp"

static long preflight(const struct pb_host_api *h) {
    struct pb_ftp_state a;
    long rc=pb_ftp_observe(h,&a);
    if(rc) return rc;
    if(!a.camera_idle || !a.transfer_idle || !a.connection_idle ||
       !a.media_released || !a.io_idle) return -16;
    if(a.current!=1 || a.shadow!=1 || a.saved!=1) return -34;
    struct pb_ftp_keys_state keys;
    rc=pb_ftp_keys_observe(h,&keys);
    if(rc) return rc==-16 && keys.verified && keys.bound ? -35 : rc;
    if(!keys.verified || !keys.idle || !keys.released || keys.bound) return -11;
    /* The key checks take 100 reads. Re-sample the live inputs afterwards.
     * This is a consistency check, not a lock on Sony's settings. */
    return pb_ftp_matches_locked(h,&a) && pb_ftp_keys_matches_locked(h,&keys) ? PB_OK : -11;
}
#else
#include "pb_shutter_state.h"
#define APP_ID "com.powerbox.shutter_off"

static long preflight(const struct pb_host_api *h) {
    struct pb_shutter_state a;
    long rc=pb_shutter_observe(h,&a);
    if(rc) return rc;
    if(!a.idle) return -16;
    /* Silent mode can hide a previously selected ON. Check all three. */
    if(a.main_now!=1 || a.main_shadow!=1 || a.main_saved!=1) return -34;
    if(a.link_now!=1 || a.link_shadow!=1 || a.link_saved!=1) return -35;
    return pb_shutter_matches_locked(h,&a) ? PB_OK : -11;
}
#endif

long pb_app_entry(const struct pb_host_api *h,u32 op,u32 phase,void *arg) {
    if(!pb_shutter_host_valid(h) || phase) return PB_ERR_FATAL;
    if(op==PB_OP_PROBE) return PB_OK;
    if(op==PB_OP_STATUS && arg) {
        struct pb_app_status *s=arg;
        s->running=0; s->hot_stop_ready=0; s->generation=h->boot_generation; s->detail=0;
        return PB_OK;
    }
    if(op!=PB_OP_RESOURCE) return PB_ERR_NOTSUP;
    struct pb_resource_request *r=arg;
    if(!r || r->version!=PB_RESOURCE_ABI || r->slot || r->input || r->input_bytes) return -22;
    if(r->action==PB_RESOURCE_PREFLIGHT) return preflight(h);
    /* No owned assets. Never inspect a second time after a committed revert. */
    if(r->action==PB_RESOURCE_CLEANUP) return PB_OK;
    if(!r->output || r->output_cap<256) return -75;
    struct pb_buf b;
    jb_init(&b,(char *)r->output,r->output_cap);
    if(r->action==PB_RESOURCE_DESCRIBE)
        jb_str(&b,"{\"app_id\":\"" APP_ID "\",\"slot_count\":0,\"named\":[\"status\"]}");
    else if(r->action==PB_RESOURCE_LIST) jb_str(&b,"[]");
    else if(r->action==PB_RESOURCE_READ && r->name && pb_streq(r->name,"status",16)) {
        jb_str(&b,"{\"schema\":2,\"persistent_native\":1,\"preflight_rc\":");
        jb_i64(&b,preflight(h));
        jb_str(&b,"}");
    } else return PB_ERR_NOTSUP;
    r->output_bytes=b.len;
    pb_strcopy(r->content_type,"application/json",sizeof(r->content_type));
    return PB_OK;
}
