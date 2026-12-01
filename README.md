# Powerful6700

Sony A6700 固件与 USB 维护协议的个人研究项目。

Powerful6700 通过 USB 维护接口读取相机状态，并按机型和固件校验结果更新或还原受支持的功能。另有基于 Pico 与 Fastboot 的独立研究路线。

[下载稳定版与校验值](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [应用源码](应用/) · [Pico 源码](源码/)

**[0.5.3 公开测试版](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/v0.5.3)**：Mac／Windows 使用同一份应用源码，包含历史版本升级、USB 连接与日志诊断改进，以及完整组合的 FL3 快速关开机恢复修复候选。实体开关快拨尚未完成验收，已知问题与测试方法见发行说明。稳定版仍为 0.5.2。

仅适配 **Sony A6700 固件 2.00**。应用提供 macOS Apple Silicon 和 Windows x64 版本。请完整解压后使用，首次操作前可先打开应用内的演示模式。修改固件可能影响保修、导致数据丢失或无法启动。本项目与 Sony 官方无关。

自有代码采用 GPL-3.0-only，第三方来源及许可见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [应用归属说明](应用/THIRD_PARTY_NOTICES.md)。
