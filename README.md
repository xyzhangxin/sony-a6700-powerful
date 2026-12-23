# PowerBox & Powerful6700

简体中文 · [English](README.en.md) · [Español](README.es.md)

Sony A6700 固件、USB 维护协议与无线插件基座的个人研究项目。

[下载 PowerBox 助手 1.1.0（推荐 · 最新版）](https://pb.susukele.com/) · [PowerBox 在线无线控制台](https://pb.susukele.com) · [Powerful6700 官网](https://6700.susukele.com) · [应用源码](应用/) · [Pico 接线](硬件说明.md) · [Pico 源码](源码/)

## PowerBox 助手 1.1.0 · 核心 1.1.2

适用于 **Sony ILCE-6700 固件 2.00**。从[官网](https://pb.susukele.com/)下载 Windows 10/11 x64 或 macOS 13 及以上 Apple Silicon 版本，完整解压后运行。

- 助手改进 USB 连接、静音设置和旧版本迁移兼容性，支持在线检查签名组件。写入中断或未确认退出服务时请保持供电与连接，不要重试写入，通过「意见反馈」提交日志。
- 功能管理和高级设置采用原生七行菜单。安装后跟随首页的 Wi-Fi 指引，找不到相机时点击「手动连接」。首次写入 LUT 后可查看本次自订位置。需要冷重启时按网页提示操作。
- 在[开发 Skill](https://pb.susukele.com/#plugin-kit)复制 Agent 指令，使用开发包和验收包在电脑上构建、测试插件。开启开发者模式后只导入可信的第三方插件。

[发行说明与源码](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0)

## Powerful6700（传统 USB 桌面版）

Powerful6700 通过 USB 维护接口读取相机状态，并按机型和固件校验结果在电脑端开启或还原受支持的功能（历史版本可在 [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases) 获取）。已安装 Powerful6700 的用户可直接使用 PowerBox 助手 1.1.0 一键迁移到无线基座。另有基于 Pico 与 Fastboot 的独立研究路线。

[![Powerful6700 官网首页](图片/官网首页.png)](https://6700.susukele.com/zh-CN/)

## 目录与声明

| 目录 | 说明 |
| --- | --- |
| [应用/powerbox-installer/](应用/powerbox-installer/) | PowerBox 助手（macOS / Windows）跨平台安装与迁移器源码 |
| [应用/services/cloud/](应用/services/cloud/) | 社区快门声、LUT 统计与诊断云端 Worker 服务源码 |
| [应用/](应用/) | Powerful6700 桌面应用源码、测试与文档 |
| [Pico 接线说明](硬件说明.md) | RP2040 Pico 材料清单、VBUS 接线图与通电前检查 |
| [源码/](源码/) | 独立 Pico / Fastboot 研究源码 |
| [已验证文件/](已验证文件/) | 固定引导文件、源码出处、校验值与许可 |

仅适配 **Sony A6700 固件 2.00**。请完整解压后使用。修改固件可能影响保修、导致数据丢失或无法启动。本项目与 Sony 官方无关，使用前请阅读 [声明与使用边界](声明与使用边界.md)。

自有代码采用 GPL-3.0-only，第三方来源及许可见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [应用归属说明](应用/THIRD_PARTY_NOTICES.md)。

[照片 PPLUT 研究交接](研究/照片PPLUT/README.md) 收录离线研究源码、实验和冷启动故障记录。

## 支持项目

如果这个项目对你有帮助，欢迎自愿支持一点 AI Token 费用，帮助加快开发与验证。

<img src="图片/支持项目.png" alt="支持项目二维码" width="600">
