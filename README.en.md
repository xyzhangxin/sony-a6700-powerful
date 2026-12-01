[简体中文](README.md) | **English** | [Español](README.es.md)

# Powerful6700

A personal research project on Sony A6700 firmware and the USB maintenance protocol. The project is not affiliated with Sony.

**Current release: [0.5.4](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/v0.5.4)** for Apple Silicon Macs (macOS 13+) and Windows x64. Only the **ILCE-6700 on firmware 2.00** is supported. The two applications share the same core and feature packages.

[Download the latest release](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [Download mirror](https://6700.susukele.com) · [Full English application guide](应用/README.en.md)

The release adds native English menu selection and complete FTP custom-key options, and improves connection handling, shutter sound loading checks, signed application updates and diagnostics. See the [changelog](应用/CHANGELOG.md) and [validation record](应用/docs/VALIDATION.md) for tested limits and known issues.

Firmware modification can cause data loss or prevent the camera from booting, and may affect the warranty. Read the [Disclaimer and Usage Boundaries](声明与使用边界.en.md) before use. Extract the whole archive before opening the application. A confirmed legacy reinstallation clears custom shutter sound slots and settings; keep the original audio files.

| Directory | Contents |
| --- | --- |
| [应用/](应用/) | Powerful6700 application source, tests and documentation |
| [源码/](源码/) | Independent Pico research source |
| [已验证文件/](已验证文件/) | Fixed boot files, source references, hashes and licenses |

The project's own code and documentation use GPL-3.0-only. Third-party licensing is described in [LICENSE](LICENSE), [NOTICE](NOTICE) and the [application notices](应用/THIRD_PARTY_NOTICES.md). Do not upload firmware, private backups, device identifiers or credentials.

Based on the community translation by [@dentikit](https://github.com/dentikit) in [PR #28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28), adapted to the current repository layout and release. The [Chinese original](README.md) remains authoritative. Most technical documentation is currently in Chinese.
