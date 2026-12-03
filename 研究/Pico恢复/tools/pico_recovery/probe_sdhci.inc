/* New READ-ONLY qualification operation. CMD8 reads EXT_CSD; no CMD24/25. */
int recovery_read_identity(u8 *cid, u8 *ext)
{
    u32 i;
    int ret;
    if (!mmc_ready) {
        ret=mmc_init();
        if (ret != MMC_OK) return ret;
    }
    for (i=0;i<16;i++) cid[i]=recovery_saved_cid[i];
    ret=wait_inhibit(SDHCI_CMD_INHIBIT|SDHCI_DATA_INHIBIT);
    if (ret) return mmc_fail(ret);
    write16(SDHCI_BLOCK_SIZE,512);
    write16(SDHCI_BLOCK_COUNT,1);
    write16(SDHCI_TRANSFER_MODE,SDHCI_TRNS_BLK_CNT_EN|SDHCI_TRNS_READ);
    dsb();
    ret=send_cmd(8,0,SDHCI_CMD_RESP_SHORT|SDHCI_CMD_CRC_CHECK|
                 SDHCI_CMD_INDEX_CHECK|SDHCI_CMD_DATA_PRESENT,1);
    if (ret) return mmc_fail(ret);
    ret=wait_int(SDHCI_INT_BUF_READ_RDY,CMD_TIMEOUT_TICKS,MMC_ERR_DATA_TIMEOUT);
    if (ret) return mmc_fail(ret);
    for (i=0;i<128;i++) {
        u32 word=read32(SDHCI_BUFFER);
        ext[4*i]=(u8)word; ext[4*i+1]=(u8)(word>>8);
        ext[4*i+2]=(u8)(word>>16); ext[4*i+3]=(u8)(word>>24);
    }
    return mmc_fail(wait_int(SDHCI_INT_XFER_COMPLETE,BUSY_TIMEOUT_TICKS,MMC_ERR_XFER));
}
