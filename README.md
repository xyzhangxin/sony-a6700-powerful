# PowerBox & Powerful6700

简体中文 · [English](README.en.md) · [Español](README.es.md)

Sony A6700 固件、USB 维护协议与无线插件基座的个人研究项目。

[下载 PowerBox 助手 1.0.5（推荐 · 最新版）](https://github.com/xyzhangxin/sony-a6700-powerful/releases/latest) · [PowerBox 在线无线控制台](https://pb.susukele.com) · [Powerful6700 官网](https://6700.susukele.com) · [应用源码](应用/) · [Pico 接线](硬件说明.md) · [Pico 源码](源码/)

## PowerBox 1.0.5（推荐 · 无线升级与写入）

**PowerBox 助手 1.0.5**（内置 **PowerBox 核心 1.0.22**）提供 macOS（Apple Silicon，macOS 13+）与 Windows 10/11 x64 版本，仅适配 **Sony ILCE-6700 固件 2.00**。

只需通过 USB 运行一次 PowerBox 助手完成基座写入（老用户可一键无损从 Powerful6700 迁移），写入结束后自动触发原生安全冷重启；之后拔掉数据线，即可直接在浏览器（[pb.susukele.com](https://pb.susukele.com)）完成全部功能的无线管理与升级。

### 核心新能力与修复

- **全程无线升级与写入**：一次性写入 13 扇区最小基座后，后续功能安装、停用、卸载及 PowerBox 核心版本在线升级均在浏览器无线完成，并支持网页一键安全冷重启与 Windows 读卡驱动（`USBSTOR`）自动恢复。
- **新增更多 LUT（即将开放自定义 LUT）**：内置 LUT 市场提供多款精选创意外观预设，支持 10 槽位写入回读校验与免重启热加载；**用户自定义 LUT 导入与编辑功能即将开放**。
- **修复 FL23 重启问题**：提升 FL2 / FL3 创意外观开机稳定性与异常自愈能力，支持同一次开机连续安装 FL2/FL3 与自定义 LUT 后一键冷重启同时生效。
- **完善 Cine EI 菜单显示**：修复 Cine EI / EI 快速在拍照与视频模式切换下的菜单显示、隔离异常及卸载准备流程，独立运行无需前置依赖。
- **修复自定义快门声失效问题**：修复自定义快门声独立运行与触发失效问题，并接通社区快门声市场与 LUT 市场的全站云端写入／收藏统计。

## Powerful6700（传统 USB 桌面版）

Powerful6700 通过 USB 维护接口读取相机状态，并按机型和固件校验结果在电脑端开启或还原受支持的功能（历史版本可在 [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases) 获取）。已安装 Powerful6700 的用户可直接使用 PowerBox 助手 1.0.5 一键迁移到无线基座。另有基于 Pico 与 Fastboot 的独立研究路线。

[![Powerful6700 官网首页](图片/官网首页.png)](https://6700.susukele.com/zh-CN/)

## 目录与声明

| 目录 | 说明 |
| --- | --- |
| [应用/powerbox-installer/](应用/powerbox-installer/) | PowerBox 助手（macOS / Windows）跨平台安装与迁移器源码 |
| [应用/services/cloud/](应用/services/cloud/) | 社区快门声、LUT 统计与诊断云端 Worker 服务源码 |
| [应用/](应用/) | Powerful6700 桌面应用源码、测试与文档 |
| [Pico 接线说明](硬件说明.md) | RP2040 Pico 材料清单、VBUS 接线图、实物照片与通电前检查 |
| [源码/](源码/) | 独立 Pico / Fastboot 研究源码 |
| [已验证文件/](已验证文件/) | 固定引导文件、源码出处、校验值与许可 |

仅适配 **Sony A6700 固件 2.00**。请完整解压后使用。修改固件可能影响保修、导致数据丢失或无法启动。本项目与 Sony 官方无关，使用前请阅读 [声明与使用边界](声明与使用边界.md)。

自有代码采用 GPL-3.0-only，第三方来源及许可见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [应用归属说明](应用/THIRD_PARTY_NOTICES.md)。

[照片 PPLUT 研究交接](研究/照片PPLUT/README.md) 收录离线研究源码、实验和冷启动故障记录。

## 支持项目

如果这个项目对你有帮助，欢迎自愿支持一点 AI Token 费用，帮助加快开发与验证。

<img src="图片/支持项目.png" alt="支持项目二维码" width="600">
