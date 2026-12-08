/* SPDX-License-Identifier: GPL-3.0-only.
 * Instruction cache only. MMU/data cache must already be disabled.
 * The caller restores the exact entry SCTLR_EL3 on every exit.
 */
static u32 cache_exception_level(void) {
    u64 v;__asm__ volatile("mrs %0, CurrentEL":"=r"(v));return (u32)((v>>2)&3);
}
static u64 cache_control(void) {u64 v;__asm__ volatile("mrs %0, SCTLR_EL3":"=r"(v));return v;}
static int cache_enter(u64 *saved) {
    if(cache_exception_level()!=3)return -1;
    *saved=cache_control();if(*saved&5u)return -2;
    u64 enabled=*saved|(1ull<<12);
    __asm__ volatile("dsb sy\n ic iallu\n dsb sy\n isb\n msr SCTLR_EL3, %0\n isb"::"r"(enabled):"memory");
    return 0;
}
static void cache_leave(u64 saved) {
    __asm__ volatile("dsb sy\n msr SCTLR_EL3, %0\n isb"::"r"(saved):"memory");
}
