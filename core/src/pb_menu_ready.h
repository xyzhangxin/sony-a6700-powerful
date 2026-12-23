/* Signed, model-bound final-row gates in PB's private native menu root.
 * The original page/rows and all native caches stay allocated. Only one aligned
 * u32 count changes, so readers can finish traversing either complete snapshot.
 * value_hash_lo: page_id[15:0], final_row_index[23:16], reserved[31:24], row_id[63:32].
 */
#ifndef PB_MENU_READY_H
#define PB_MENU_READY_H
static long pb_menu_ready_count(u8 *root, u64 root_rva, u64 bytes,
                                const struct pb_addr_claim *c, u32 running, u32 **count, u32 *value) {
    if (!(c->flags & PB_CLAIM_NATIVE_READY)) return 1;
    if (c->flags != (PB_CLAIM_DATA | PB_CLAIM_NATIVE_READY) ||
        c->rva_start < root_rva || c->rva_len < 40u || (c->rva_start & 3u) ||
        c->rva_start - root_rva > bytes || c->rva_len > bytes - (c->rva_start - root_rva)) return -22;
    u32 index = (u32)(c->value_hash_lo >> 16) & 255u;
    if ((c->value_hash_lo & 0xff000000ULL) || 16u + (u64)(index + 1u) * 24u > c->rva_len) return -22;
    u32 *page = (u32 *)(root + c->rva_start - root_rva);
    if (page[0] != (u32)(c->value_hash_lo & 65535u) ||
        (page[2] != index && page[2] != index + 1u) ||
        *(u32 *)((u8 *)page + 16u + index * 24u) != (u32)(c->value_hash_lo >> 32)) return -95;
    *count = page + 2;
    *value = index + (running ? 1u : 0u);
    return 0;
}
#endif
