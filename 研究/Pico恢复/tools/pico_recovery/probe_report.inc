/* Included after the stock response helpers. Read-only CID / EXT_CSD. */
extern int recovery_read_identity(u8 *cid, u8 *ext);
static u8 recovery_cid[16];
static u8 recovery_ext[512] DMA_SECTION;
static int recovery_identity_valid;
static void recovery_probe_report(void)
{
    char line[64];
    u32 n, i;
    if (!recovery_identity_valid) {
        if (recovery_read_identity(recovery_cid, recovery_ext) != MMC_OK) {
            fb_info("RPROBE-FAIL identity read");
            return;
        }
        recovery_identity_valid = 1;
    }
    n = str_append(line, 0, sizeof(line), "RCID ");
    for (i=0;i<16;i++) n += hex_format(line+n,recovery_cid[i],2);
    line[n]=0; fb_info(line);
    n = str_append(line, 0, sizeof(line), "REMMC ");
    n += hex_format(line+n,le32(recovery_ext+212),8);
    line[n++]=' '; n += hex_format(line+n,recovery_ext[226],2);
    line[n]=0; fb_info(line);
    n = str_append(line, 0, sizeof(line), "RCACHE ");
    n += hex_format(line+n,recovery_ext[33],2);
    line[n++]=' '; n += hex_format(line+n,le32(recovery_ext+249),8);
    line[n++]=' '; n += hex_format(line+n,recovery_ext[166],2);
    line[n]=0; fb_info(line);
}
