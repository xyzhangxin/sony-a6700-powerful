#!/usr/bin/env python3
"""Build relocatable lightweight macOS (.app + .zip) and Windows x64 (.zip) packages.

Zero camera access. Uses the single Go core + embedded verified assets (PowerBox 1.1.2 +
Powerful6700 legacy cleaner), compiles mac_capture from legacy/powerful6700/src/a6700_unlock/native/mac_capture.m,
bundles verified libusb & wdi-simple.exe, and writes exact sizes & SHA-256 sums to release-manifest.json.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
import tarfile

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / 'installer'
RELEASE = ROOT / 'legacy/powerful6700'
VERSION = '1.1.0'
CORE_VERSION, CORE_CODE = '1.1.2', 10102
OUT_DIR = ROOT / 'dist/installer'


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def macos_sdk_env() -> dict[str, str]:
    env = dict(os.environ)
    xcode_sdk = '/Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk'
    if Path(xcode_sdk).is_dir():
        env['SDKROOT'] = xcode_sdk
    env['MACOSX_DEPLOYMENT_TARGET'] = '13.0'
    return env


def zip_directory(src_dir: Path, zip_path: Path, root_name: str) -> None:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(src_dir.rglob('*')):
            if path.is_dir() or path.name.startswith('._') or path.name == '.DS_Store':
                continue
            rel = Path(root_name) / path.relative_to(src_dir)
            info = zipfile.ZipInfo(rel.as_posix())
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = path.stat().st_mode & 0o777
            info.external_attr = (0o100000 | mode) << 16
            zf.writestr(info, path.read_bytes())


def build_macos() -> dict:
    with tempfile.TemporaryDirectory(prefix='pb-macos-app-') as tmp:
        app_dir = Path(tmp) / 'PowerBox 助手.app'
        contents = app_dir / 'Contents'
        macos_dir = contents / 'MacOS'
        res_dir = contents / 'Resources'
        helpers_dir = res_dir / 'helpers'
        lib_dir = res_dir / 'lib'
        for d in (macos_dir, helpers_dir, lib_dir):
            d.mkdir(parents=True, exist_ok=True)

        env = macos_sdk_env()

        # 1. Build Go native macOS binary (WKWebView + single core + embedded verified assets)
        bin_path = macos_dir / 'PowerBoxInstaller'
        subprocess.run(
            ['go', 'build', '-ldflags=-s -w', '-o', str(bin_path), './cmd/powerbox-installer'],
            cwd=INSTALLER,
            env=env,
            check=True,
        )

        # 2. Compile verified mac_capture helper from legacy/powerful6700/src/a6700_unlock/native/mac_capture.m
        capture_src = RELEASE / 'src/a6700_unlock/native/mac_capture.m'
        capture_out = helpers_dir / 'mac_capture'
        clang = subprocess.check_output(['xcrun', '--find', 'clang'], text=True).strip()
        subprocess.run(
            [
                clang, '-O2', '-arch', 'arm64', '-mmacosx-version-min=13.0',
                '-isysroot', env.get('SDKROOT', ''),
                '-fobjc-arc',
                '-framework', 'Foundation', '-framework', 'IOKit', '-framework', 'IOUSBHost',
                str(capture_src), '-o', str(capture_out),
            ],
            check=True,
        )
        os.chmod(capture_out, 0o755)

        # 3. Copy libusb-1.0.dylib and normalize install_name
        libusb_src = Path('/opt/homebrew/opt/libusb/lib/libusb-1.0.0.dylib')
        if not libusb_src.is_file():
            raise RuntimeError(f'Missing libusb dylib: {libusb_src}')
        libusb_dst = lib_dir / 'libusb-1.0.dylib'
        shutil.copyfile(libusb_src, libusb_dst)
        os.chmod(libusb_dst, 0o755)
        subprocess.run(['install_name_tool', '-id', '@rpath/libusb-1.0.dylib', str(libusb_dst)], check=True)

        # 4. App icon, licenses & Info.plist
        icns_src = INSTALLER / 'assets/AppIcon.icns'
        if not icns_src.is_file():
            raise RuntimeError(f'Missing macOS AppIcon.icns: {icns_src} (run scripts/build_icons.py)')
        icns_dst = res_dir / 'AppIcon.icns'
        shutil.copyfile(icns_src, icns_dst)
        for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md'):
            shutil.copyfile(RELEASE / name, res_dir / name)

        plist = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>zh_CN</string>
  <key>CFBundleDisplayName</key>
  <string>PowerBox 助手</string>
  <key>CFBundleExecutable</key>
  <string>PowerBoxInstaller</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.susukele.powerbox-installer</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>PowerBox 助手</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>{VERSION}</string>
  <key>CFBundleVersion</key>
  <string>{VERSION}</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
'''
        (contents / 'Info.plist').write_text(plist, encoding='utf-8')

        # 5. Ad-hoc codesign on APFS (zero AppleDouble ._* noise) & verify self-test
        for item in (libusb_dst, capture_out, bin_path):
            subprocess.run(['codesign', '--force', '--sign', '-', str(item)], check=True)
        subprocess.run(['codesign', '--force', '--sign', '-', str(app_dir)], check=True)
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app_dir)], check=True)

        st = json.loads(subprocess.check_output([str(bin_path), '--cli', 'self-test'], text=True))
        if st.get('status') != 'PASS':
            raise RuntimeError(f'Bundled macOS app self-test failed: {st}')

        zip_path = OUT_DIR / f'PowerBox-Installer-{VERSION}-macOS-arm64.zip'
        zip_directory(app_dir, zip_path, app_dir.name)
        raw_bytes = sum(p.stat().st_size for p in app_dir.rglob('*') if p.is_file())
        bin_bytes = bin_path.stat().st_size
        cap_bytes = capture_out.stat().st_size
        usb_bytes = libusb_dst.stat().st_size

        out_app = OUT_DIR / app_dir.name
        if out_app.exists():
            shutil.rmtree(out_app)
        shutil.copytree(app_dir, out_app)

    return {
        'app_path': str(out_app.relative_to(ROOT)),
        'zip_path': str(zip_path.relative_to(ROOT)),
        'app_raw_bytes': raw_bytes,
        'zip_bytes': zip_path.stat().st_size,
        'zip_sha256': sha256_file(zip_path),
        'binary_bytes': bin_bytes,
        'mac_capture_bytes': cap_bytes,
        'libusb_bytes': usb_bytes,
        'icon_icns_bytes': icns_src.stat().st_size,
        'icon_icns_sha256': sha256_file(icns_src),
        'self_test': st,
    }


def verify_pe_rsrc_section(exe_path: Path) -> bool:
    data = exe_path.read_bytes()
    if len(data) < 0x40 or data[:2] != b'MZ':
        return False
    pe_off = int.from_bytes(data[0x3C:0x40], 'little')
    if pe_off + 24 > len(data) or data[pe_off:pe_off + 4] != b'PE\x00\x00':
        return False
    num_sections = int.from_bytes(data[pe_off + 6:pe_off + 8], 'little')
    opt_size = int.from_bytes(data[pe_off + 20:pe_off + 22], 'little')
    sec_off = pe_off + 24 + opt_size
    for i in range(num_sections):
        off = sec_off + i * 40
        name = data[off:off + 8].rstrip(b'\x00')
        if name == b'.rsrc':
            raw_size = int.from_bytes(data[off + 16:off + 20], 'little')
            return raw_size > 0
    return False


def build_windows() -> dict:
    syso_path = INSTALLER / 'cmd/powerbox-installer/rsrc_windows_amd64.syso'
    if not syso_path.is_file():
        raise RuntimeError(f'Missing Windows icon resource {syso_path} (run scripts/build_icons.py)')

    stage = OUT_DIR / 'PowerBox-Installer-Windows-x64'
    if stage.exists():
        shutil.rmtree(stage)
    (stage / 'driver').mkdir(parents=True, exist_ok=True)

    # 1. Pure-Go cross-compile Windows x64 GUI executable directly from macOS (auto-links .syso icon)
    exe_path = stage / 'PowerBoxInstaller.exe'
    env = dict(os.environ, GOOS='windows', GOARCH='amd64', CGO_ENABLED='0')
    subprocess.run(
        ['go', 'build', '-ldflags=-s -w -H windowsgui', '-o', str(exe_path), './cmd/powerbox-installer'],
        cwd=INSTALLER,
        env=env,
        check=True,
    )
    if not verify_pe_rsrc_section(exe_path):
        raise RuntimeError(f'Built Windows executable is missing .rsrc icon section: {exe_path}')

    # 2. Bundle verified wdi-simple.exe (exact pinned hash from runtime-dependencies.json)
    pins = json.loads((RELEASE / 'desktop/runtime-dependencies.json').read_text(encoding='utf-8'))
    wdi_src = RELEASE / 'desktop/windows/driver/wdi-simple.exe'
    wdi_sha = sha256_file(wdi_src)
    if wdi_sha != pins['libwdi']['binary_sha256']:
        raise RuntimeError(f'wdi-simple.exe SHA-256 mismatch: {wdi_sha}')
    shutil.copyfile(wdi_src, stage / 'driver/wdi-simple.exe')

    # Supply the redistributable DLL from the published Windows 1.1.0 archive.
    dll_bytes = (ROOT / 'dist/libusb-1.0.dll').read_bytes()
    if hashlib.sha256(dll_bytes).hexdigest() != '62ccefaf3f99dc46f6739f803391958cf77c8bc9cb5cf44acda8512709a404db':
        raise RuntimeError('Windows libusb digest mismatch')
    dll_path = stage / 'libusb-1.0.dll'
    dll_path.write_bytes(dll_bytes)

    # 4. Licenses & usage note
    for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md'):
        shutil.copyfile(RELEASE / name, stage / name)
    (stage / 'README-zh.txt').write_text(
        'PowerBox 助手 (Windows x64)\n'
        '===================================\n\n'
        '1. 解压整个文件夹后，双击运行 PowerBoxInstaller.exe。\n'
        '2. 相机开机并保持 USB 连接模式为「大容量存储 (MSC)」，使用数据线连接电脑。\n'
        '3. 新用户可直接一键写入 PowerBox 1.1.2 基座；Powerful6700 老用户可一键安全清理并迁移。\n'
        '4. 写入完成重启相机后，打开 https://pb.susukele.com 即可全程无线安装功能与后续核心更新。\n'
        '5. 写入/迁移完成后会自动恢复 Windows 原生读卡驱动（USBSTOR），确保后续插线可正常访问 SD 卡；\n'
        '   若此前使用过旧版工具导致无法读卡，也可在连接页直接点击「恢复 Windows 正常读卡驱动」一键修复。\n',
        encoding='utf-8',
    )

    zip_path = OUT_DIR / f'PowerBox-Installer-{VERSION}-Windows-x64.zip'
    zip_directory(stage, zip_path, 'PowerBox-Installer')
    raw_bytes = sum(p.stat().st_size for p in stage.rglob('*') if p.is_file())
    return {
        'folder_path': str(stage.relative_to(ROOT)),
        'zip_path': str(zip_path.relative_to(ROOT)),
        'raw_bytes': raw_bytes,
        'zip_bytes': zip_path.stat().st_size,
        'zip_sha256': sha256_file(zip_path),
        'exe_bytes': exe_path.stat().st_size,
        'exe_has_rsrc_icon': True,
        'wdi_bytes': wdi_src.stat().st_size,
        'wdi_sha256': wdi_sha,
        'libusb_dll_bytes': len(dll_bytes),
        'libusb_dll_sha256': hashlib.sha256(dll_bytes).hexdigest(),
    }


def bundle_report() -> dict:
    bundle = INSTALLER / 'internal/assets/bundle.tar.gz'
    pin = bundle.with_name('bundle_sha256.txt').read_text().strip()
    if sha256_file(bundle) != pin:
        raise RuntimeError('Installer bundle digest mismatch')
    with tarfile.open(bundle, 'r:gz') as archive:
        report = json.load(archive.extractfile('bundle-manifest.json'))
    report['bundle_sha256'] = pin
    if (report['schema'] != 'powerbox.installer-bundle/v1' or
            report['powerbox']['core_version'] != CORE_VERSION or
            report['powerbox']['core_version_code'] != CORE_CODE):
        raise RuntimeError('Stage the 1.1.2 assets before building the installer')
    report['bundle_bytes'] = bundle.stat().st_size
    return report


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Keep the two desktop targets and their installer assets on the same reviewed build.
    report = bundle_report()
    # Clean up earlier loose scratch binaries if present
    for loose in ('PowerBoxInstaller-macos-arm64', 'PowerBoxInstaller-windows-x64.exe'):
        p = OUT_DIR / loose
        if p.exists():
            p.unlink()

    macos = build_macos()
    windows = build_windows()

    manifest = {
        'schema': 'powerbox.installer.packages/v1',
        'version': VERSION,
        'core_version': report['powerbox']['core_version'],
        'core_runtime_sha256': report['powerbox']['core_a1_sha256'],
        'bundle_sha256': report['bundle_sha256'],
        'camera_access': False,
        'hardware_verified': False,
        'macos_arm64': macos,
        'windows_x64': windows,
    }
    (OUT_DIR / 'release-manifest.json').write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
