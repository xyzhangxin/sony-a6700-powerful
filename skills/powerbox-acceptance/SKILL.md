---
name: powerbox-acceptance
description: 验收用 powerbox-plugin --third-party 构建的 PowerBox 手动插件，复编源码、核对签名与构建报告、离线模拟启停，或复查用户提供的 Wi-Fi 实机状态记录。适用 Sony α6700 固件 2.00、PBC 1.1.2 第三方插件格式。
---

# PowerBox 插件验收 · 0.2.0

## 适用版本

- **Skill 0.2.0** · Sony α6700（ILCE-6700）固件 **2.00**，PBA **1.1.0**，PBC **1.1.2**（10102），包格式 1，Host ABI 1。
- PBP 按各插件独立版本识别。官方包参考市场目录 `2026.12.23.1`。第三方包要求 `third_party_import=1`，单阶段 Native PIC、手动启动、可热停。
- 离线编译和复核无需 PBA 或相机。其他版本、机型及能力组合未纳入本版验证。

## 输入

先确定工程目录、同一次构建的输出目录和预期行为。只验收用户同意编译的可信工程。需要开发插件时先用配套的 powerbox-plugin。验收脚本只读本地输入，临时编译产物自动清理，不收集 PIN、私钥或联网。

## 离线复核

工程需包含 plugin.c 和 plugin.json，输出需包含同一 ID 的 .pb 与 report.json。使用构建时同一套 Clang、aarch64-elf-ld 或 ld.lld、Python 3.10+ 及 cryptography>=40、pyelftools、unicorn>=2。解压时保留目录结构。在本 Skill 目录执行以下命令，将两个路径换成实际目录。

```sh
python3 -I -B scripts/accept.py /path/to/project /path/to/build
```

更新插件时，如果有可信的原作者公钥 SHA-256，追加 --expect-signer 和完整摘要。未提供时 signer_pinned 为 false，只证明包内公钥可验证这个包，不能据此认定作者可信。遇到工具链差异，先复原构建环境，不要篡改预期值或报告。

返回码为 0 且 offline 为 PASS，表示已重新编译、核对包体和签名、验证目标及手动启动声明、回放 ABI 探测及启动、重复启动、停止、重新启动、再次停止。逐项说明功能边界。模拟环境无法验证机身真实回调、显示效果或拍摄。对业务功能另写至少一个正常和一个异常用例。

## 实机验收与复查

只有用户明确允许操作测试机时才通过其可信控制台进行。先核对机型、固件、核心和插件来源，确保相机空闲并保持供电。有共享调试台时遵守现场排队、配对和守卫。不要仅凭 IP 判断设备，不在用户已安装的同 ID 插件上试装。禁用开发者模式时先由机主在机身确认风险。保留原插件与设置。

在专用测试机上依次核对安装前、手动安装未启动、启动、停止、仅卸载本次插件五个状态。每次刷新并记录实际结果。安装时不自动运行，启动后检查预期现象，停止后检查资源释放。若业务另需重启、相机数据写入或已有同 ID 插件，单独确认操作范围，不套用本流程。遇到失败、忙碌、结果不明即停止，不自动重发。完成后由机主恢复开发者模式原状态。

如已取得这五次状态，可另存为一个 JSON。顶层 package_sha256 填入被测包摘要，before、installed、started、stopped、removed 分别为同一机身同次开机的状态对象。各对象仅保留 model、firmware、core_version、boot_gen、third_party_import、dev_mode、safe_mode、pending_core_status、menu_mounted 和 apps。每个 apps 元素仅保留 app_id、version_code、mode、running、quarantined 和 needs_reboot。核心版本字段为字符串 `1.1.2`，被测插件的 `mode` 应为 2（手动）。不要提交原始报文。用 --records /path/to/records.json 追加检查。

recorded_lifecycle 只表示所给记录是否一致。脚本不连接机身，live_camera 固定为 NOT_RUN。没有记录时注明实机未验收。只有实际观察并核对的项目才能单列为实机通过。回复列出包名、版本、摘要、各项结果、未覆盖功能和证据位置。不要上传或发布。
