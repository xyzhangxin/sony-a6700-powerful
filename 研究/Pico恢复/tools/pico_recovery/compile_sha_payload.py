"""Private fixed-RAM compiler shared by SHA probe and fixed continuation."""
import subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile
from build_probe import BIN_TOOLS
from prepare import PIN,file_sha
HERE=Path(__file__).resolve().parent

def compile_image(preparation,out,name):
    ref=preparation/'pinned-upstream/payloads/fastboot';src=out/'source'
    import json
    for file,digest in json.loads(PIN.read_text(encoding='utf-8'))['files'].items():
        if file_sha(preparation/'pinned-upstream'/file)!=digest:raise ValueError('Pinned source changed')
    flags=['-target','aarch64-none-elf','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-common',
        '-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(ref/'include'),'-I'+str(src)]
    sources=[src/file for file in ('main.c','no_cp.c','fastboot.c','sdhci.c','usb.c','sha256_runtime.c','sha256_armv8.c')]
    sources += [ref/'src'/file for file in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c')]
    objects=[]
    for source in sources:
        obj=out/(source.stem+'.o');objects.append(obj)
        arch=['-march=armv8-a+crypto','-mstrict-align'] if source.stem=='sha256_armv8' else ['-march=armv8-a','-mgeneral-regs-only','-mstrict-align']
        result=subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,*arch,'-c',str(source),'-o',str(obj)],capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stderr)
    elf=out/(name+'.elf');binary=out/(name+'.bin')
    result=subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(ref/'fastboot.ld'),'--gc-sections','--build-id=none',
        '-o',str(elf),*map(str,objects)],capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf),str(binary)],check=True,capture_output=True)
    with elf.open('rb') as f:
        e=ELFFile(f);symbols={s.name:int(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
        entry=int(e.header['e_entry'])
    if entry!=0xfe020000 or not 0<binary.stat().st_size<=65536:raise ValueError('Payload exceeds fixed ESRAM')
    return elf,binary,symbols
