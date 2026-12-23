"""Build a separately identified, storage-read-only recovery qualification RAM image."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
from elftools.elf.elffile import ELFFile
from prepare import ROOT,REPO,PIN,sha,file_sha,save_json

HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-RECOVERY-PROBE1'
BIN_TOOLS=ROOT/'.toolchains/llvm-ndk-r27c/bin'

def replace_once(text, old, new):
    if text.count(old)!=1:raise ValueError('Pinned source edit is ambiguous or missing')
    return text.replace(old,new)

def original_fragments():
    source=(REPO/'源码/脚本/构建相机引导.py').read_text(encoding='utf-8')
    tree=ast.parse(source)
    namespace={'re':re}
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='replace_fn')
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'fixed-builder-function','exec'),namespace)
    fragments={}
    for node in ast.walk(tree):
        if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Attribute) or node.func.attr!='write_text':continue
        expr=node.func.value
        if isinstance(expr,ast.BinOp) and isinstance(expr.right,ast.Constant) and expr.right.value in ('main.c','no_cp.c'):
            fragments[expr.right.value]=ast.literal_eval(node.args[0])
    if set(fragments)!= {'main.c','no_cp.c'}:raise ValueError('Fixed AP-only source fragments not found')
    return fragments,namespace['replace_fn']

def build(preparation,out):
    preparation,out=Path(preparation).resolve(),Path(out).resolve()
    if out.exists():raise ValueError('Use a new build directory')
    pin=json.loads(PIN.read_text(encoding='utf-8'))
    upstream=preparation/'pinned-upstream'
    for name,digest in pin['files'].items():
        if file_sha(upstream/name)!=digest:raise ValueError('Pinned snapshot changed: '+name)
    plan=json.loads((preparation/'plan.json').read_text(encoding='utf-8'))
    if not plan['write_release_blocked'] or plan['hardware_write_executed']:
        raise ValueError('Expected an offline preparation with writes blocked')
    ref=upstream/'payloads/fastboot'
    fragments,replace_fn=original_fragments()
    text=(ref/'src/fastboot.c').read_text(encoding='utf-8')
    text=replace_fn(text,'cmd_help','static void cmd_help(void) { fb_result("A6700 raw recovery probe: storage read only"); }')
    text=replace_fn(text,'cmd_oem','''static void cmd_oem(const char *args)
{
    const char *rest;
    if (str_eq(args,"partition")) { recovery_probe_report(); cmd_partition(); return; }
    rest=str_after(args,"partition dump ");
    if (rest && (str_after(rest,"nflasha ") || str_after(rest,"nflashaB0 ") || str_after(rest,"nflashaB1 "))) {
        cmd_partition_dump(rest); return;
    }
    fb_fail("read-only recovery probe: unavailable");
}''')
    text=replace_fn(text,'fastboot_command','''static void fastboot_command(const char *cmd)
{
    const char *rest;
    if ((rest=str_after(cmd,"getvar:"))!=0) cmd_getvar(rest);
    else if ((rest=str_after(cmd,"oem "))!=0) cmd_oem(rest);
    else if (str_eq(cmd,"upload")) cmd_upload();
    else fb_fail("read-only recovery probe: unavailable");
}''')
    text=replace_once(text,'fb_okay("ILCE-7M4");',f'fb_okay("{PRODUCT}");')
    marker='/* ---- getvar '
    # The report uses existing response helpers and le32, before OEM dispatch.
    at=text.index('static void cmd_oem(')
    text=text[:at]+(HERE/'probe_report.inc').read_text(encoding='utf-8')+'\n'+text[at:]
    sd=(ref/'src/sdhci.c').read_text(encoding='utf-8')
    sd=replace_once(sd,'int mmc_ready;','int mmc_ready;\nstatic u8 recovery_saved_cid[16];')
    old='''    ret = mmc_raw_cmd(2, 0, SDHCI_CMD_RESP_LONG | SDHCI_CMD_CRC_CHECK, 0);
    if (ret)
        goto out;
'''
    new=old+'''    for (u32 i=0;i<4;i++) {
        u32 word=read32(SDHCI_RESPONSE+4*i);
        for (u32 j=0;j<4;j++) recovery_saved_cid[4*i+j]=(u8)(word>>(8*j));
    }
'''
    sd=replace_once(sd,old,new)+(HERE/'probe_sdhci.inc').read_text(encoding='utf-8')
    usb=(ref/'src/usb.c').read_text(encoding='utf-8')
    usb='extern void diag_tick(void);\nextern void diag_set(unsigned int phase);\n'+usb
    for old,new in [('led_activity_tick();','diag_tick();'),('led_activity();','/* independent heartbeat */'),
        ('static void on_reset(void)\n{','static void on_reset(void)\n{\n    diag_set(2);'),
        ('static int handle_get_descriptor(void)\n{','static int handle_get_descriptor(void)\n{\n    diag_set(3);'),
        ('configured = 1;','diag_set(4);\n            configured = 1;')]:
        if old not in usb:raise ValueError('Fixed USB transformation target missing')
        usb=usb.replace(old,new)
    out.mkdir(parents=True);src=out/'source';src.mkdir()
    generated={**fragments,'fastboot.c':text,'sdhci.c':sd,'usb.c':usb}
    for name,body in generated.items():(src/name).write_text(body,encoding='utf-8',newline='\n')
    sources=[src/name for name in generated]
    sources += [ref/'src'/name for name in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c')]
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-mstrict-align','-ffreestanding',
        '-fno-builtin','-fno-stack-protector','-fno-pic','-fno-common','-ffunction-sections','-fdata-sections',
        '-O2','-g','-I'+str(ref/'include')]
    objects=[]
    for source in sources:
        obj=out/(source.stem+'.o');objects.append(obj)
        subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(source),'-o',str(obj)],check=True,capture_output=True)
    elf_path=out/'recovery-probe.elf';bin_path=out/'recovery-probe.bin'
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(ref/'fastboot.ld'),'--gc-sections','--build-id=none',
        '-Map='+str(out/'probe.map'),'-o',str(elf_path),*map(str,objects)],check=True,capture_output=True)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf_path),str(bin_path)],check=True)
    with elf_path.open('rb') as f:
        elf=ELFFile(f);symbols={s.name:int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
        entry=int(elf.header['e_entry'])
        segments=[dict(address=int(s['p_vaddr']),bytes=int(s['p_memsz'])) for s in elf.iter_segments() if s['p_type']=='PT_LOAD']
    forbidden=('mmc_write_blocks','cmd_flash','cmd_download','cetus_bring_up','cmd_exec','cmd_poke','system_reset','darwin_write_block')
    if set(forbidden)&symbols.keys():raise ValueError('Storage writer or unrelated control linked into probe')
    size=bin_path.stat().st_size
    if not 0<size<=65536 or entry!=0xfe020000:raise ValueError('RAM image outside fixed injection window')
    source_files=[Path(__file__),HERE/'prepare.py',HERE/'probe_report.inc',HERE/'probe_sdhci.inc',REPO/'源码/脚本/构建相机引导.py']
    manifest=dict(schema='d6700/pico-recovery-probe/1',product=PRODUCT,storage_data_writes=False,
        camera_access_during_build=False,upstream_commit=pin['commit'],preparation_plan_sha256=file_sha(preparation/'plan.json'),
        binary=dict(file=bin_path.name,bytes=size,sha256=file_sha(bin_path)),entry=entry,segments=segments,
        absent_symbols=list(forbidden),symbols=symbols,
        source_bindings={str(p.relative_to(ROOT)):file_sha(p) for p in source_files},
        generated_source_bindings={name:file_sha(src/name) for name in generated},
        toolchain_version=subprocess.check_output([str(BIN_TOOLS/'clang.exe'),'--version'],text=True).splitlines()[0],
        qualified_by_offline_tests=False,hardware_probe_executed=False,hardware_restore_verified=False)
    save_json(out/'manifest.json',manifest)
    print(json.dumps(dict(status='READ_ONLY_PROBE_BUILT',product=PRODUCT,binary_bytes=size,
        binary_sha256=manifest['binary']['sha256'],write_symbols_absent=True),ensure_ascii=False))
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.out)
