/* SPDX-License-Identifier: GPL-3.0-only
 * Fixed-unit complete raw reader; no SDM2 dependency, no storage data writer.
 */
#include "private_full_identity.h"
static int full_geometry_qualified;
static int full_geometry(u32 *user,u32 *boot)
{
    if (!full_geometry_qualified) {
        if (recovery_read_identity(recovery_cid,recovery_ext)!=MMC_OK) return -1;
        for (u32 i=0;i<16;i++) if (recovery_cid[i]!=full_expected_cid[i]) return -2;
        if (le32(recovery_ext+212)!=FULL_USER_SECTORS || recovery_ext[226]!=32 ||
            recovery_ext[33]!=0) return -3;
        recovery_identity_valid=1;full_geometry_qualified=1;
    }
    *user=FULL_USER_SECTORS;*boot=FULL_BOOT_SECTORS;return 0;
}
static void full_report(void)
{
    u32 user,boot;
    if (full_geometry(&user,&boot)) {fb_info("RPROBE-FAIL full geometry/unit");return;}
    recovery_probe_report();
    for (u32 off=0;off<512;off+=24) {
        char line[64];u32 n=str_append(line,0,sizeof(line),"FEXT ");
        n+=hex_format(line+n,off,3);line[n++]=' ';
        for(u32 i=off;i<off+24 && i<512;i++) n+=hex_format(line+n,recovery_ext[i],2);
        line[n]=0;fb_info(line);
    }
}
