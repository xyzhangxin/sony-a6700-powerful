[简体中文](README.md) | **English** | [Español](README.es.md)

# PowerBox & Powerful6700

A personal research project on Sony A6700 firmware, the USB maintenance protocol, and the wireless PowerBox plugin base. Not affiliated with Sony.

[Download PowerBox Installer 1.0.7 (Recommended · Latest)](https://pb.susukele.com/) · [PowerBox Wireless Web Console](https://pb.susukele.com) · [Powerful6700 Website](https://6700.susukele.com/en/) · [Application Guide](应用/README.en.md)

## PowerBox Installer 1.0.7 · Core 1.0.24

For **Sony ILCE-6700 firmware 2.00** only. Download the [installer](https://pb.susukele.com/) for Windows 10/11 x64 or Apple Silicon Macs running macOS 13 or later. Extract the archive before opening the app.

- If the PowerBox menu disappears or Wi-Fi is unavailable, connect the camera by USB in Mass Storage mode. Once the installer recognizes a supported 1.0.22 or 1.0.23 installation, select the one-click upgrade. Installed plugins and settings are preserved.
- With a working wireless connection on 1.0.23, you can also update the core in the [web console](https://pb.susukele.com/online/). Use USB for first-time installation or migration from Powerful6700.
- Wait for the completion screen before disconnecting USB. After restart, check the version and installed plugins under Setup → PowerBox. Recovery may pause plugins for one boot. If so, let startup finish and restart normally.

The web console supports custom `.cube` LUT imports. Developer mode supports personally signed plugins. Verify the developer key on the camera before first use. Update plugins separately in the marketplace.

The [experimental offline PBLook converter](研究/PBLook/) fits one or more sRGB `.cube` files to v2 `.pblook` files. See the [α6700 measurements and test results](研究/PBLook/RESEARCH.md) (in Chinese).

[Release notes and matching source](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.0.7)

## Powerful6700 (Classic USB Desktop App)

Powerful6700 inspects camera state over the USB maintenance interface and enables or restores supported features from a desktop app (previous releases remain available under [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases)). Existing Powerful6700 users can migrate directly to PowerBox 1.0.7 in one click.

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
