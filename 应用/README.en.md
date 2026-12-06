[简体中文](README.md) | **English** | [Español](README.es.md)

# Powerful6700

Community translation contributed by [@dentikit](https://github.com/dentikit) in [PR #28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28), updated for the 0.5.5 release. The [Chinese README](README.md) and [validation record](docs/VALIDATION.md) describe the current implementation and tested limits. Most linked documentation is currently in Chinese.

A personal learning record on the Sony A6700's firmware and USB maintenance protocol, with the experimental **Powerful6700** tool. The project is not affiliated with Sony.

Currently targets only the **ILCE-6700 on firmware 2.00**. These operations may affect your warranty and carry a risk of the camera failing to boot and of data loss. Please read the [Disclaimer and Usage Boundaries](docs/声明与使用边界.en.md) first.

The latest published release is available on [GitHub Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest). **The current release is 0.5.5, available for macOS and Windows.**

Powerful6700 provides standalone builds for Apple Silicon Macs running macOS 13 or later and Windows 11 x64. Both use the same core and feature packages and bundle their runtime. Intel Mac builds are not provided. See the [Windows notes](docs/WINDOWS.md).

Existing features include FTP, the power-off shutter curtain, flexible exposure (with movie custom key toggles), electronic shutter sounds, native English menu, FL2/FL3, Chinese Creative Look names, ten custom shutter sound slots, and Cine EI / Cine EI Quick (with Base ISO Switch movie custom keys). The Shutter Sound Market supports preview, favorites, audio import and waveform trimming. Pixel Shift Multi Shooting and Dynamic Active stabilization remain disabled. Full-device backup and recovery are not provided.

Version 0.5.4 adds native English menu selection and the complete FTP custom-key options, improves Windows connection and operation-state handling, and expands failure diagnostics. It also introduces a signed update index with a static fallback to reduce reliance on anonymous GitHub API queries. Implementation and on-camera verification are tracked separately in the [changelog](CHANGELOG.md); inclusion in this list does not mean that testing is complete.

For supported older combinations, the app asks for confirmation before disabling the old installation and installing the latest version. **Reinstallation clears custom shutter sound slots and settings. Keep the original audio files and import them again afterward.** New users install directly. Unknown firmware or installation states stop the operation.

Before removing native English support, switch the camera back to Simplified Chinese. Before removing FTP support, reassign custom keys that use FTP. The app verifies the relevant running and saved settings; an unconfirmed operation is not automatically retried.

Application updates do not install camera features without a separate user action. Users whose older client is blocked by GitHub API rate limits may need to download a new app version manually once.

For development, read [Contributing](CONTRIBUTING.md), the [architecture](docs/ARCHITECTURE.md), and the [validation record](docs/VALIDATION.md). Source and tests are in `src/` and `tests/`. Never upload firmware, private backups, camera body identifiers or credentials.

The project's own code is licensed **GPL-3.0-only**. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md).

Reference projects: [Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE), [ILCE-7M4-RE](https://github.com/DavidBuchanan314/ILCE-7M4-RE), and [Arduino-Pico](https://github.com/earlephilhower/arduino-pico).

Thanks to [@zhuorantiancheng](https://github.com/zhuorantiancheng) for the compatibility-check fix in [PR #7](https://github.com/xyzhangxin/sony-a6700-powerful/pull/7), and [@wanghm105](https://github.com/wanghm105) for the on-camera report that helped identify it.
