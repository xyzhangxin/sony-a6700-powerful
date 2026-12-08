# A6700 2.00 Pico 原始镜像写回研究

这份研究补齐 Pico 引导后的 eMMC 写入、主机事务和实机验收源码。Pico 负责把程序送入相机 RAM，实际存储读写由相机上的 RAM 程序执行，不依赖正常系统的 MSC。

**一台原本能正常使用的 A6700、固件 2.00，已完成 1872 MiB 原始镜像的单次引导连续写回，随后另一次独立断电引导全量逐字节比较，零差异。** 机主确认菜单、拍摄保存、回放和正常关机通过。无法正常启动机身的整机救援、其他机身和其他固件均未验收。本目录为研究归档，应用尚未提供完整备份／恢复功能。

- [实机验收报告](实机验收报告.md)：W1、W2、整镜像写回，含失败经历和验收边界。
- [量化验收摘要](实机验收摘要.json)：由私有证据白名单提取，不含机身身份、备份或原始回包。
- [来源与复现](来源与复现.md)：源码对应关系、历史目录、依赖和无设备检查。
- [源码清单](源码清单.json)：133 个原样源码文件的长度、SHA-256，以及与历史冻结记录匹配的 15 个关键源码。

```mermaid
flowchart LR
    pico["Pico · 冷启动记录流"] --> ram["相机 RAM · 固定身份与内容的写入器"]
    pc["电脑 · 意图日志 / 一次提交"] --> ram
    ram --> emmc["eMMC · 用户区 / boot1 / boot0"]
    emmc --> verify["当场双读 + 独立断电冷读"]
```

## 阅读源码

| 环节 | 入口 |
| --- | --- |
| 只读资格、身份、原始视图 | [prepare.py](tools/pico_recovery/prepare.py)、[build_probe.py](tools/pico_recovery/build_probe.py)、[probe_session.py](tools/pico_recovery/probe_session.py) |
| 单扇区同内容写回与标记恢复 | [build_w1.py](tools/pico_recovery/build_w1.py)、[w1_session.py](tools/pico_recovery/w1_session.py)、[build_w2.py](tools/pico_recovery/build_w2.py)、[w2_session.py](tools/pico_recovery/w2_session.py) |
| 写入、状态及回读策略 | [restore_policy.c](tools/pico_recovery/restore_policy.c)、[full_write_bridge.inc](tools/pico_recovery/full_write_bridge.inc)、[full_restore_session.py](tools/pico_recovery/full_restore_session.py) |
| 完整表认证、连续整盘写回 | [build_table_restore.py](tools/pico_recovery/build_table_restore.py)、[build_oneboot_restore.py](tools/pico_recovery/build_oneboot_restore.py)、[oneboot_restore_session.py](tools/pico_recovery/oneboot_restore_session.py) |
| 最终实测的已知差异恢复 | [known_drift_reconnect.py](tools/pico_recovery/known_drift_reconnect.py)、[known_drift_restore.py](tools/pico_recovery/known_drift_restore.py) |
| 独立冷读和闭合核验 | [oneboot_verify_session.py](tools/pico_recovery/oneboot_verify_session.py)、[audit_oneboot_restore.py](tools/pico_recovery/audit_oneboot_restore.py)、[close_known_drift_reconnect.py](tools/pico_recovery/close_known_drift_reconnect.py) |
| 接板与上电确认 | [prebattery_gate.py](tools/pico_recovery/prebattery_gate.py)、[operator_power_gate.py](tools/pico_recovery/operator_power_gate.py) |

主机与板端都限制固定机身、固定物理位置、固定原始内容和提交次序。持久写意图先于提交，回执未知时停止，保留失败证据，不自动重发。恢复数据来自同一机身的物理原始快照；Linux 逻辑分区、官方升级文件和其他机身的备份不能替代。

## 不接相机的检查

从仓库根执行，Python 3.10 及以上：

```sh
python -m pip install -r 研究/Pico恢复/requirements-check.txt
python -B 研究/Pico恢复/check_public.py
```

检查源码字节、公开摘要结构，并使用合成表与模拟设备运行原有主机事务及上电确认测试。此命令不构建、不注入原生程序，也不读取私有备份。历史原生仿真和硬件验收单独列在报告中，不能由本命令替代。

原研究脚本保留当时的目录、私有冻结材料和时间顺序检查；它们不是可直接在另一台机身执行的刷机工具。重新准备硬件实验需要从本机备份和身份重新生成全部材料，并重新完成独立资格验证，不能沿用归档中的历史会话名称、物理地址或旧准备答复。
