
typedef unsigned long long u64;
typedef unsigned int u32;
typedef unsigned char u8;

#define BOOT_READY 0x148e8bc8ull
#define BOOT_SAVED 0x148e8c00ull
#define STOCK_GETTER 0x2fac320ull
// replaced MAIN_CONTEXT
#define MAIN_CONTEXT 1171456u // 1171456u
// replaced MAIN_FN_FL23_MAIN_UNPACK_SHADOW
#define MAIN_FN_FL23_MAIN_UNPACK_SHADOW 4828u // 4132u
// replaced MAIN_FN_FL23_MAIN_MODEL_PROJECTION
#define MAIN_FN_FL23_MAIN_MODEL_PROJECTION 3272u // 2848u

struct staged_look {
    u64 loaded;
    long status;
    u64 selector;
    u64 startup_word;
    u64 owner;
    u32 page[30];
    u32 mirror[4];
    u32 original_selector;
};

struct pending_look {
    u64 ready;
    u32 selector, outcome;
    u64 context, unpack;
    u32 page[30];
    u64 project;
    u32 mirror[4], original_selector;
    u64 generation;
};
_Static_assert(sizeof(struct pending_look) == 192, "Pending look must fit its reserved App slot");

static u32 original_look(u64 bias) {
    return ((u32(*)(u32))(bias + STOCK_GETTER))(0x530);
}

static int model_queue_empty(u64 bias) {
    const volatile u64 *queue = (const void *)(bias + 0x8d22a20);
    return queue[2] == queue[6];
}

/* Both installed callers consume the ticket before calling this routine.
 * Offer another model event the same ticket only for a temporary busy state. */
static long defer_until_model_idle(u64 bias,u64 owner,const struct staged_look *saved,u64 observed) {
    u64 *record=(void *)(bias+BOOT_READY+0xf8);
    const u64 *epoch=(const void *)(bias+BOOT_READY);
    u64 seen=__atomic_load_n(record,__ATOMIC_ACQUIRE);
    for (;;) {
        if (__atomic_load_n(epoch,__ATOMIC_ACQUIRE)!=observed ||
            __atomic_load_n(record+1,__ATOMIC_ACQUIRE)!=bias ||
            __atomic_load_n(record+2,__ATOMIC_ACQUIRE)!=owner ||
            __atomic_load_n(record+3,__ATOMIC_ACQUIRE)!=(u64)saved) return -116;
        if (seen==observed) return -11;
        if (seen && ((seen&3)!=3 || seen>=observed)) return -116;
        if (__atomic_compare_exchange_n(record,&seen,observed,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
            if (__atomic_load_n(epoch,__ATOMIC_ACQUIRE)==observed) return -11;
            u64 offered=observed;
            __atomic_compare_exchange_n(record,&offered,0,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
            return -116;
        }
    }
}
__attribute__((section(".text.stage_entry")))
long fl23_apply_saved_resident(u64 bias, u64 owned, const struct staged_look *saved, u64 observed) {
    if (!saved || !saved->loaded || saved->status || saved->selector < 17 || saved->selector > 18)
        return -2;
    const u64 *ready = (const void *)(bias + BOOT_READY);
    if (saved->owner != owned || observed <= 3 || (observed & 3) != 3 ||
        (observed & ~3ull) != saved->startup_word ||
        __atomic_load_n(ready, __ATOMIC_ACQUIRE) != observed) return -116;
    u32 current = original_look(bias);
    /* The gate may open while the original selector still holds INVALID.
     * Leave this generation's ticket for the native model's next completion. */
    if (saved->original_selector == 16 && current == 16)
        return defer_until_model_idle(bias,owned,saved,observed);
    int normalized = saved->original_selector == 16 && current == 0;
    if (current >= 16 || (!normalized && current != saved->original_selector)) return -116;
    if (*(const volatile u8 *)(bias + 0x8d22a18) != 1 || !model_queue_empty(bias))
        return defer_until_model_idle(bias,owned,saved,observed);
    struct pending_look *pending = (void *)(bias + BOOT_SAVED);
    if (__atomic_load_n(&pending->ready, __ATOMIC_ACQUIRE)) return -16;
    /* WBI may retain a completed request. Completion belongs to one epoch,
     * not to every later boot. A zero epoch is the old, untagged layout. */
    u64 prior_generation = pending->generation;
    if (pending->outcome > 3) return -116;
    if (pending->outcome && prior_generation == observed) return -16;
    if (prior_generation && ((prior_generation & 3) != 3 || prior_generation > observed))
        return -116;

    pending->selector = (u32)saved->selector;
    pending->context = owned + MAIN_CONTEXT;
    pending->unpack = owned + MAIN_FN_FL23_MAIN_UNPACK_SHADOW;
    for (u32 i = 0; i < 30; ++i) pending->page[i] = saved->page[i];
    pending->project = owned + MAIN_FN_FL23_MAIN_MODEL_PROJECTION;
    for (u32 i = 0; i < 4; ++i) pending->mirror[i] = saved->mirror[i];
    pending->original_selector = current;
    pending->generation = observed;
    pending->outcome = 0;
    if (__atomic_load_n(ready, __ATOMIC_ACQUIRE) != observed) return -116;
    if (original_look(bias)!=current) return -116;
    if (!model_queue_empty(bias)) return defer_until_model_idle(bias,owned,saved,observed);
    __atomic_store_n(&pending->ready, observed, __ATOMIC_RELEASE);
    ((void(*)(u32))(bias + 0x23591c8))((u32)saved->selector);
    return 0;
}
