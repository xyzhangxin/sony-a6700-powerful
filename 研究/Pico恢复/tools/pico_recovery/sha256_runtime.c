/* SPDX-License-Identifier: GPL-3.0-only
 * Runtime SHA2 capability selection. The FP trap control is restored after
 * each hash context; no storage, power-MCU or watchdog register is touched.
 */
typedef unsigned int u32;
typedef unsigned long long u64;
u32 full_sha_use_ce,full_sha_force_scalar,full_sha_ce_supported,full_sha_current_el;
u64 full_sha_isar0;
static u32 full_sha_probed;
void full_sha_probe(void)
{
    if(full_sha_probed)return;
    u64 el,isar;
    __asm__ volatile("mrs %0, CurrentEL":"=r"(el));
    __asm__ volatile("mrs %0, ID_AA64ISAR0_EL1":"=r"(isar));
    full_sha_current_el=(u32)((el>>2)&3);full_sha_isar0=isar;
    u32 sha2=(u32)((isar>>12)&15);
    full_sha_ce_supported=full_sha_current_el==3 && (sha2==1 || sha2==2);
    full_sha_probed=1;
}
u64 full_sha_begin(void)
{
    u64 saved=0;full_sha_probe();full_sha_use_ce=0;
    if(full_sha_ce_supported && !full_sha_force_scalar) {
        u64 enabled;
        __asm__ volatile("mrs %0, CPTR_EL3":"=r"(saved));enabled=saved&~(1ull<<10);
        __asm__ volatile("msr CPTR_EL3, %0\n isb"::"r"(enabled):"memory");
        full_sha_use_ce=1;
    }
    return saved;
}
void full_sha_close(u64 saved)
{
    if(full_sha_use_ce) {
        full_sha_use_ce=0;
        __asm__ volatile("msr CPTR_EL3, %0\n isb"::"r"(saved):"memory");
    }
}
