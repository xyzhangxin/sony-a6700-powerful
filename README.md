# Powerful6700

简体中文 · [English](README.en.md) · [Español](README.es.md)

Sony A6700 固件与 USB 维护协议的个人研究项目。

Powerful6700 通过 USB 维护接口读取相机状态，并按机型和固件校验结果更新或还原受支持的功能。另有基于 Pico 与 Fastboot 的独立研究路线。

[下载稳定版与校验值](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [应用源码](应用/) · [Pico 源码](源码/)

**[0.5.4](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/v0.5.4)**：Mac／Windows 同步更新，新增原生英文菜单、补齐 FTP 自定义键选项，修复部分连接、声音加载检测和关闭流程问题，并改进在线更新与反馈日志。详情和已知限制见发行说明。

**0.5.4 同版本修订（2026-12-01）**：修复已识别的部分安装状态无法关闭／重装、历史机身复位记录持续拦截连接，并支持失败反馈摘要及 ZIP 留存重试。云端反馈额度提高到每日 1000 份／100 MiB。已安装 0.5.4 的用户请重新下载并完整替换应用，版本号相同不会再次弹出更新提醒。

仅适配 **Sony A6700 固件 2.00**。应用提供 macOS Apple Silicon 和 Windows x64 版本。请完整解压后使用，首次操作前可先打开应用内的演示模式。修改固件可能影响保修、导致数据丢失或无法启动。本项目与 Sony 官方无关。

自有代码采用 GPL-3.0-only，第三方来源及许可见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [应用归属说明](应用/THIRD_PARTY_NOTICES.md)。

[照片 PPLUT 研究交接](研究/照片PPLUT/README.md) 收录离线研究源码、实验和冷启动故障记录；照片 LUT 尚未作为应用功能开放。
