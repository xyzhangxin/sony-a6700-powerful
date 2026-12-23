"""Run the freshly built A1 with a minimal simulated PB host. No system calls."""
import struct
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_INTR
from unicorn import arm64_const as arm

BASE, HOST, STATE, RESULT, STACK, END = (0x1000000, 0x2000000, 0x2002000,
                                         0x2004000, 0x2100000, 0x2200000)


def exercise(payload, meta, expected):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    for s in meta['segments']:
        addr = BASE + s['vaddr']
        perm = {4: 1, 5: 5, 6: 3}[s['flags']]
        page = addr & ~4095
        uc.mem_map(page, (addr - page + s['memsz'] + 4095) & ~4095, perm)
        uc.mem_write(addr, payload[s['offset']:s['offset'] + s['filesz']])
    for offset, addend in meta['relocations']:
        uc.mem_write(BASE + offset, struct.pack('<Q', BASE + addend))
    for addr in (HOST, STATE, RESULT):
        uc.mem_map(addr, 4096, 1 if addr == HOST else 3)
    uc.mem_map(STACK, 65536, 3)
    uc.mem_map(END, 4096, 5)

    def reject(cpu, number, data):
        raise ValueError('Host system calls and interrupts unavailable')

    uc.hook_add(UC_HOOK_INTR, reject)

    def call(op, abi=1):
        # ABI v1 through app_state. The mock supplies no camera callbacks.
        uc.mem_write(HOST, struct.pack('<IIQQQQQ', abi, 4, 0, 1, 0, 0, STATE))
        uc.mem_write(RESULT, bytes(16))
        for register, value in ((arm.UC_ARM64_REG_X0, HOST), (arm.UC_ARM64_REG_X1, op),
                                (arm.UC_ARM64_REG_X2, 0), (arm.UC_ARM64_REG_X3, RESULT),
                                (arm.UC_ARM64_REG_SP, STACK + 65536), (arm.UC_ARM64_REG_LR, END)):
            uc.reg_write(register, value)
        uc.emu_start(BASE + meta['entry_offset'], END, timeout=500000, count=100000)
        if uc.reg_read(arm.UC_ARM64_REG_PC) != END:
            raise ValueError('Entry exceeded simulation limit')
        rc = uc.reg_read(arm.UC_ARM64_REG_X0)
        return rc - (1 << 64) if rc >> 63 else rc, int.from_bytes(uc.mem_read(RESULT, 8), 'little')

    if call(1, 2)[0] >= 0 or call(1)[0] != 0:
        raise ValueError('PROBE must reject incompatible ABI and accept ABI v1')
    steps = []
    for i, (name, op, codes) in enumerate([('start', 2, (0,)), ('repeat', 2, (0, 1)),
                                            ('stop', 3, (0,)), ('restart', 2, (0,)),
                                            ('stop_again', 3, (0,))]):
        rc, detail = call(op)
        if rc not in codes or detail != expected[i]:
            raise ValueError(f'{name}: rc={rc}, detail={detail}, expected rc={codes}, detail={expected[i]}')
        steps.append(dict(op=name, rc=rc, detail=detail))
    return steps
