# PowerBox for Sony α6700

简体中文 · [English](docs/i18n/README.en.md) · [Español](docs/i18n/README.es.md)

适用于 ILCE-6700 固件 2.00。安装 PowerBox 后，可用手机或电脑在同一局域网内管理相机功能、插件和创意外观。

**[在线控制台](https://pb.susukele.com/) · [下载安装器](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0) · [开发插件](https://pb.susukele.com/#plugin-kit) · [Pico 备份与救砖](pico/)**

[![PowerBox 首页，可扫描相机、手动连接和对比 LUT 效果](docs/assets/powerbox/home-zh.png)](docs/assets/powerbox/home-zh.png)

| 你的情况 | 从这里开始 |
|---|---|
| 相机已经安装 PowerBox | 在网页连接相机，直接更新核心，无需下载安装器。 |
| 首次安装或此前安装器未能连接 | 下载 PBA 1.1.0，选择 Windows x64 或 Apple 芯片 Mac 版。 |
| 使用 Powerful6700 | 使用助手检测并确认迁移条件。 |
| 写入中断或未确认退出服务 | 保持供电与连接，不重复写入或自行断电。通过助手「意见反馈」提交诊断信息。 |
| 准备做固件开发 | 先了解同机备份、恢复范围和已验证的 Pico 救砖案例。 |

## 在线市场

**[功能市场](https://pb.susukele.com/online/?tab=features)** · 查看 9 项功能的版本和安装要求。

[![功能市场中的 FL2 / FL3、自定义快门声、Cine EI 和灵活曝光等功能](docs/assets/powerbox/features-zh.png)](docs/assets/powerbox/features-zh.png)

**[LUT 市场](https://pb.susukele.com/online/?tab=looks)** · 浏览 11 款外观的样片，也可以导入自己的 LUT。

[![LUT 市场的柔光人像、金色日常和青幕电影等样片](docs/assets/powerbox/looks-zh.png)](docs/assets/powerbox/looks-zh.png)

## 相机菜单 · PBC 1.1.2

在机身打开「设置 → PowerBox → PB 功能管理」，查看已安装的功能、运行状态和启动方式。

<p align="center">
  <a href="docs/assets/powerbox/pbc-menu.png"><img src="docs/assets/powerbox/pbc-menu.png" alt="α6700 实机上的 PowerBox 主菜单和版本号" width="400"></a>
  <a href="docs/assets/powerbox/pbc-features.png"><img src="docs/assets/powerbox/pbc-features.png" alt="PB 功能管理的七行列表与运行状态" width="400"></a>
</p>

## 开发与贡献

- [安装器 PBA](installer/) · 电脑端识别、安装和迁移。
- [核心 PBC](core/) · 机身菜单、插件调度、服务与版本兼容。
- [插件 PBP](plugins/) · 官方插件目录、实现说明和测试覆盖。
- [开发与验收 Skill](skills/) · 根据已有工程和目标开发、构建、离线复核。
- [Pico](pico/) · 硬件说明、备份验证、故障分流和恢复案例。

本项目与 Sony 官方无关。操作前请阅读[适用范围和风险说明](docs/safety.md)。

[传统桌面版](legacy/powerful6700/) · [历史发行版](https://github.com/xyzhangxin/sony-a6700-powerful/releases) · [反馈问题](https://github.com/xyzhangxin/sony-a6700-powerful/issues)

## 阅读源码

当前公开工程对应助手 1.1.0、机身核心 1.1.2、九款插件和两份 0.2.0 Skill。[架构与信任边界](docs/architecture.md)说明各组件如何协作。[开发指南](docs/development.md)提供构建与验证步骤。

- [网页控制台](web/) 与 [云服务](services/cloud/) 负责连接引导、功能管理和可选反馈。
- 核心可以独立编译。插件目录附带主模块、辅助模块和发行摘要，构建结果供离线对照。官方发布凭据独立保管。
- 使用已有发行包请前往 [Releases](https://github.com/xyzhangxin/sony-a6700-powerful/releases)。[许可](LICENSE) · [第三方归属](NOTICE)

## 支持项目

如果 PowerBox 对你有帮助，欢迎自愿赞助 AI Token 费用，支持后续开发和实机验证。

<p align="center">
  <a href="docs/assets/支持项目.png"><img src="docs/assets/支持项目.png" alt="微信支付和支付宝捐赠二维码" width="600"></a>
</p>
