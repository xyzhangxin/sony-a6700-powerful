"""Build the isolated PBA UI preview from macOS. Never stage camera assets."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile

from build_packages import INSTALLER, ROOT, VERSION, macos_sdk_env, zip_directory

OUT = ROOT / 'output/运行/PowerBox/助手110核心112联调-20261222'
APP = 'PowerBox 调试.app'
TARGET = './cmd/powerbox-installer'


def compile_preview(env, dest, flags):
    deps = subprocess.check_output(['go', 'list', '-tags=pba_debug', '-deps', TARGET],
                                   cwd=INSTALLER, env=env, text=True).splitlines()
    included = [d for d in deps if '/powerbox-installer/internal/' in d]
    if len(included) != 1 or not included[0].endswith('/internal/web'):
        raise RuntimeError(f'Unexpected preview dependencies {included}')
    subprocess.run(['go', 'build', '-tags=pba_debug', '-trimpath', '-ldflags='+flags,
                    '-o', str(dest), TARGET], cwd=INSTALLER, env=env, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--windows', action='store_true', help='Also cross-build Windows x64')
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    target = OUT / APP
    with tempfile.TemporaryDirectory(prefix='pba-preview-') as folder:
        app = Path(folder) / APP
        contents = app / 'Contents'
        binary = contents / 'MacOS/PowerBoxDebug'
        binary.parent.mkdir(parents=True)
        resources = contents / 'Resources'
        resources.mkdir()
        shutil.copyfile(INSTALLER / 'assets/AppIcon.icns', resources / 'AppIcon.icns')
        compile_preview(macos_sdk_env(), binary, '-s -w')
        (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleDisplayName=app.stem, CFBundleName=app.stem, CFBundleExecutable=binary.name,
            CFBundleIconFile='AppIcon', CFBundleIdentifier='com.susukele.powerbox-installer.preview',
            CFBundlePackageType='APPL', CFBundleShortVersionString=VERSION, CFBundleVersion=VERSION,
            NSHighResolutionCapable=True, LSMinimumSystemVersion='13.0')))
        subprocess.run(['codesign', '--force', '--sign', '-', app], check=True)
        (OUT / 'preview.html').write_bytes(subprocess.check_output([binary, '--print-html']))
        zip_directory(app, OUT / 'PowerBox-Debug-macOS.zip', APP)
        shutil.copytree(app, target, dirs_exist_ok=True)
    subprocess.run(['codesign', '--verify', '--deep', '--strict', target], check=True)
    if args.windows:
        compile_preview(dict(os.environ, GOOS='windows', GOARCH='amd64', CGO_ENABLED='0'),
                        OUT / 'PowerBox-Debug.exe', '-s -w -H windowsgui')
    print(target)
    if args.open:
        subprocess.run(['open', target], check=True)


if __name__ == '__main__':
    main()
