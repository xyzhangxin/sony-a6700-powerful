# PowerBox & Powerful6700

简体中文 · [English](README.en.md) · [Español](README.es.md)

Sony A6700 固件、USB 维护协议与无线插件基座的个人研究项目。

[下载 PowerBox 助手 1.0.7（推荐 · 最新版）](https://pb.susukele.com/) · [PowerBox 在线无线控制台](https://pb.susukele.com) · [Powerful6700 官网](https://6700.susukele.com) · [应用源码](应用/) · [Pico 接线](硬件说明.md) · [Pico 源码](源码/)

## PowerBox 助手 1.0.7 · 核心 1.0.24

仅适用于 **Sony ILCE-6700 固件 2.00**。从[官网](https://pb.susukele.com/)下载 Windows 10/11 x64 或 macOS 13 及以上 Apple Silicon 版本，完整解压后运行。

- **菜单消失或无线连接不可用**时，用 USB 数据线连接相机，选择大容量存储。助手识别到受支持的 1.0.22 或 1.0.23 后，点击「一键升级」。无需先卸载，原有插件和配置会保留。
- **已安装 1.0.23 且无线连接正常**时，也可在[在线控制台](https://pb.susukele.com/online/)升级核心。首次安装或从 Powerful6700 迁移请使用 USB 助手。
- **升级后**按完成页提示拔线并等待重启。在「设置 → PowerBox」核对版本和已装插件。恢复启动可能暂停插件一次，请在启动完成后正常关机再开机复查。

网页支持导入自定义 `.cube` LUT。开发者模式支持个人签名插件，首次登记需要在机身核对开发密钥。插件可从功能市场分别更新。

[PBLook 离线转换器（实验）](研究/PBLook/) 可将单个或一批 sRGB `.cube` 拟合为 v2 `.pblook`，附 [α6700 色卡实测与测试记录](研究/PBLook/RESEARCH.md)。

[查看发行说明和对应源码](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.0.7)

## Powerful6700（传统 USB 桌面版）

Powerful6700 通过 USB 维护接口读取相机状态，并按机型和固件校验结果在电脑端开启或还原受支持的功能（历史版本可在 [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases) 获取）。已安装 Powerful6700 的用户可直接使用 PowerBox 助手 1.0.7 一键迁移到无线基座。另有基于 Pico 与 Fastboot 的独立研究路线。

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
