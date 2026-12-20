[简体中文](README.md) | **English** | [Español](README.es.md)

# PowerBox & Powerful6700

A personal research project on Sony A6700 firmware, the USB maintenance protocol, and the wireless PowerBox plugin base. Not affiliated with Sony.

[Download PowerBox Installer 1.0.5 (Recommended · Latest)](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [PowerBox Wireless Web Console](https://pb.susukele.com) · [Powerful6700 Website](https://6700.susukele.com/en/) · [Application Guide](应用/README.en.md)

## PowerBox 1.0.5 (Recommended · Wireless Upgrades & Flashing)

**PowerBox Installer 1.0.5** (bundling **PowerBox Core 1.0.22**) supports Apple Silicon Macs (macOS 13+) and Windows 10/11 x64, exclusively for **Sony A6700 (ILCE-6700) firmware 2.00**.

Run PowerBox Installer once over USB to install the minimal 13-sector base (existing Powerful6700 users can migrate cleanly in one click). After verification, the camera automatically triggers a safe native cold reboot; unplug USB and manage all features and updates wirelessly in your browser at [pb.susukele.com](https://pb.susukele.com).

### Core Highlights & Fixes

- **Wireless Upgrades & Writing**: Install, toggle, remove features, and upgrade PowerBox Core wirelessly from the browser after the one-time USB setup, with one-click safe cold reboot and automatic Windows SD card driver (`USBSTOR`) restoration.
- **More Built-In LUTs (Custom LUTs Coming Soon)**: Expanded LUT Market presets with 10-slot readback verification and reboot-free hot reload; **custom user LUT import and editing are coming soon**.
- **FL23 Reboot Fix**: Improved FL2/FL3 stability and self-recovery across reboots, plus same-boot installation of FL2/FL3 together with Custom LUT in a single cold reboot.
- **Improved Cine EI Menu Display**: Refined Cine EI / EI Quick menu visibility, isolation handling, and mode-switching consistency with standalone operation.
- **Custom Shutter Sound Fix**: Fixed custom shutter sound activation issues as a standalone module, and connected cloud write/favorite statistics for both the Shutter Sound and LUT markets.

## Powerful6700 (Classic USB Desktop App)

Powerful6700 inspects camera state over the USB maintenance interface and enables or restores supported features from a desktop app (previous releases remain available under [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases)). Existing Powerful6700 users can migrate directly to PowerBox 1.0.5 in one click.

[![Powerful6700 website](图片/官网首页-English.png)](https://6700.susukele.com/en/)

Firmware modification can cause data loss or prevent the camera from booting, and may affect the warranty. Read the [Disclaimer and Usage Boundaries](声明与使用边界.en.md) before use. Extract the whole archive before opening the application. A confirmed legacy reinstallation clears custom shutter sound slots and settings; keep the original audio files.

| Directory | Contents |
| --- | --- |
| [应用/powerbox-installer/](应用/powerbox-installer/) | PowerBox Installer (macOS / Windows) setup and migration tool source |
| [应用/services/cloud/](应用/services/cloud/) | Community shutter sound, LUT stats, and diagnostics Cloudflare Worker source |
| [应用/](应用/) | Powerful6700 application source, tests and documentation |
| [Pico wiring guide](硬件说明.md) | RP2040 Pico parts list, VBUS wiring diagram and pre-power checks (in Chinese) |
| [源码/](源码/) | Independent Pico research source |
| [已验证文件/](已验证文件/) | Fixed boot files, source references, hashes and licenses |

The project's own code and documentation use GPL-3.0-only. Third-party licensing is described in [LICENSE](LICENSE), [NOTICE](NOTICE) and the [application notices](应用/THIRD_PARTY_NOTICES.md). Do not upload firmware, private backups, device identifiers or credentials.

Based on the community translation by [@dentikit](https://github.com/dentikit) in [PR #28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28), adapted to the current repository layout and release. The [Chinese original](README.md) remains authoritative. Most technical documentation is currently in Chinese.

## Support the project

If this project has helped you, you can contribute to AI token costs and support development and testing.

<img src="图片/支持项目.png" alt="Project support QR codes" width="600">
