/* Include in the editor after the two Sony caption tables. Only 3.2.23
 * enables this. The 3.2.22 build and its source remain reproducible. */
#ifndef PB_C6_KEEP_PARENT
#define PB_C6_KEEP_PARENT 0
#endif

#if PB_C6_KEEP_PARENT
#define C6_PARENT_VERSION "3.2.23"
static void c6_remember_parent(u32 value) {
    /* Called only after checking the actual selector, base, binding and LUT.
     * Keep a native resource ID, never a user, label, or language policy. */
    __atomic_store_n(&g_c6.last_parent_resource, value, __ATOMIC_RELEASE);
}

static void c6_parent_pair(u32 base, u32 *primary, u32 *alternate) {
    *primary = c6_names[base];
    *alternate = c6_short[base];
    u32 last = __atomic_load_n(&g_c6.last_parent_resource, __ATOMIC_ACQUIRE);
    if (!last || last == *primary || last == *alternate) return;
    /* During preview, the list may register a new base, but MENU can
     * restore the old one without repainting the list. Reserve one of
     * our two exact-match clients for either outcome, in the resource
     * variant last rendered on the parent page. All callbacks recheck
     * the live model, including when two custom rows share a base. */
    for (u32 i=0; i<C_STOCK_COUNT; ++i) {
        if (last == c6_names[i]) { *alternate = last; return; }
        if (last == c6_short[i]) { *primary = last; return; }
    }
}
#else
#define C6_PARENT_VERSION "3.2.22"
#define c6_remember_parent(value) ((void)0)
#endif
